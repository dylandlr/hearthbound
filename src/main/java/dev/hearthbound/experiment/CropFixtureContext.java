package dev.hearthbound.experiment;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.Objects;
import java.util.UUID;
import java.util.regex.Pattern;

import dev.hearthbound.experiment.EventScenarios.Position;
import dev.hearthbound.experiment.EventScenarios.Scenario;

/** Immutable, experiment-private description of a crop fixture. No world access or dispatch. */
public final class CropFixtureContext {
    private static final Pattern SHA256 = Pattern.compile("[0-9a-f]{64}");
    public record Inputs(String cohort, String fixture, String environment, String loot, String measurement) {
        public Inputs {
            for (String digest : new String[]{cohort, fixture, environment, loot, measurement}) {
                if (digest == null || !SHA256.matcher(digest).matches())
                    throw new IllegalArgumentException("expected lowercase SHA-256 for each frozen input");
            }
        }
    }

    private final Scenario scenario;
    private final UUID world;
    private final String dimension;
    private final byte[] canonical;
    private final String digest;
    private final List<Position> intendedSubset;

    public CropFixtureContext(Scenario scenario, UUID enrolledWorld, Inputs inputs) {
        this.scenario = Objects.requireNonNull(scenario);
        this.world = Objects.requireNonNull(enrolledWorld);
        Objects.requireNonNull(inputs);
        if (scenario.choices().size() != 1)
            throw new IllegalArgumentException("crop fixture requires exactly one latent choice");
        var choice = scenario.choices().get(0);
        if (!choice.kind().equals("crop_failure") || choice.targets().size() > 32)
            throw new IllegalArgumentException("expected one crop choice with 1 to 32 targets");

        var scope = choice.scope();
        dimension = scope.dimension();
        var lo = scope.minimum();
        var hi = scope.maximum();
        long dx = 1L + hi.x() - lo.x(), dy = 1L + hi.y() - lo.y(), dz = 1L + hi.z() - lo.z();
        if (Math.max(dx, Math.max(dy, dz)) > 16 || dx * dy * dz > 512
                || (dx + 2) * (dy + 2) * (dz + 2) > 4096)
            throw new IllegalArgumentException("crop footprint exceeds native fixture limits");
        if (lo.x() == Integer.MIN_VALUE || lo.y() == Integer.MIN_VALUE || lo.z() == Integer.MIN_VALUE
                || hi.x() == Integer.MAX_VALUE || hi.y() == Integer.MAX_VALUE || hi.z() == Integer.MAX_VALUE)
            throw new IllegalArgumentException("one-block guard overflows position");
        if (choice.targets().stream().anyMatch(p -> p.y() == lo.y()))
            throw new IllegalArgumentException("candidate farmland outside authorized footprint");

        int k = (int) ((long) choice.targets().size() * choice.intendedPpm() / EventScenarios.PPM);
        String prefix = "hearthbound:crop-subset:v1\n" + choice.pairId() + "\n"
                + scope.digest() + "\n" + choice.targetDigest() + "\n";
        Comparator<Position> byRank = Comparator.comparing(p -> EventScenarios.hash(prefix + p.wire() + "\n"));
        intendedSubset = choice.targets().stream().sorted(byRank.thenComparing(Comparator.naturalOrder()))
                .limit(k).sorted().toList();

        var out = new StringBuilder("hearthbound:crop-fixture-context:v1\n");
        out.append("ADAPTER\tcrop-destruction-v1\nRANK\tcrop-subset-v1-floor-ppm\n")
            .append("CLOCK\tlevel-end-game-time-v1\nGUARD\t1\n")
            .append("WORLD\t").append(world).append('\n')
            .append("DIMENSION\t").append(dimension).append('\n')
            .append("MANIFEST\t").append(scenario.manifestDigest()).append('\n')
            .append("RUN\t").append(scenario.journalRunId()).append('\n')
            .append("COHORT\t").append(inputs.cohort()).append('\n')
            .append("FIXTURE\t").append(inputs.fixture()).append('\n')
            .append("ENVIRONMENT\t").append(inputs.environment()).append('\n')
            .append("LOOT\t").append(inputs.loot()).append('\n')
            .append("MEASUREMENT\t").append(inputs.measurement()).append('\n')
            .append("INTENDED\t").append(k).append('\n');
        intendedSubset.forEach(p -> out.append("BLOCK\t").append(p.wire()).append('\n'));
        canonical = out.toString().getBytes(StandardCharsets.US_ASCII);
        digest = EventScenarios.hash(canonical);
    }

    public byte[] canonical() { return canonical.clone(); }
    public String digest() { return digest; }
    public List<Position> intendedSubset() { return intendedSubset; }

    /** Readback of the world-owned marker. The native reader must distinguish absent from READY. */
    public record Marker(UUID world, String runId, String digest, boolean ready) {}

    /** Offline consistency check only. Never creates or repairs a journal, or returns a writer. */
    public void verifyBeforeFirstDispatch(String enrolledDigest, UUID observedWorld, String observedDimension,
            Marker marker, byte[] sidecar, Path journal) throws IOException {
        if (!digest.equals(enrolledDigest)) throw new IllegalArgumentException("external enrollment mismatch");
        if (!world.equals(observedWorld) || !dimension.equals(observedDimension))
            throw new IllegalArgumentException("foreign or missing live identity");
        if (marker == null || !marker.ready() || !world.equals(marker.world())
                || !scenario.journalRunId().equals(marker.runId()) || !digest.equals(marker.digest()))
            throw new IllegalArgumentException("missing, incomplete or foreign world marker");
        if (!Arrays.equals(canonical, sidecar)) throw new IllegalArgumentException("sidecar mismatch");
        try (var owner = scenario.openScheduler(journal, world.toString())) {
            if (owner.clock() != -1 || owner.nextIndex() != 0 || owner.pending() != null)
                throw new IllegalStateException("journal has previously observed a scheduler tick");
        }
    }
}
