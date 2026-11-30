package dev.hearthbound.experiment;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.UUID;
import java.util.regex.Pattern;

/**
 * Standalone reference contract for crop-event/worker mutation ownership. No Forge caller,
 * world mutation, storage, durability, proof verification, or recovery implementation exists
 * here. Evidence digests and custodyClear are trusted caller attestations, not verified facts.
 * Tokens establish exact identity, not authentication: equal reconstructed tokens are equal.
 * A native bridge must independently verify the attestations and enforce every write boundary.
 */
public final class CropOwnership {
    public static final int MAX_CELLS = 4096;
    public static final int MAX_CLAIMS = 128;
    private static final Pattern DIGEST = Pattern.compile("[0-9a-f]{64}");
    private static final Pattern DIMENSION = Pattern.compile("[a-z0-9_.-]+:[a-z0-9/._-]+");

    public enum Domain { WORKER, EVENT }
    public enum Mode { TREATMENT, SHAM, NO_EVENT }
    public enum State { PREPARED, OWNED, EXECUTING, RELEASE_PENDING, RELEASED, QUARANTINED }
    public enum SettlementKind { EVENT_START_APPLIED, WORK_SETTLED, CANCELLED_UNSTARTED }

    /** Native packed-position representability, not a claim of loaded-world/build-height validity. */
    public record Cell(int x, int y, int z) implements Comparable<Cell> {
        public Cell {
            if (x < -33_554_432 || x > 33_554_431 || z < -33_554_432 || z > 33_554_431
                    || y < -2048 || y > 2047) throw new IllegalArgumentException("unrepresentable cell");
        }
        public Cell below() { return new Cell(x, Math.subtractExact(y, 1), z); }
        @Override public int compareTo(Cell other) {
            int c = Integer.compare(x, other.x);
            if (c == 0) c = Integer.compare(y, other.y);
            return c == 0 ? Integer.compare(z, other.z) : c;
        }
    }

    /** The public complete event guard is supplied by the reviewed geometry adapter. */
    public record Binding(UUID world, String dimension, String contextDigest, Set<Cell> fullGuard) {
        public Binding {
            required(world, "world");
            if (dimension == null || dimension.length() > 255 || !DIMENSION.matcher(dimension).matches())
                throw new IllegalArgumentException("invalid dimension");
            digest(contextDigest);
            fullGuard = cells(fullGuard);
        }
    }

    public record Owner(Domain domain, UUID principal, UUID run, UUID operation) {
        public Owner {
            required(domain, "domain"); required(principal, "principal");
            required(run, "run"); required(operation, "operation");
        }
    }

    public record Token(Binding binding, UUID epoch, Owner owner, long serial, String resourcesDigest) {
        public Token {
            required(binding, "binding"); required(epoch, "epoch"); required(owner, "owner");
            if (serial < 1 || serial > MAX_CLAIMS) throw new IllegalArgumentException("invalid serial");
            digest(resourcesDigest);
        }
    }

    /** Proof identifiers are attestations only; this model cannot authenticate their contents. */
    public record Settlement(Token token, SettlementKind kind, String physicalEvidence,
            String custodyEvidence, String durableSettlementEvidence, boolean custodyClear) {
        public Settlement {
            required(token, "token"); required(kind, "settlement kind");
            digest(physicalEvidence); digest(custodyEvidence); digest(durableSettlementEvidence);
        }
    }

    /** Public immutable transport shape; restore performs contextual and cross-record validation. */
    public record ClaimSnapshot(Token token, Set<Cell> resources, State state, String acquisitionEvidence,
            Settlement settlement, String durableReleaseEvidence) {
        public ClaimSnapshot {
            required(token, "token"); resources = cells(resources); required(state, "state");
        }
    }

    /** A refused due event cannot be retried after its incumbent releases, even within the same tick. */
    public record EventRefusal(Binding binding, Owner owner, UUID epoch, long dueTick, long serial) {
        public EventRefusal {
            required(binding, "binding"); required(owner, "owner"); required(epoch, "epoch");
            if (owner.domain != Domain.EVENT || dueTick < 0 || serial < 1 || serial > MAX_CLAIMS)
                throw new IllegalArgumentException("invalid event refusal");
        }
    }

