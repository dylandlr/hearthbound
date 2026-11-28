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
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.storage.LevelResource;

/** CF-07 dedicated disposable-world fixture. Contains no event dispatch or crop action. */
public final class CropPublicationProbe {
    private static final String MARKER = "hearthbound_cf07_v1";
    private CropPublicationProbe() {}

    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        String mode = System.getenv("HEARTHBOUND_CF07_MODE");
        if (!"setup".equals(mode) && !"publish".equals(mode) && !"inspect".equals(mode)) return;
        var node = Commands.literal("hb-cf07").requires(s -> s.hasPermission(4));
        var verbs = switch (mode) {
            case "setup" -> new String[]{"identity", "incomplete"};
            case "publish" -> new String[]{"sidecar", "journal", "ready"};
            default -> new String[]{"inspect"};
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

    static dev.hearthbound.experiment.EventScheduler openSham(Path root, UUID world) throws IOException {
        var scenario = EventScenarios.fromManifest(read(root.getParent().resolve("cf07-input/manifest"),
                EventScenarios.MAX_MANIFEST_BYTES));
        if (scenario.mode() != EventScenarios.Mode.SHAM) throw new IOException("expected sham");
        return scenario.openScheduler(root.resolve("cf07-journal"), world.toString());
    }

    static CropFixtureContext.Marker inspectTickSlot(ServerLevel level, Path root, String slot) throws IOException {
        if (!"READY".equals(apply(level, root, "inspect"))) throw new IOException("fixture not ready");
        var scenario = EventScenarios.fromManifest(read(root.getParent().resolve("cf07-input/manifest"),
                EventScenarios.MAX_MANIFEST_BYTES));
        if (!scenario.trialId().equals(slot) || scenario.mode() != (slot.startsWith("sham-") ? EventScenarios.Mode.SHAM : EventScenarios.Mode.NO_EVENT))
            throw new IOException("unexpected timing scenario");
        MarkerData marker = level.getDataStorage().get(MarkerData::load, MARKER);
        return new CropFixtureContext.Marker(UUID.fromString(marker.world), marker.run, marker.digest, true);
    }

    private static String apply(ServerLevel level, Path root, String verb) throws IOException {
        if (verb.equals("identity")) return "identity " + HearthboundWorldIdentity.get(level);
        Path input = root.getParent().resolve("cf07-input");
        var scenario = EventScenarios.fromManifest(read(input.resolve("manifest"), EventScenarios.MAX_MANIFEST_BYTES));
        var fields = new String(read(input.resolve("binding"), 1024), StandardCharsets.US_ASCII).split("\n", -1);
        if (fields.length != 8 || !fields[7].isEmpty()) throw new IOException("invalid owner binding");
        UUID world = HearthboundWorldIdentity.peek(level);
        if (world == null || !world.toString().equals(fields[0])) throw new IOException("foreign world");
        var context = new CropFixtureContext(scenario, world,
            new CropFixtureContext.Inputs(fields[1], fields[2], fields[3], fields[4], fields[5]));
        String run = scenario.journalRunId(), dimension = level.dimension().location().toString();
        if (!context.digest().equals(fields[6]) || !dimension.equals(scenario.choices().get(0).scope().dimension()))
            throw new IOException("enrollment or level mismatch");
        Path side = root.resolve("cf07-context"), journal = root.resolve("cf07-journal");
        var storage = level.getDataStorage();
        MarkerData marker = storage.get(MarkerData::load, MARKER);
        if (verb.equals("incomplete")) {
            if (marker != null || Files.exists(root.resolve("data/" + MARKER + ".dat"))
                    || Files.exists(side) || Files.exists(journal)) throw new IOException("existing publication");
            marker = new MarkerData(world.toString(), run, context.digest(), "INCOMPLETE");
            storage.set(MARKER, marker);
            marker.setDirty();
            return verb;
        }
        if (marker == null) {
            if (verb.equals("inspect") && Files.notExists(root.resolve("data/" + MARKER + ".dat"))
                    && Files.notExists(side) && Files.notExists(journal)) return "ABSENT";
            throw new IOException("missing marker");
        }
        if (!world.toString().equals(marker.world) || !run.equals(marker.run) || !context.digest().equals(marker.digest))
            throw new IOException("marker binding disagreement");
        if (verb.equals("inspect")) {
            if (marker.state.equals("INCOMPLETE")) return "HELD";
            if (!marker.state.equals("READY")) throw new IOException("unknown marker state");
            context.verifyBeforeFirstDispatch(fields[6], world, dimension,
                new CropFixtureContext.Marker(world, run, marker.digest, true), read(side, 8192), journal);
            return "READY";
        }
        if (!marker.state.equals("INCOMPLETE")) throw new IOException("publication already finalized");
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
