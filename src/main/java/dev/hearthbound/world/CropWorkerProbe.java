package dev.hearthbound.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.commands.arguments.EntityArgument;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.npc.Villager;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraftforge.common.world.ForgeChunkManager;
import net.minecraftforge.event.entity.living.LivingEvent;
import net.minecraftforge.event.server.ServerStoppedEvent;
import net.minecraftforge.eventbus.api.EventPriority;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;

/**
 * Disposable, unscheduled ordinary-worker sensing witness. Production commands own
 * enrollment, district configuration, target zero, authored policy and start/stop.
 * The listeners only observe the actual LivingTickEvent around SableController;
 * they never invoke tick/sense/menu/choose or alter actor/economy state. WAIT
 * outcomes still arise through ordinary production settlement; they are not
 * productive work, learning efficacy, or crop-scheduler/custody integration.
 *
 * Reticket is an explicit fixture control: it owns one bounded force-ticking chunk
 * ticket and releases only its own previous ticket. Snapshot reads getChunkNow
 * before any block access. The stale/unloaded arm also moves out of sensor range;
 * it does not establish an isolated in-range unloaded-sensing result. Crop fixture
 * custody rejection remains untouched, and this probe cannot arm a crop scheduler.
 */
@Mod.EventBusSubscriber(modid = "hearthbound")
public final class CropWorkerProbe {
    private static final String SCHEMA = "hearthbound.crop-worker-probe.v1";
    private static final int MAX_FRAMES = 192, MAX_COMMANDS = 512, MAX_RECORDS = 2048;
    private static final int MAX_RESPONSE_BYTES = 196608;
    private static final BlockPos ORIGIN = new BlockPos(2043, 64, -9);
    private static CropWorkerProbe trial;

    private final ServerLevel level;
    private final Villager actor;
    private final VillageEconomyRuntime.Data data;
    private final UUID world;
    private final List<JsonObject> frames = new ArrayList<>();
    private int commands, recordCursor;
    private Integer ticketX, ticketZ;
    private String state = "CAPTURING", reason = "";
    private long openTick = -1;
    private int openActorTick = -1;

    private CropWorkerProbe(ServerLevel level, Villager actor, VillageEconomyRuntime.Data data) {
        this.level = level;
        this.actor = actor;
        this.data = data;
        this.world = HearthboundWorldIdentity.peek(level);
    }

    private static boolean configured() {
        return "1".equals(System.getenv("HEARTHBOUND_CROP_WORKER_PROBE"))
                && "inspect".equals(System.getenv("HEARTHBOUND_CF07_MODE"))
                && System.getenv("HEARTHBOUND_TICK_SLOT") == null
                && !"1".equals(System.getenv("HEARTHBOUND_CROP_ACTOR_PROBE"));
    }

    private static void require(boolean condition, String reason) {
        if (!condition) throw new IllegalStateException(reason);
    }

