package dev.hearthbound.experiment;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.channels.OverlappingFileLockException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.BasicFileAttributes;
import java.nio.file.attribute.FileTime;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.UUID;

import dev.hearthbound.experiment.CropOwnership.Binding;
import dev.hearthbound.experiment.CropOwnership.Cell;
import dev.hearthbound.experiment.CropOwnership.Domain;
import dev.hearthbound.experiment.CropOwnership.Mode;
import dev.hearthbound.experiment.CropOwnership.Owner;
import dev.hearthbound.experiment.CropOwnership.Settlement;
import dev.hearthbound.experiment.CropOwnership.SettlementKind;
import dev.hearthbound.experiment.CropOwnership.Snapshot;
import dev.hearthbound.experiment.CropOwnership.Token;

/**
 * Native bridge's bounded durable ownership command journal. Supported persistence:
 * local Linux filesystem with POSIX file locking, file fsync and directory fsync.
 * Every successful mutation returns only after its complete command is forced.
 * Any uncertain write fences this handle. Every reopened session is read-only and
 * globally fenced, including a journal containing only released claims.
 *
 * This journal proves durable command order, not Minecraft save atomicity or the
 * truth of caller-supplied physical/custody evidence. The native bridge must bind
 * and verify those independent sources before releasing a claim.
 */
public final class CropOwnershipJournal implements AutoCloseable {
    public static final String JOURNAL = "crop-ownership-v1.log";
    public static final String MARKER = "crop-ownership-v1.world";
    public static final int MAX_RECORDS = 2048, MAX_LINE_BYTES = 262144;
    public static final long MAX_FILE_BYTES = 32L * 1024 * 1024;
    private static final String ZERO = "0".repeat(64);
    private static final Object OPEN_LOCK = new Object();
    // Check before opening an alias: closing another descriptor can release POSIX locks.
    private static final Set<Object> OPEN_KEYS = new HashSet<>();

    private final Path directory, path;
    private final FileChannel channel;
    private final FileLock lock;
    private final Object key;
    private final Thread thread;
    private CropOwnership model;
    private String tip = ZERO;
    private int records;
    private long persistedBytes;
    private boolean fenced, closed;
    private byte[] expectedMarker;
    private boolean sealed;
    private FileTime modified;
    private UUID headerEpoch;
    private final List<String> durableTips = new ArrayList<>();
    enum AppendFault { NONE, AFTER_PARTIAL_WRITE, AFTER_FORCE }
    private AppendFault nextFault = AppendFault.NONE;

    private CropOwnershipJournal(Path directory, FileChannel channel, FileLock lock, Object key) {
        this.directory = directory;
        this.path = directory.resolve(JOURNAL);
        this.channel = channel;
        this.lock = lock;
        this.key = key;
        this.thread = Thread.currentThread();
    }