    /** Schema 1 retains released tombstones as well as blocked and active claims. */
    public record Snapshot(int schema, Binding binding, UUID epoch, long nextSerial, List<ClaimSnapshot> claims,
            List<EventRefusal> refusals) {
        public Snapshot {
            required(binding, "binding"); required(epoch, "epoch"); required(claims, "claims"); required(refusals, "refusals");
            try { claims = List.copyOf(claims); refusals = List.copyOf(refusals); }
            catch (NullPointerException invalid) { throw new IllegalArgumentException("null claim", invalid); }
        }
        public Snapshot(int schema, Binding binding, UUID epoch, long nextSerial, List<ClaimSnapshot> claims) {
            this(schema, binding, epoch, nextSerial, claims, List.of());
        }
    }

    private final Binding binding;
    private final UUID epoch;
    private final Thread thread;
    private final Map<Long, ClaimSnapshot> claims = new LinkedHashMap<>();
    private final List<EventRefusal> refusals = new ArrayList<>();
    private final Set<UUID> operations = new HashSet<>();
    private long nextSerial = 1;

    public CropOwnership(Binding binding, UUID epoch) {
        this.binding = required(binding, "binding");
        this.epoch = required(epoch, "epoch");
        thread = Thread.currentThread();
    }

    /** Restarts retain exclusions but never recreate a grant, even for a previously clean OWNED state. */
    public static CropOwnership restore(Binding expected, UUID newEpoch, Snapshot snapshot) {
        required(expected, "expected binding"); required(newEpoch, "new epoch"); required(snapshot, "snapshot");
        if (snapshot.schema != 1 || !expected.equals(snapshot.binding) || newEpoch.equals(snapshot.epoch)
                || snapshot.claims.size() + snapshot.refusals.size() > MAX_CLAIMS
                || snapshot.nextSerial != snapshot.claims.size() + snapshot.refusals.size() + 1L)
            throw new IllegalArgumentException("invalid snapshot binding, epoch or sequence");
        var restored = new CropOwnership(expected, newEpoch);
        var occupied = new HashSet<Cell>();
        var serials = new HashSet<Long>();
        long previous = 0;
        for (var claim : snapshot.claims) {
            var token = claim.token;
            if (!expected.equals(token.binding) || token.serial <= previous || !serials.add(token.serial)
                    || !token.resourcesDigest.equals(resourceDigest(claim.resources))
                    || !restored.operations.add(token.owner.operation)
                    || (token.owner.domain == Domain.EVENT && !claim.resources.equals(expected.fullGuard))
                    || (claim.state != State.QUARANTINED && claim.state != State.RELEASED
                        && !token.epoch.equals(snapshot.epoch))
                    || token.epoch.equals(newEpoch))
                throw new IllegalArgumentException("invalid claim identity, resources or epoch");
            previous = token.serial;
            validateEvidence(claim);
            if (claim.state != State.RELEASED) {
                for (var cell : claim.resources) {
                    if (!occupied.add(cell)) throw new IllegalArgumentException("overlapping live claims");
                }
                claim = new ClaimSnapshot(token, claim.resources, State.QUARANTINED,
                        claim.acquisitionEvidence, claim.settlement, null);
            }
            restored.claims.put(token.serial, claim);
        }
        previous = 0;
        for (var refusal : snapshot.refusals) {
            if (!expected.equals(refusal.binding) || refusal.serial <= previous || !serials.add(refusal.serial)
                    || !restored.operations.add(refusal.owner.operation) || refusal.epoch.equals(newEpoch))
                throw new IllegalArgumentException("invalid refusal identity, epoch or sequence");
            previous = refusal.serial;
            restored.refusals.add(refusal);
        }
        for (long serial = 1; serial < snapshot.nextSerial; serial++) {
            if (!serials.contains(serial)) throw new IllegalArgumentException("history sequence gap");
        }
        restored.nextSerial = snapshot.nextSerial;
        return restored;
    }