    private static void context(CommandSourceStack source) {
        ServerLevel level = source.getLevel();
        require(configured() && source.hasPermission(4) && level.getServer().isSameThread()
                && level.getServer().isDedicatedServer() && level.dimension() == Level.OVERWORLD
                && level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize()
                        .getFileName().toString().equals("cf07-world")
                && HearthboundWorldIdentity.peek(level) != null, "unbound worker probe");
    }

    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        if (!configured()) return;
        var root = Commands.literal("hb-crop-worker").requires(s -> s.hasPermission(4));
        root.then(Commands.literal("bind").then(Commands.argument("actor", EntityArgument.entity())
                .executes(c -> execute(c.getSource(), "bind", EntityArgument.getEntity(c, "actor"), 0))));
        for (String operation : List.of("snapshot", "status", "reticket", "stop"))
            root.then(Commands.literal(operation).executes(c -> execute(c.getSource(), operation, null, 0)));
        root.then(Commands.literal("frames").then(Commands.argument("offset", IntegerArgumentType.integer(0, MAX_FRAMES))
                .executes(c -> execute(c.getSource(), "frames", null, IntegerArgumentType.getInteger(c, "offset")))));
        dispatcher.register(root);
    }

    private static int execute(CommandSourceStack source, String operation, Object selected, int offset) {
        JsonObject result;
        try {
            context(source);
            if (operation.equals("bind")) {
                require(trial == null, "worker probe already bound; no rebind");
                require(selected instanceof Villager, "worker must be a villager");
                Villager actor = (Villager) selected;
                var data = source.getLevel().getDataStorage().get(VillageEconomyRuntime.Data::load,
                        VillageEconomyRuntime.STORE);
                require(data != null && !data.enabled && !data.draining, "bind after enrollment and before start");
                var candidate = new CropWorkerProbe(source.getLevel(), actor, data);
                candidate.checkWorker();
                require(!VillageEconomyRuntime.memory(actor).getBoolean("active"), "worker already active");
                trial = candidate;
            }
            require(trial != null && trial.level == source.getLevel()
                    && trial.world.equals(HearthboundWorldIdentity.peek(source.getLevel())), "foreign or absent worker trial");
            require(trial.commands++ < MAX_COMMANDS, "worker command capacity");
            if (operation.equals("reticket")) {
                require(trial.state.equals("CAPTURING"), "worker capture is not active");
                trial.checkWorker();
                trial.reticket();
            } else if (operation.equals("stop")) {
                require(!trial.data.enabled && !trial.data.draining, "stop the production village first");
                trial.releaseTicket();
                if (trial.state.equals("CAPTURING")) trial.state = "STOPPED";
            }
            result = trial.envelope(operation);
            if (operation.equals("bind") || operation.equals("snapshot")) {
                trial.checkWorker();
                result.add("snapshot", trial.snapshot(0));
            } else if (operation.equals("frames")) {
                require(offset <= trial.frames.size(), "frame offset beyond captured prefix");
                var page = new JsonArray();
                if (offset < trial.frames.size()) page.add(trial.frames.get(offset));
                result.addProperty("offset", offset);
                result.addProperty("next", offset + page.size());
                result.addProperty("total", trial.frames.size());
                result.add("frames", page);
            }
            require(result.toString().getBytes(StandardCharsets.UTF_8).length <= MAX_RESPONSE_BYTES,
                    "worker response capacity");
        } catch (RuntimeException failure) {
            result = new JsonObject();
            result.addProperty("schema", SCHEMA); result.addProperty("operation", operation);
            result.addProperty("status", "REFUSED"); result.addProperty("reason", failure.toString());
        }
        String response = "CFW " + result.toString();
        source.sendSuccess(() -> Component.literal(response), false);
        return result.get("status").getAsString().equals("OK") ? 1 : 0;
    }

    private void checkWorker() {
        require(level.getServer().isSameThread() && actor.level() == level && actor.isAlive()
                && level.getEntity(actor.getUUID()) == actor && world.equals(HearthboundWorldIdentity.peek(level))
                && world.equals(data.world), "worker identity or server context changed");
        require(data.citizens.size() == 1 && data.citizens.contains(actor.getUUID())
                && VillageEconomyRuntime.controls(actor) && actor.getPersistentData().getBoolean("hearthbound.sable")
                && !NeedServiceRuntime.controls(actor) && !PrivateCommunicationTrial.controls(actor)
                && !SableHauling.active(actor), "worker ownership changed");
        require(data.districts.equals(List.of(VillageEconomyRuntime.District.at(0, ORIGIN)))
                && data.foodTarget == 0 && !data.adaptive && !data.keepTicking && data.failure.isEmpty()
                && data.leases.isEmpty() && data.policies.containsKey(actor.getUUID())
                && data.records.size() <= MAX_RECORDS, "worker fixture configuration changed");
        var memory = VillageEconomyRuntime.memory(actor);
        require(!memory.contains("cargo") && !memory.contains(ServiceProductionBridge.CARGO)
                && (!memory.getBoolean("active") || memory.getString("kind").equals("WAIT"))
                && !memory.getString("phase").equals("HELD"), "unexpected productive work or custody");
        require(data.policies.get(actor.getUUID()).snapshot().stream()
                .allMatch(o -> o.kind() == dev.hearthbound.civilization.VillageWorkPolicy.Kind.WAIT),
                "unexpected productive outcome");
    }

    private void reticket() {
        int x = actor.blockPosition().getX() >> 4, z = actor.blockPosition().getZ() >> 4;
        require((x == 128 || x == 144) && z == 0, "actor outside declared ticket chunks");
        if (ticketX != null && ticketX == x && ticketZ == z) return;
        require(ForgeChunkManager.forceChunk(level, "hearthbound", actor.getUUID(), x, z, true, true),
                "worker force-ticking ticket refused");
        Integer priorX = ticketX, priorZ = ticketZ;
        ticketX = x; ticketZ = z;
        if (priorX != null)
            require(ForgeChunkManager.forceChunk(level, "hearthbound", actor.getUUID(), priorX, priorZ, false, true),
                    "prior worker ticket release refused");
    }

    private void releaseTicket() {
        if (ticketX == null) return;
        require(ForgeChunkManager.forceChunk(level, "hearthbound", actor.getUUID(), ticketX, ticketZ, false, true),
                "worker ticket release refused");
        ticketX = null; ticketZ = null;
    }

    private JsonObject envelope(String operation) {
        var row = new JsonObject();
        row.addProperty("schema", SCHEMA); row.addProperty("operation", operation);
        row.addProperty("status", "OK"); row.addProperty("state", state); row.addProperty("reason", reason);
        row.addProperty("world", world.toString()); row.addProperty("tick", level.getGameTime());
        row.addProperty("actorTick", actor.tickCount); row.addProperty("uuid", actor.getUUID().toString());
        row.addProperty("pid", ProcessHandle.current().pid());
        row.addProperty("frameCount", frames.size()); row.addProperty("commands", commands);
        row.addProperty("nativeEvent", "LivingTickEvent"); row.addProperty("observationOnly", true);
        row.add("ticketX", ticketX == null ? JsonNull.INSTANCE : VillageEconomyRuntime.GSON.toJsonTree(ticketX));
        row.add("ticketZ", ticketZ == null ? JsonNull.INSTANCE : VillageEconomyRuntime.GSON.toJsonTree(ticketZ));
        return row;
    }

    private static JsonObject position(long packed) {
        BlockPos pos = BlockPos.of(packed);
        var row = new JsonObject(); row.addProperty("position", packed);
        row.addProperty("x", pos.getX()); row.addProperty("y", pos.getY()); row.addProperty("z", pos.getZ());
        return row;
    }

    private JsonObject snapshot(int offset) {
        var gson = VillageEconomyRuntime.GSON;
        long now = level.getGameTime();
        var row = new JsonObject();
        row.addProperty("world", world.toString()); row.addProperty("dimension", level.dimension().location().toString());
        row.addProperty("tick", now); row.addProperty("actorTick", actor.tickCount);
        row.addProperty("session", data.session.toString()); row.addProperty("enabled", data.enabled);
        row.addProperty("draining", data.draining); row.addProperty("adaptive", data.adaptive);
        row.addProperty("foodTarget", data.foodTarget); row.addProperty("keepTicking", data.keepTicking);
        row.addProperty("failure", data.failure); row.add("districts", gson.toJsonTree(data.districts));
        row.add("citizens", gson.toJsonTree(data.citizens));
        var observed = data.books.getOrDefault(actor.getUUID(), Map.of());
        var book = new JsonArray();
        observed.entrySet().stream().sorted(Map.Entry.comparingByKey()).forEach(entry -> {
            var fact = position(entry.getKey()); fact.add("known", gson.toJsonTree(entry.getValue()));
            fact.addProperty("valid", valid(entry.getValue(), now)); book.add(fact);
        });
        var known = new JsonArray(); var nodes = new JsonArray();
        for (long packed : data.districts.get(0).observed()) {
            var value = observed.get(packed);
            var fact = position(packed); fact.addProperty("valid", valid(value, now));
            fact.add("value", valid(value, now) ? gson.toJsonTree(value) : JsonNull.INSTANCE); known.add(fact);
            BlockPos pos = BlockPos.of(packed);
            var node = position(packed);
            node.addProperty("chunkX", pos.getX() >> 4); node.addProperty("chunkZ", pos.getZ() >> 4);
            node.addProperty("distance", VillageInventory.distance(actor, pos));
            var chunk = level.getChunkSource().getChunkNow(pos.getX() >> 4, pos.getZ() >> 4);
            boolean crop = data.districts.get(0).crops().contains(packed);
            node.addProperty("loaded", chunk != null); node.addProperty("crop", crop);
            if (chunk == null) {
                node.add("block", JsonNull.INSTANCE); node.add("age", JsonNull.INSTANCE); node.add("mature", JsonNull.INSTANCE);
            } else {
                var block = chunk.getBlockState(pos);
                node.addProperty("block", BuiltInRegistries.BLOCK.getKey(block.getBlock()).toString());
                node.add("age", block.hasProperty(CropBlock.AGE) ? gson.toJsonTree(block.getValue(CropBlock.AGE)) : JsonNull.INSTANCE);
                node.add("mature", crop ? gson.toJsonTree(block.is(Blocks.WHEAT)
                        && ((CropBlock) block.getBlock()).isMaxAge(block)) : JsonNull.INSTANCE);
            }
            nodes.add(node);
        }
        var memory = VillageEconomyRuntime.memory(actor);
        var citizen = new JsonObject();
        citizen.addProperty("uuid", actor.getUUID().toString());
        citizen.addProperty("x", actor.getX()); citizen.addProperty("y", actor.getY()); citizen.addProperty("z", actor.getZ());
        citizen.addProperty("alive", actor.isAlive()); citizen.addProperty("noAi", actor.isNoAi());
        citizen.addProperty("noGravity", actor.isNoGravity()); citizen.addProperty("enrolled", VillageEconomyRuntime.controls(actor));
        citizen.addProperty("active", memory.getBoolean("active")); citizen.addProperty("phase", memory.getString("phase"));
        citizen.addProperty("kind", memory.getString("kind")); citizen.addProperty("satiety", memory.getDouble("satiety"));
        citizen.addProperty("metabolismTick", memory.getLong("metabolismTick"));
        citizen.addProperty("memory", memory.toString()); citizen.add("cargo", gson.toJsonTree(VillageInventory.cargoContents(memory)));
        citizen.add("book", book); citizen.add("known", known);
        citizen.add("outcomes", gson.toJsonTree(data.policies.get(actor.getUUID()).snapshot()));
        row.add("actor", citizen); row.add("nodes", nodes);
        require(offset >= 0 && offset <= data.records.size(), "worker record prefix changed");
        row.addProperty("recordOffset", offset); row.addProperty("recordTotal", data.records.size());
        row.add("records", gson.toJsonTree(data.records.subList(offset, data.records.size())));
        row.add("totals", gson.toJsonTree(data.totals)); row.add("leases", gson.toJsonTree(data.leases));
        return row;
    }

    private static boolean valid(VillageEconomyRuntime.Known known, long now) {
        return known != null && now >= known.fact().tick() && now - known.fact().tick() <= VillageEconomyRuntime.TTL;
    }

    private void capture(String phase) {
        checkWorker();
        require(frames.size() < MAX_FRAMES, "worker frame capacity");
        var row = new JsonObject();
        row.addProperty("sequence", frames.size()); row.addProperty("phase", phase);
        row.addProperty("nativeEvent", "LivingTickEvent");
        row.addProperty("eventPriority", phase.equals("before") ? "HIGHEST" : "LOWEST");
        row.add("snapshot", snapshot(recordCursor));
        require(row.toString().getBytes(StandardCharsets.UTF_8).length < MAX_RESPONSE_BYTES - 4096,
                "worker frame byte capacity");
        frames.add(row); recordCursor = data.records.size();
    }

    private static boolean eligible(LivingEvent.LivingTickEvent event) {
        return trial != null && trial.state.equals("CAPTURING") && trial.data.enabled && event.getEntity() == trial.actor
                && trial.actor.tickCount % 20 == 0;
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void before(LivingEvent.LivingTickEvent event) {
        if (!eligible(event)) return;
        try {
            require(trial.openTick == -1, "unclosed worker LivingTick pair");
            trial.openTick = trial.level.getGameTime(); trial.openActorTick = trial.actor.tickCount;
            trial.capture("before");
        } catch (RuntimeException failure) { trial.state = "HELD"; trial.reason = failure.toString(); }
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void after(LivingEvent.LivingTickEvent event) {
        if (!eligible(event)) return;
        try {
            require(trial.openTick == trial.level.getGameTime() && trial.openActorTick == trial.actor.tickCount,
                    "worker LivingTick pair identity or time changed");
            trial.capture("after"); trial.openTick = -1; trial.openActorTick = -1;
        } catch (RuntimeException failure) { trial.state = "HELD"; trial.reason = failure.toString(); }
    }

    @SubscribeEvent public static void stopped(ServerStoppedEvent event) { trial = null; }
}