    public static CropOwnershipJournal create(Path folder, Binding binding, UUID epoch) throws IOException {
        if (binding == null || epoch == null) throw new IllegalArgumentException("missing binding or epoch");
        Path directory = folder.toAbsolutePath().normalize();
        if (Files.isSymbolicLink(directory)) throw new IOException("ownership directory symlink");
        Path parent = directory.getParent();
        if (parent == null || !Files.isDirectory(parent, LinkOption.NOFOLLOW_LINKS))
            throw new IOException("ownership parent directory missing");
        // An orphaned directory is retained evidence too, even if both files were lost.
        // Creation is one-shot; callers may not adopt an old empty enrollment directory.
        Files.createDirectory(directory);
        forceDirectory(parent);
        checkDirectory(directory);
        Path marker = directory.resolve(MARKER), journal = directory.resolve(JOURNAL);
        // Never adopt or overwrite either existing path, even an empty failed prefix.
        try (var ownerFile = FileChannel.open(marker, StandardOpenOption.CREATE_NEW,
                StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
            ownerFile.force(true);
            forceDirectory(directory);
            CropOwnershipJournal opened = openChannel(directory, true);
            try {
                opened.model = new CropOwnership(binding, epoch);
                opened.headerEpoch = epoch;
                opened.expectedMarker = markerBytes(binding);
                opened.append(List.of("HEADER", "1", binding.world().toString(), binding.dimension(),
                        binding.contextDigest(), epoch.toString(), encodeCells(binding.fullGuard())));
                writeAll(ownerFile, markerBytes(binding));
                ownerFile.force(true);
                forceDirectory(directory);
                opened.sealed = true;
                return opened;
            } catch (IOException | RuntimeException failure) {
                opened.fenced = true;
                try { opened.close(); } catch (IOException closeFailure) { failure.addSuppressed(closeFailure); }
                throw failure;
            }
        }
    }

    /** Never creates a missing file. Even a clean terminal history reopens globally fenced. */
    public static CropOwnershipJournal open(Path folder, Binding expected, UUID newEpoch) throws IOException {
        if (expected == null || newEpoch == null) throw new IllegalArgumentException("missing binding or epoch");
        Path directory = folder.toAbsolutePath().normalize();
        checkDirectory(directory);
        Path marker = directory.resolve(MARKER);
        if (Files.isSymbolicLink(marker) || !Files.isRegularFile(marker, LinkOption.NOFOLLOW_LINKS)
                || Files.size(marker) > 512
                || !java.util.Arrays.equals(Files.readAllBytes(marker), markerBytes(expected)))
            throw new IOException("missing, foreign or damaged ownership marker");
        CropOwnershipJournal opened = openChannel(directory, false);
        try {
            opened.replay(expected);
            opened.expectedMarker = markerBytes(expected);
            opened.sealed = true;
            opened.modified = Files.getLastModifiedTime(opened.path, LinkOption.NOFOLLOW_LINKS);
            opened.model = CropOwnership.restore(expected, newEpoch, opened.model.snapshot());
            opened.fenced = true;
            return opened;
        } catch (IOException | RuntimeException failure) {
            opened.fenced = true;
            try { opened.close(); } catch (IOException closeFailure) { failure.addSuppressed(closeFailure); }
            throw failure;
        }
    }

    private static CropOwnershipJournal openChannel(Path directory, boolean create) throws IOException {
        synchronized (OPEN_LOCK) {
            Path path = directory.resolve(JOURNAL);
            if (Files.isSymbolicLink(path)) throw new IOException("ownership journal symlink");
            Object key = null;
            if (!create) {
                if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS)) throw new IOException("ownership journal absent");
                key = fileKey(path);
                if (OPEN_KEYS.contains(key)) throw new IOException("ownership journal already open");
            }
            FileChannel channel = create
                    ? FileChannel.open(path, StandardOpenOption.CREATE_NEW, StandardOpenOption.READ,
                            StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)
                    : FileChannel.open(path, StandardOpenOption.READ, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS);
            FileLock lock = null;
            try {
                if (key == null) key = fileKey(path);
                if (OPEN_KEYS.contains(key)) throw new IOException("ownership journal already open");
                lock = channel.tryLock();
                if (lock == null) throw new IOException("ownership journal locked");
                OPEN_KEYS.add(key);
                return new CropOwnershipJournal(directory, channel, lock, key);
            } catch (IOException | RuntimeException failure) {
                if (lock != null) try { lock.release(); } catch (IOException closeFailure) { failure.addSuppressed(closeFailure); }
                try { channel.close(); } catch (IOException closeFailure) { failure.addSuppressed(closeFailure); }
                if (failure instanceof OverlappingFileLockException)
                    throw new IOException("ownership journal already locked", failure);
                throw failure;
            }
        }
    }

    public Optional<Token> acquireWorker(Owner owner, Set<Cell> resources) throws IOException {
        live();
        var result = model.acquireWorker(owner, resources);
        if (result.isPresent()) persist(command("WORKER", owner, encodeCells(resources)));
        return result;
    }

    public Optional<Token> acquireEvent(Owner owner, Mode mode, long dueTick, long now) throws IOException {
        live();
        var before = model.snapshot();
        var result = model.acquireEvent(owner, mode, dueTick, now);
        if (!before.equals(model.snapshot())) persist(command("EVENT", owner, mode.name(), Long.toString(dueTick), Long.toString(now)));
        return result;
    }

    public void activate(Token token, String evidence) throws IOException {
        live(); model.activate(token, evidence); persist(List.of("ACTIVATE", serial(token), evidence));
    }

    public void beginExecution(Token token) throws IOException {
        live(); model.beginExecution(token); persist(List.of("BEGIN", serial(token)));
    }

    /** Bind a bridge-captured immutable native witness before its next physical mutation. */
    public void recordWitness(Token token, String evidence) throws IOException {
        live();
        if (evidence == null || !evidence.matches("[0-9a-f]{64}"))
            throw new IllegalArgumentException("invalid witness digest");
        var claim = model.snapshot().claims().stream().filter(c -> c.token().equals(token)).findFirst()
                .orElseThrow(() -> new IllegalArgumentException("unknown witness claim"));
        if (!model.authorizes(token, claim.resources())) throw new IllegalStateException("witness requires executing owner");
        persist(List.of("WITNESS", serial(token), evidence));
    }

    public boolean authorizes(Token token, Set<Cell> resources) {
        checkThread();
        if (closed || fenced) return false;
        try {
            checkUnchangedFile();
            return model.authorizes(token, resources);
        } catch (IOException failure) {
            fenced = true;
            return false;
        }
    }

    public void prepareRelease(Token token, Settlement settlement) throws IOException {
        live(); model.prepareRelease(token, settlement);
        persist(List.of("PREPARE_RELEASE", serial(token), settlement.kind().name(), settlement.physicalEvidence(),
                settlement.custodyEvidence(), settlement.durableSettlementEvidence(), Boolean.toString(settlement.custodyClear())));
    }

    public void acknowledgeRelease(Token token, String evidence) throws IOException {
        live(); model.acknowledgeRelease(token, evidence); persist(List.of("RELEASE", serial(token), evidence));
    }

    public void quarantine(Token token) throws IOException {
        live(); model.quarantine(token); persist(List.of("QUARANTINE", serial(token)));
    }

    /** Permanently fences this session; deliberately grants no release or recovery authority. */
    public void fence() {
        checkThread();
        fenced = true;
    }

    public Snapshot snapshot() { checkThread(); return model.snapshot(); }
    public boolean fenced() { checkThread(); return fenced || closed; }
    public String journalDigest() { checkThread(); return tip; }
    public int recordCount() { checkThread(); return records; }
    public UUID headerEpoch() { checkThread(); return headerEpoch; }
    /** Prefix membership is consistency only, not proof that a Minecraft checkpoint matches it. */
    public boolean containsDigest(String digest) { checkThread(); return durableTips.contains(digest); }
    public Path journalPath() { return path; }

    /** Package-private deterministic disk-fault fixture, inaccessible to the native world package. */
    void failNextAppendForTest(AppendFault fault) throws IOException {
        live();
        if (fault == null || fault == AppendFault.NONE || nextFault != AppendFault.NONE)
            throw new IllegalArgumentException("invalid append fault fixture");
        nextFault = fault;
    }

    private void persist(List<String> fields) throws IOException {
        try { append(fields); }
        catch (IOException | RuntimeException failure) { fenced = true; throw failure; }
    }

    private void append(List<String> fields) throws IOException {
        checkUnchangedFile();
        if (records >= MAX_RECORDS) throw new IOException("ownership journal record capacity");
        String payload = records + "\t" + String.join("\t", fields);
        String next = sha(tip + "\n" + payload + "\n");
        byte[] bytes = (payload + "\t" + next + "\n").getBytes(StandardCharsets.US_ASCII);
        if (bytes.length > MAX_LINE_BYTES || persistedBytes + bytes.length > MAX_FILE_BYTES)
            throw new IOException("ownership journal byte capacity");
        channel.position(persistedBytes);
        AppendFault fault = nextFault;
        nextFault = AppendFault.NONE;
        if (fault == AppendFault.AFTER_PARTIAL_WRITE) {
            writeAll(channel, java.util.Arrays.copyOf(bytes, bytes.length / 2));
            channel.force(true);
            throw new IOException("injected interruption after durable partial append");
        }
        writeAll(channel, bytes);
        channel.force(true);
        if (fault == AppendFault.AFTER_FORCE)
            throw new IOException("injected interruption after force before acknowledgement");
        persistedBytes += bytes.length;
        modified = Files.getLastModifiedTime(path, LinkOption.NOFOLLOW_LINKS);
        records++;
        tip = next;
        durableTips.add(next);
    }

    private void replay(Binding expected) throws IOException {
        long size = channel.size();
        if (size <= 0 || size > MAX_FILE_BYTES) throw new IOException("ownership journal size");
        var bytes = ByteBuffer.allocate((int)size);
        channel.position(0);
        while (bytes.hasRemaining()) if (channel.read(bytes) < 0) throw new IOException("short ownership journal");
        byte[] raw = bytes.array();
        for (byte b : raw) if (b != '\n' && b != '\t' && (b < 32 || b > 126))
            throw new IOException("ownership journal must be canonical ASCII LF");
        if (raw[raw.length - 1] != '\n') throw new IOException("partial ownership journal record");
        String[] lines = new String(raw, StandardCharsets.US_ASCII).split("\n", -1);
        if (lines.length - 1 > MAX_RECORDS) throw new IOException("ownership journal record bound");
        String prior = ZERO;
        for (int index = 0; index < lines.length - 1; index++) {
            String line = lines[index];
            if (line.length() + 1 > MAX_LINE_BYTES) throw new IOException("ownership journal line bound");
            String[] f = line.split("\t", -1);
            if (f.length < 4 || number(f[0]) != index) throw new IOException("ownership journal sequence");
            int separator = line.lastIndexOf('\t');
            String hash = sha(prior + "\n" + line.substring(0, separator) + "\n");
            if (!hash.equals(f[f.length - 1])) throw new IOException("ownership journal checksum");
            try {
                if (index == 0) {
                    count(f, 9);
                    if (!f[1].equals("HEADER") || !f[2].equals("1")) throw new IllegalArgumentException("header");
                    Binding stored = new Binding(uuid(f[3]), f[4], f[5], decodeCells(f[7]));
                    if (!expected.equals(stored)) throw new IllegalArgumentException("foreign ownership binding");
                    headerEpoch = uuid(f[6]);
                    model = new CropOwnership(stored, headerEpoch);
                } else apply(f);
            } catch (IllegalArgumentException | IllegalStateException malformed) {
                throw new IOException("invalid ownership history at record " + index, malformed);
            }
            prior = hash;
            durableTips.add(hash);
        }
        if (model == null) throw new IOException("ownership header missing");
        tip = prior;
        records = lines.length - 1;
        persistedBytes = size;
    }

    private void apply(String[] f) {
        switch (f[1]) {
            case "WORKER" -> {
                count(f, 8);
                if (model.acquireWorker(owner(f), decodeCells(f[6])).isEmpty())
                    throw new IllegalArgumentException("recorded conflicting worker acquisition");
            }
            case "EVENT" -> {
                count(f, 10);
                Snapshot before = model.snapshot();
                model.acquireEvent(owner(f), Mode.valueOf(f[6]), number(f[7]), number(f[8]));
                if (before.equals(model.snapshot())) throw new IllegalArgumentException("unrecordable event request");
            }
            case "ACTIVATE" -> { count(f, 5); model.activate(token(f[2]), f[3]); }
            case "BEGIN" -> { count(f, 4); model.beginExecution(token(f[2])); }
            case "WITNESS" -> {
                count(f, 5);
                if (!f[3].matches("[0-9a-f]{64}")) throw new IllegalArgumentException("witness digest");
                Token t = token(f[2]);
                var c = model.snapshot().claims().stream().filter(x -> x.token().equals(t)).findFirst().orElseThrow();
                if (!model.authorizes(t, c.resources())) throw new IllegalArgumentException("nonexecuting witness");
            }
            case "PREPARE_RELEASE" -> {
                count(f, 9);
                if (!f[7].equals("true")) throw new IllegalArgumentException("uncleared custody");
                Token token = token(f[2]);
                model.prepareRelease(token, new Settlement(token, SettlementKind.valueOf(f[3]), f[4], f[5], f[6], true));
            }
            case "RELEASE" -> { count(f, 5); model.acknowledgeRelease(token(f[2]), f[3]); }
            case "QUARANTINE" -> { count(f, 4); model.quarantine(token(f[2])); }
            default -> throw new IllegalArgumentException("unknown ownership command");
        }
    }

    private Token token(String serial) {
        long value = number(serial);
        return model.snapshot().claims().stream().map(CropOwnership.ClaimSnapshot::token)
                .filter(t -> t.serial() == value).findFirst().orElseThrow(() -> new IllegalArgumentException("unknown claim serial"));
    }

    private static List<String> command(String verb, Owner owner, String... tail) {
        var fields = new ArrayList<>(List.of(verb, owner.domain().name(), owner.principal().toString(),
                owner.run().toString(), owner.operation().toString()));
        fields.addAll(List.of(tail));
        return fields;
    }

    private static Owner owner(String[] fields) {
        return new Owner(Domain.valueOf(fields[2]), uuid(fields[3]), uuid(fields[4]), uuid(fields[5]));
    }

    private static String encodeCells(Set<Cell> values) {
        var cells = new TreeSet<>(values);
        var parts = new ArrayList<String>();
        for (var c : cells) parts.add(c.x() + "," + c.y() + "," + c.z());
        return String.join(";", parts);
    }

    private static Set<Cell> decodeCells(String encoded) {
        String[] parts = encoded.split(";", -1);
        if (parts.length < 1 || parts.length > CropOwnership.MAX_CELLS) throw new IllegalArgumentException("cell bound");
        var cells = new TreeSet<Cell>();
        for (String part : parts) {
            String[] xyz = part.split(",", -1);
            if (xyz.length != 3) throw new IllegalArgumentException("cell shape");
            Cell cell = new Cell(integer(xyz[0]), integer(xyz[1]), integer(xyz[2]));
            if (!cells.add(cell)) throw new IllegalArgumentException("duplicate cell");
        }
        if (!encodeCells(cells).equals(encoded)) throw new IllegalArgumentException("noncanonical cells");
        return Set.copyOf(cells);
    }

    private static int integer(String value) {
        int parsed = Integer.parseInt(value);
        if (!Integer.toString(parsed).equals(value)) throw new IllegalArgumentException("noncanonical integer");
        return parsed;
    }
    private static long number(String value) {
        long parsed = Long.parseLong(value);
        if (parsed < 0 || !Long.toString(parsed).equals(value)) throw new IllegalArgumentException("noncanonical number");
        return parsed;
    }
    private static UUID uuid(String value) {
        UUID parsed = UUID.fromString(value);
        if (!parsed.toString().equals(value)) throw new IllegalArgumentException("noncanonical UUID");
        return parsed;
    }
    private static String serial(Token token) { return Long.toString(token.serial()); }
    private static void count(String[] fields, int expected) {
        if (fields.length != expected) throw new IllegalArgumentException("ownership field count");
    }

    private void live() throws IOException {
        checkThread();
        if (closed || fenced) throw new IOException("ownership session fenced");
        try { checkUnchangedFile(); }
        catch (IOException failure) { fenced = true; throw failure; }
    }
    private void checkThread() {
        if (Thread.currentThread() != thread) throw new IllegalStateException("ownership journal thread mismatch");
    }
    private void checkUnchangedFile() throws IOException {
        checkDirectory(directory);
        if (!key.equals(fileKey(path)) || channel.size() != persistedBytes
                || Files.size(path) != persistedBytes || Files.isSymbolicLink(path)
                || (modified != null && !modified.equals(Files.getLastModifiedTime(path, LinkOption.NOFOLLOW_LINKS))))
            throw new IOException("ownership journal replaced or modified");
        Path marker = directory.resolve(MARKER);
        if (sealed && (Files.isSymbolicLink(marker) || !Files.isRegularFile(marker, LinkOption.NOFOLLOW_LINKS)
                || Files.size(marker) > 512 || !java.util.Arrays.equals(Files.readAllBytes(marker), expectedMarker)))
            throw new IOException("ownership marker replaced or modified");
    }
    private static Object fileKey(Path path) throws IOException {
        Object key = Files.readAttributes(path, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS).fileKey();
        if (key == null) throw new IOException("filesystem lacks stable journal identity");
        return key;
    }
    private static void checkDirectory(Path path) throws IOException {
        if (Files.isSymbolicLink(path) || !Files.isDirectory(path, LinkOption.NOFOLLOW_LINKS))
            throw new IOException("ownership directory missing or symlink");
    }
    private static void forceDirectory(Path path) throws IOException {
        try (var directory = FileChannel.open(path, StandardOpenOption.READ)) { directory.force(true); }
    }
    private static byte[] markerBytes(Binding binding) {
        return ("crop-ownership-world-v1\n" + binding.world() + "\n" + binding.dimension() + "\n"
                + binding.contextDigest() + "\n" + CropOwnership.resourceDigest(binding.fullGuard()) + "\n")
                .getBytes(StandardCharsets.US_ASCII);
    }
    private static void writeAll(FileChannel channel, byte[] bytes) throws IOException {
        ByteBuffer buffer = ByteBuffer.wrap(bytes);
        while (buffer.hasRemaining()) channel.write(buffer);
    }
    private static String sha(String value) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.US_ASCII))); }
        catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    @Override public void close() throws IOException {
        checkThread();
        if (closed) return;
        fenced = true;
        closed = true;
        synchronized (OPEN_LOCK) {
            IOException failed = null;
            try { lock.release(); } catch (IOException failure) { failed = failure; }
            try { channel.close(); } catch (IOException failure) { if (failed == null) failed = failure; else failed.addSuppressed(failure); }
            finally { OPEN_KEYS.remove(key); }
            if (failed != null) throw failed;
        }
    }
}