    /** Includes seed-source inventory, the crop and its support; aliases collapse to physical cells. */
    public static Set<Cell> farmResources(Cell crop, Cell depot) {
        required(crop, "crop"); required(depot, "depot");
        var positions = new TreeSet<Cell>();
        positions.add(crop); positions.add(crop.below()); positions.add(depot);
        return cells(positions);
    }

    public Optional<Token> acquireWorker(Owner owner, Set<Cell> resources) {
        checkThread();
        if (required(owner, "owner").domain != Domain.WORKER) throw new IllegalArgumentException("worker owner required");
        return acquire(owner, cells(resources), null);
    }

    /** No pre-onset reservation, late retry, subset choice, or claim in the true no-event arm. */
    public Optional<Token> acquireEvent(Owner owner, Mode mode, long dueTick, long now) {
        checkThread();
        if (required(owner, "owner").domain != Domain.EVENT) throw new IllegalArgumentException("event owner required");
        required(mode, "mode");
        if (dueTick < 0 || now < 0) throw new IllegalArgumentException("negative tick");
        if (mode == Mode.NO_EVENT || now != dueTick) return Optional.empty();
        return acquire(owner, binding.fullGuard, dueTick);
    }

    private Optional<Token> acquire(Owner owner, Set<Cell> resources, Long dueTick) {
        if (operations.contains(owner.operation)) throw new IllegalArgumentException("operation already used");
        if (claims.size() + refusals.size() >= MAX_CLAIMS) throw new IllegalStateException("claim capacity exhausted");
        for (var claim : claims.values()) {
            if (claim.state != State.RELEASED && !Collections.disjoint(claim.resources, resources)) {
                if (dueTick != null) {
                    refusals.add(new EventRefusal(binding, owner, epoch, dueTick, nextSerial++));
                    operations.add(owner.operation);
                }
                return Optional.empty();
            }
        }
        var token = new Token(binding, epoch, owner, nextSerial, resourceDigest(resources));
        claims.put(nextSerial++, new ClaimSnapshot(token, resources, State.PREPARED, null, null, null));
        operations.add(owner.operation);
        return Optional.of(token);
    }

    public void activate(Token token, String acquisitionEvidence) {
        checkThread(); digest(acquisitionEvidence);
        var claim = live(token);
        state(claim, State.PREPARED);
        replace(claim, State.OWNED, acquisitionEvidence, null, null);
    }

    public void beginExecution(Token token) {
        checkThread();
        var claim = live(token);
        state(claim, State.OWNED);
        replace(claim, State.EXECUTING, claim.acquisitionEvidence, null, null);
    }

    /** A native caller must apply this check immediately before each authorized physical write. */
    public boolean authorizes(Token token, Set<Cell> resources) {
        checkThread();
        var requested = cells(resources);
        var claim = exact(token);
        return claim != null && claim.state == State.EXECUTING && claim.resources.containsAll(requested);
    }

    public void prepareRelease(Token token, Settlement settlement) {
        checkThread(); required(settlement, "settlement");
        var claim = live(token);
        if (!token.equals(settlement.token) || !settlement.custodyClear)
            throw new IllegalArgumentException("unbound or uncleared settlement");
        switch (settlement.kind) {
            case EVENT_START_APPLIED -> {
                state(claim, State.EXECUTING);
                if (token.owner.domain != Domain.EVENT) throw new IllegalArgumentException("event settlement owner");
            }
            case WORK_SETTLED -> {
                state(claim, State.EXECUTING);
                if (token.owner.domain != Domain.WORKER) throw new IllegalArgumentException("worker settlement owner");
            }
            case CANCELLED_UNSTARTED -> {
                if (claim.state != State.PREPARED && claim.state != State.OWNED)
                    throw new IllegalStateException("execution may have started");
            }
        }
        replace(claim, State.RELEASE_PENDING, claim.acquisitionEvidence, settlement, null);
    }

    public void acknowledgeRelease(Token token, String durableReleaseEvidence) {
        checkThread(); digest(durableReleaseEvidence);
        var claim = live(token);
        state(claim, State.RELEASE_PENDING);
        replace(claim, State.RELEASED, claim.acquisitionEvidence, claim.settlement, durableReleaseEvidence);
    }

