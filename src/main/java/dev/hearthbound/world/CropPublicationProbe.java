package dev.hearthbound.world;

import com.mojang.brigadier.CommandDispatcher;
import dev.hearthbound.experiment.CropFixtureContext;
import dev.hearthbound.experiment.EventScenarios;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.Arrays;
import java.util.UUID;
import java.util.Set;
import java.util.List;
import java.util.HexFormat;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.storage.LevelResource;

/** CF-07 dedicated disposable-world fixture. Contains no event dispatch or crop action. */
public final class CropPublicationProbe {
    private static final String MARKER = "hearthbound_cf07_v1";
    private static final Set<String> RESERVATION_TESTS = Set.of("sham-reservation", "sham-reservation-cut", "sham-reservation-end-cut", "reservation-no-event");
    private CropPublicationProbe() {}

    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        String mode = System.getenv("HEARTHBOUND_CF07_MODE");
        if (!"setup".equals(mode) && !"publish".equals(mode) && !"inspect".equals(mode)) return;
        var node = Commands.literal("hb-cf07").requires(s -> s.hasPermission(4));
        boolean physical = CropTickWitness.physical(String.valueOf(System.getenv("HEARTHBOUND_TICK_SLOT")));
        var verbs = switch (mode) {
            case "setup" -> "reservation-claim-cut".equals(System.getenv("HEARTHBOUND_TICK_SLOT"))
                ? new String[]{"identity", "incomplete", "claim-only"}
                : physical ? new String[]{"identity", "incomplete", "physical-light", "physical-template"} : new String[]{"identity", "incomplete"};
            case "publish" -> new String[]{"sidecar", "journal", "ready"};
            default -> RESERVATION_TESTS.contains(String.valueOf(System.getenv("HEARTHBOUND_TICK_SLOT")))
                ? new String[]{"inspect", "preflight", "reservation-status", "reservation-foreign", "reservation-foreign-acquire", "reservation-foreign-release"}
                : physical ? new String[]{"inspect", "preflight", "reservation-status", "physical-guard", "physical-light"}
                    : new String[]{"inspect", "preflight", "reservation-status"};
        };
        for (String verb : verbs) node.then(Commands.literal(verb).executes(ctx -> {
            try {
                var level = ctx.getSource().getLevel();
                Path root = level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();
                if (!level.getServer().isSameThread() || level.dimension() != Level.OVERWORLD
                        || !root.getFileName().toString().equals("cf07-world"))
                    throw new IllegalStateException("wrong native context");
                String reply = apply(level, root, verb);
                ctx.getSource().sendSuccess(() -> Component.literal("CF07 " + reply
                    + " pid=" + ProcessHandle.current().pid()), false);
                return 1;
            } catch (Exception ex) {
                ctx.getSource().sendFailure(Component.literal("CF07 REJECTED " + ex));
                return 0;
            }
        }));
        dispatcher.register(node);
    }

    private static final class MarkerData extends SavedData {
        final String world, run, digest;
        String state;
        MarkerData(String world, String run, String digest, String state) {
            this.world = world;
            this.run = run;
            this.digest = digest;
            this.state = state;
        }
        static MarkerData load(CompoundTag tag) {
            return new MarkerData(tag.getString("world"), tag.getString("run"),
                tag.getString("digest"), tag.getString("state"));
        }
        @Override public CompoundTag save(CompoundTag tag) {
            tag.putString("world", world);
            tag.putString("run", run);
            tag.putString("digest", digest);
            tag.putString("state", state);
            return tag;
        }
    }

    private static byte[] read(Path path, int max) throws IOException {
        try (var in = Files.newInputStream(path)) {
            byte[] bytes = in.readNBytes(max + 1);
            if (bytes.length > max) throw new IOException("fixture input too large");
            return bytes;
        }
    }

    record Binding(String runId, String digest, EventScenarios.Scenario scenario, CropReservations reservations, CropFixtureContext fixture) {
        List<EventScenarios.Position> intendedSubset() { return fixture.intendedSubset(); }
    }

    static Binding inspectTickSlot(ServerLevel level, Path root, String slot) throws IOException {
        var scenario = readScenario(root);
        var enrollment = enrollment(level, root, scenario);
        if (!"READY".equals(apply(level, root, "inspect", scenario, enrollment))) throw new IOException("fixture not ready");
        if (!scenario.trialId().equals(slot) || scenario.mode() != CropTickWitness.expectedMode(slot))
            throw new IOException("unexpected timing scenario");
        return new Binding(scenario.journalRunId(), enrollment.context.digest(), scenario,
                new CropReservations(root, enrollment.world, enrollment.context.digest(), scenario), enrollment.context);
    }

    private static EventScenarios.Scenario readScenario(Path root) throws IOException {
        return EventScenarios.fromManifest(read(root.getParent().resolve("cf07-input/manifest"), EventScenarios.MAX_MANIFEST_BYTES));
    }

    static String apply(ServerLevel level, Path root, String verb) throws IOException {
        if (verb.equals("identity")) return "identity " + HearthboundWorldIdentity.get(level);
        return apply(level, root, verb, readScenario(root));
    }

    private record Enrollment(UUID world, CropFixtureContext context, String[] fields) {}

    private static Enrollment enrollment(ServerLevel level, Path root, EventScenarios.Scenario scenario) throws IOException {
        Path input = root.getParent().resolve("cf07-input");
        var fields = new String(read(input.resolve("binding"), 1024), StandardCharsets.US_ASCII).split("\n", -1);
        if (fields.length != 8 || !fields[7].isEmpty()) throw new IOException("invalid owner binding");
        UUID world = HearthboundWorldIdentity.peek(level);
        if (world == null || !world.toString().equals(fields[0])) throw new IOException("foreign world");
        var context = new CropFixtureContext(scenario, world,
            new CropFixtureContext.Inputs(fields[1], fields[2], fields[3], fields[4], fields[5]));
        String dimension = level.dimension().location().toString();
        if (!context.digest().equals(fields[6]) || !dimension.equals(scenario.choices().get(0).scope().dimension()))
            throw new IOException("enrollment or level mismatch");
        if (CropTickWitness.physical(scenario.trialId())) {
            var choice = scenario.choices().get(0);
            long seed = scenario.trialId().startsWith("physical-23001-") ? 23001 : 23002;
            if (!fields[2].equals(CropGuardWitness.templateDigest()) || scenario.seed() != seed
                    || scenario.mode() != CropTickWitness.expectedMode(scenario.trialId())
                    || choice.onset() != 1200 || choice.duration() != 40 || choice.intendedPpm() != 500000
                    || choice.targets().size() != 8 || context.intendedSubset().size() != 4)
                throw new IOException("physical fixture differs from enrolled cohort");
        }
        return new Enrollment(world, context, fields);
    }

    private static String plotLight(ServerLevel level, EventScenarios.Choice choice) throws IOException {
        var frame = new StringBuilder("LIGHT ").append(level.getGameTime());
        for (var p : choice.targets()) {
            if (p.x() < 0 || p.x() >= 4 || p.y() != 64 || p.z() < 0 || p.z() >= 2
                    || level.getChunkSource().getChunkNow(p.x() >> 4, p.z() >> 4) == null)
                throw new IOException("unavailable physical light probe");
            frame.append(' ').append(level.getBrightness(LightLayer.BLOCK, new BlockPos(p.x(), p.y(), p.z())));
        }
        return frame.toString();
    }

    private static String apply(ServerLevel level, Path root, String verb, EventScenarios.Scenario scenario) throws IOException {
        return apply(level, root, verb, scenario, enrollment(level, root, scenario));
    }

    private static String apply(ServerLevel level, Path root, String verb, EventScenarios.Scenario scenario,
            Enrollment enrollment) throws IOException {
        UUID world = enrollment.world;
        var fields = enrollment.fields;
        var context = enrollment.context;
        String run = scenario.journalRunId(), dimension = level.dimension().location().toString();
        Path side = root.resolve("cf07-context"), journal = root.resolve("cf07-journal");
        var reservations = new CropReservations(root, world, context.digest(), scenario);
        var claimFile = root.resolve("cf07-reservations");
        var storage = level.getDataStorage();
        MarkerData marker = storage.get(MarkerData::load, MARKER);
        if ("setup".equals(System.getenv("HEARTHBOUND_CF07_MODE"))
                && (verb.equals("physical-light") || verb.equals("physical-template"))) {
            if (!CropTickWitness.physical(scenario.trialId()) || !scenario.trialId().equals(System.getenv("HEARTHBOUND_TICK_SLOT"))
                    || marker != null || !Files.notExists(root.resolve("data/" + MARKER + ".dat"))
                    || !Files.notExists(side) || !Files.notExists(journal) || !Files.notExists(claimFile))
                throw new IOException("unverified or previously published setup");
            var choice = scenario.choices().get(0);
            return verb.equals("physical-light") ? plotLight(level, choice)
                    : "GUARD " + CropGuardWitness.capture(level, choice).evidence();
        }
        if (verb.equals("incomplete") || verb.equals("claim-only")) {
            if (verb.equals("claim-only") && !scenario.trialId().equals("reservation-claim-cut"))
                throw new IOException("wrong publication cut slot");
            if (marker != null || Files.exists(root.resolve("data/" + MARKER + ".dat"))
                    || Files.exists(side) || Files.exists(journal)) throw new IOException("existing publication");
            reservations.createNewFixture();
            if (verb.equals("claim-only")) return verb;
            marker = new MarkerData(world.toString(), run, context.digest(), "INCOMPLETE");
            storage.set(MARKER, marker);
            marker.setDirty();
            return verb;
        }
        if (marker == null) {
            if (verb.equals("inspect") && Files.notExists(root.resolve("data/" + MARKER + ".dat"))
                    && Files.notExists(side) && Files.notExists(journal))
                return Files.notExists(claimFile) ? "ABSENT" : "HELD";
            throw new IOException("missing marker");
        }
        if (!world.toString().equals(marker.world) || !run.equals(marker.run) || !context.digest().equals(marker.digest))
            throw new IOException("marker binding disagreement");
        if (verb.equals("physical-guard") || verb.equals("physical-light")) {
            if (!CropTickWitness.physical(scenario.trialId()) || !scenario.trialId().equals(System.getenv("HEARTHBOUND_TICK_SLOT"))
                    || !marker.state.equals("READY") || !Arrays.equals(read(side, 8192), context.canonical()))
                throw new IOException("unverified physical observer");
            reservations.state();
            var choice = scenario.choices().get(0);
            return verb.equals("physical-light") ? plotLight(level, choice) : "GUARD " + CropGuardWitness.capture(level, choice).evidence();
        }
        if (verb.startsWith("reservation-")) {
            if (!marker.state.equals("READY") || !Arrays.equals(read(side, 8192), context.canonical()))
                throw new IOException("fixture ownership is unverified");
            var state = reservations.state();
            if (verb.equals("reservation-status"))
                return "OWNER " + context.digest() + " " + state + " " + scenario.choices().get(0).targets().size();
            if (!RESERVATION_TESTS.contains(scenario.trialId()) || !scenario.trialId().equals(System.getenv("HEARTHBOUND_TICK_SLOT")))
                throw new IOException("wrong reservation test");
            // Change only the measurement input, producing a distinct context over the same world and candidates.
            String otherMeasurement = (fields[5].charAt(0) == '0' ? "1" : "0") + fields[5].substring(1);
            var other = new CropFixtureContext(scenario, world,
                    new CropFixtureContext.Inputs(fields[1], fields[2], fields[3], fields[4], otherMeasurement));
            var foreign = new CropReservations(root, world, other.digest(), scenario);
            byte[] before = read(claimFile, 65536);
            boolean refused;
            if (verb.equals("reservation-foreign")) {
                try {
                    foreign.createFixture();
                    refused = false;
                } catch (IOException conflict) { refused = true; }
            } else if (verb.equals("reservation-foreign-acquire") || verb.equals("reservation-foreign-release")
                    || verb.equals("reservation-foreign-release-proof")) {
                refused = CropTickWitness.challengeForeign(level, foreign, root, world, scenario, verb.equals("reservation-foreign-acquire"));
            } else throw new IllegalArgumentException("unknown reservation probe");
            if (!refused) throw new IOException("foreign request succeeded");
            if (reservations.state() != state || !Arrays.equals(before, read(claimFile, 65536)))
                throw new IOException("foreign request altered reservation");
            if (verb.equals("reservation-foreign-release-proof")) {
                try {
                    return "REFUSED_ACTIVE " + HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(before));
                } catch (NoSuchAlgorithmException e) { throw new AssertionError(e); }
            }
            return "CONFLICT";
        }
        if (verb.equals("inspect") || verb.equals("preflight")) {
            if (marker.state.equals("INCOMPLETE")) return "HELD";
            if (!marker.state.equals("READY")) throw new IOException("unknown marker state");
            reservations.requireFixture();
            context.verifyBeforeFirstDispatch(fields[6], world, dimension,
                new CropFixtureContext.Marker(world, run, marker.digest, true), read(side, 8192), journal);
            return verb.equals("preflight") ? CropPreflight.inspect(level, scenario.choices().get(0)) : "READY";
        }
        if (!marker.state.equals("INCOMPLETE")) throw new IOException("publication already finalized");
        reservations.requireFixture();
        if (verb.equals("sidecar")) {
            if (Files.exists(journal)) throw new IOException("unexpected journal");
            try (var file = FileChannel.open(side, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
                var buffer = ByteBuffer.wrap(context.canonical());
                while (buffer.hasRemaining()) file.write(buffer);
                file.force(true);
            }
            try (var dir = FileChannel.open(root, StandardOpenOption.READ)) { dir.force(true); }
        } else {
            if (!Arrays.equals(read(side, 8192), context.canonical())) throw new IOException("sidecar mismatch");
            if (verb.equals("journal")) {
                try (var owner = scenario.createScheduler(journal, world.toString())) { }
            } else if (verb.equals("ready")) {
                try (var owner = scenario.openScheduler(journal, world.toString())) {
                    if (owner.clock() != -1 || owner.pending() != null || owner.nextIndex() != 0)
                        throw new IOException("advanced journal");
                    marker.state = "READY";
                    marker.setDirty();
                }
            } else throw new IOException("unknown publication step");
        }
        return verb;
    }
}
