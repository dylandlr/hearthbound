package dev.hearthbound.world;

import dev.hearthbound.experiment.EventScenarios;
import dev.hearthbound.experiment.EventScheduler;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.UUID;
import java.util.regex.Pattern;

/** One exclusively enrolled disposable world. No ownership transfer or fixture finalization before harvest verification. */
final class CropReservations {
    enum State { FIXTURE, ACTIVE, ENDED }

    private static final Pattern DIGEST = Pattern.compile("[0-9a-f]{64}");
    private static final int MAX_BYTES = 4096;
    // Serialize same-process opens. Closing another descriptor for a locked inode can release POSIX locks.
    private static final Object IO_LOCK = new Object();
    private final Path root, file;
    private final UUID world;
    private final EventScenarios.Scenario scenario;
    private final String fixture, active, endId;

    CropReservations(Path worldRoot, UUID world, String contextDigest, EventScenarios.Scenario scenario) {
        if (world == null || contextDigest == null || !DIGEST.matcher(contextDigest).matches()
                || scenario.choices().size() != 1 || !scenario.choices().get(0).kind().equals("crop_failure"))
            throw new IllegalArgumentException("invalid crop reservation binding");
        root = worldRoot.toAbsolutePath().normalize();
        file = root.resolve("cf07-reservations");
        this.world = world;
        this.scenario = scenario;
        this.fixture = record("", "FIXTURE\tv1\t" + world + "\t" + scenario.journalRunId() + "\t" + contextDigest
                + "\t" + scenario.manifestDigest() + "\t" + scenario.mode().wire());
        if (scenario.mode() == EventScenarios.Mode.NO_EVENT) {
            active = null;
            endId = null;
        } else {
            var edges = scenario.schedule().transitions();
            if (edges.size() != 2 || !edges.get(0).phase().equals("start") || !edges.get(1).phase().equals("end"))
                throw new IllegalArgumentException("expected one paired crop transition");
            String prefix = world + ":" + scenario.journalRunId() + ":";
            active = fixture + record(fixture, "ACTIVE\t" + prefix + edges.get(0).transitionId());
            endId = prefix + edges.get(1).transitionId();
        }
    }

    private static String record(String prior, String payload) {
        try {
            var digest = MessageDigest.getInstance("SHA-256");
            String hash = HexFormat.of().formatHex(digest.digest((prior + payload).getBytes(StandardCharsets.US_ASCII)));
            return payload + "\t" + hash + "\n";
        } catch (NoSuchAlgorithmException impossible) {
            throw new AssertionError(impossible);
        }
    }

    void createNewFixture() throws IOException {
        synchronized (IO_LOCK) {
            try (var channel = FileChannel.open(file, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE,
                    LinkOption.NOFOLLOW_LINKS); var lock = lock(channel, false)) {
                append(channel, fixture);
            }
            forceDirectory();
        }
    }

    void createFixture() throws IOException {
        synchronized (IO_LOCK) {
            try {
                createNewFixture();
            } catch (FileAlreadyExistsException existing) {
                try (var channel = FileChannel.open(file, StandardOpenOption.READ, StandardOpenOption.WRITE,
                        LinkOption.NOFOLLOW_LINKS); var lock = lock(channel, false)) {
                    if (decode(read(channel)) != State.FIXTURE) throw new IOException("fixture has transition history");
                    channel.force(true);
                }
                forceDirectory();
            }
        }
    }

    private void forceDirectory() throws IOException {
        try (var directory = FileChannel.open(root, StandardOpenOption.READ)) { directory.force(true); }
    }

    State state() throws IOException {
        synchronized (IO_LOCK) {
            try (var channel = FileChannel.open(file, StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS);
                    var lock = lock(channel, true)) {
                return decode(read(channel));
            }
        }
    }

    void requireFixture() throws IOException {
        if (state() != State.FIXTURE) throw new IOException("fixture has transition history");
    }