    /** There is intentionally no unquarantine, force-release, lease expiry or owner-death path. */
    public void quarantine(Token token) {
        checkThread();
        var claim = live(token);
        if (claim.state == State.RELEASED) throw new IllegalStateException("released tombstone");
        replace(claim, State.QUARANTINED, claim.acquisitionEvidence, claim.settlement, null);
    }

    public Snapshot snapshot() {
        checkThread();
        return new Snapshot(1, binding, epoch, nextSerial, new ArrayList<>(claims.values()), refusals);
    }

    private ClaimSnapshot exact(Token token) {
        if (token == null || !binding.equals(token.binding) || !epoch.equals(token.epoch)) return null;
        var claim = claims.get(token.serial);
        return claim != null && claim.token.equals(token) ? claim : null;
    }

    private ClaimSnapshot live(Token token) {
        var claim = exact(token);
        if (claim == null) throw new IllegalStateException("foreign, stale or absent claim");
        return claim;
    }

    private static void state(ClaimSnapshot claim, State expected) {
        if (claim.state != expected) throw new IllegalStateException("unexpected claim state");
    }

    private void replace(ClaimSnapshot claim, State state, String acquisition, Settlement settlement, String release) {
        claims.put(claim.token.serial, new ClaimSnapshot(claim.token, claim.resources, state, acquisition, settlement, release));
    }

    private static void validateEvidence(ClaimSnapshot claim) {
        if (claim.acquisitionEvidence != null) digest(claim.acquisitionEvidence);
        if (claim.durableReleaseEvidence != null) digest(claim.durableReleaseEvidence);
        if (claim.settlement != null) {
            var settlement = claim.settlement;
            if (!settlement.token.equals(claim.token) || !settlement.custodyClear)
                throw new IllegalArgumentException("invalid settlement binding");
            if ((settlement.kind == SettlementKind.EVENT_START_APPLIED && claim.token.owner.domain != Domain.EVENT)
                    || (settlement.kind == SettlementKind.WORK_SETTLED && claim.token.owner.domain != Domain.WORKER)
                    || (settlement.kind != SettlementKind.CANCELLED_UNSTARTED && claim.acquisitionEvidence == null))
                throw new IllegalArgumentException("invalid settlement domain or acquisition");
        }
        switch (claim.state) {
            case PREPARED -> {
                if (claim.acquisitionEvidence != null || claim.settlement != null || claim.durableReleaseEvidence != null)
                    throw new IllegalArgumentException("prepared evidence");
            }
            case OWNED, EXECUTING -> {
                if (claim.acquisitionEvidence == null || claim.settlement != null || claim.durableReleaseEvidence != null)
                    throw new IllegalArgumentException("active evidence");
            }
            case RELEASE_PENDING, RELEASED -> {
                if (claim.settlement == null || ((claim.state == State.RELEASED) != (claim.durableReleaseEvidence != null)))
                    throw new IllegalArgumentException("release evidence");
            }
            case QUARANTINED -> {
                if (claim.durableReleaseEvidence != null) throw new IllegalArgumentException("quarantine release evidence");
            }
        }
    }

    public static String resourceDigest(Set<Cell> resources) {
        var canonical = new StringBuilder("crop-ownership-resources-v1\n");
        for (var cell : cells(resources)) canonical.append(cell.x).append(',').append(cell.y).append(',').append(cell.z).append('\n');
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(canonical.toString().getBytes(StandardCharsets.US_ASCII)));
        } catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    private static Set<Cell> cells(Set<Cell> values) {
        if (values == null || values.isEmpty() || values.size() > MAX_CELLS)
            throw new IllegalArgumentException("invalid resource count");
        var result = new TreeSet<Cell>();
        for (var cell : values) result.add(required(cell, "cell"));
        return Collections.unmodifiableSet(result);
    }

    private static void digest(String value) {
        if (value == null || !DIGEST.matcher(value).matches()) throw new IllegalArgumentException("invalid evidence digest");
    }

    private static <T> T required(T value, String name) {
        if (value == null) throw new IllegalArgumentException("missing " + name);
        return value;
    }

    private void checkThread() {
        if (Thread.currentThread() != thread) throw new IllegalStateException("ownership thread mismatch");
    }
}