    boolean acquireTransition(EventScheduler owner) throws IOException {
        requireOwner(owner);
        var pending = owner.pending();
        if (pending == null || !pending.executable() || !owner.receipts().isEmpty()
                || !owner.transitionId(0).equals(pending.transition().transitionId()))
            throw new IOException("expected live on-time START");
        return advance(State.FIXTURE, active);
    }

    void releaseTransition(EventScheduler owner) throws IOException {
        requireOwner(owner);
        var receipts = owner.receipts();
        if (owner.pending() != null || receipts.size() != 2) throw new IOException("expected both durable receipts");
        for (int i = 0; i < receipts.size(); i++) {
            var receipt = receipts.get(i);
            if (receipt.index() != i || !receipt.transitionId().equals(owner.transitionId(i))
                    || receipt.outcome() != EventScheduler.Outcome.APPLIED || receipt.effectTick() == null
                    || receipt.effectTick() != scenario.schedule().transitions().get(i).tick()
                    || !DIGEST.matcher(receipt.evidenceId()).matches()) throw new IOException("unverified receipt identity");
        }
        advance(State.ACTIVE, ended(receipts.get(0).evidenceId(), receipts.get(1).evidenceId()));
    }

    private void requireOwner(EventScheduler owner) throws IOException {
        if (active == null || owner == null || !owner.worldId().equals(world.toString())
                || !owner.runId().equals(scenario.journalRunId())
                || !owner.schedule().digest().equals(scenario.schedule().digest())
                || !owner.ownsJournal(root.resolve("cf07-journal"))) throw new IOException("foreign transition owner");
    }

    private String ended(String startEvidence, String endEvidence) {
        return active + record(active, "ENDED\t" + endId + "\t" + startEvidence + "\t" + endEvidence);
    }

    private boolean advance(State from, String desired) throws IOException {
        synchronized (IO_LOCK) {
            try (var channel = FileChannel.open(file, StandardOpenOption.READ, StandardOpenOption.WRITE,
                    LinkOption.NOFOLLOW_LINKS); var lock = lock(channel, false)) {
                String current = read(channel);
                State state = decode(current);
                if (current.equals(desired)) {
                    channel.force(true);
                    return false;
                }
                if (state != from || !desired.startsWith(current)) throw new IOException("conflicting reservation history");
                append(channel, desired.substring(current.length()));
                return true;
            }
        }
    }

    private State decode(String data) throws IOException {
        if (data.equals(fixture)) return State.FIXTURE;
        if (active != null && data.startsWith(active)) {
            if (data.equals(active)) return State.ACTIVE;
            String[] fields = data.substring(active.length()).split("\t", -1);
            if (fields.length == 5 && DIGEST.matcher(fields[2]).matches() && DIGEST.matcher(fields[3]).matches()
                    && data.equals(ended(fields[2], fields[3]))) return State.ENDED;
        }
        throw new IOException("foreign, incomplete or damaged crop reservation");
    }

    private static FileLock lock(FileChannel channel, boolean readOnly) throws IOException {
        var held = channel.tryLock(0, Long.MAX_VALUE, readOnly);
        if (held == null) throw new IOException("crop reservation in use");
        return held;
    }

    private static String read(FileChannel channel) throws IOException {
        long length = channel.size();
        if (length <= 0 || length > MAX_BYTES) throw new IOException("invalid reservation size");
        var bytes = ByteBuffer.allocate((int)length);
        while (bytes.hasRemaining()) {
            if (channel.read(bytes) < 0) throw new IOException("short reservation read");
        }
        return new String(bytes.array(), StandardCharsets.US_ASCII);
    }

    private static void append(FileChannel channel, String suffix) throws IOException {
        ByteBuffer bytes = StandardCharsets.US_ASCII.encode(suffix);
        while (bytes.hasRemaining()) channel.write(bytes);
        channel.force(true);
    }
}
