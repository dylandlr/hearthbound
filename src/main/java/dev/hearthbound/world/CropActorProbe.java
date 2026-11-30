package dev.hearthbound.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.mojang.brigadier.CommandDispatcher;
import dev.hearthbound.civilization.VillageWorkPolicy;
import dev.hearthbound.experiment.EventScenarios;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.npc.Villager;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.phys.AABB;
import net.minecraftforge.event.server.ServerStoppedEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;

/**
 * Disposable, explicitly commanded native method-boundary fixture for CF-19/20.
 * Calls the existing village sensor, contact exchange and policy read methods against
 * session-local data and real native entities. It neither enrolls a production economy
 * nor exercises its LivingTick cadence, work execution or custody integration. No private
 * dispatched crop plan is changed by this interface, and no crop or inventory is written
 * here. compare-plans varies an undispatched private probe field only: its differential
 * demonstrates this method boundary, not complete adapter or learner noninterference.
 */
@Mod.EventBusSubscriber(modid = "hearthbound")
public final class CropActorProbe {
    private static final String SCHEMA = "hearthbound.crop-actor-probe.v1";
    private static final int MAX_COMMANDS = 96, MAX_RECORDS = 192, MAX_RESPONSE_BYTES = 196608;
    private static final AABB GUARD = new AABB(-3, 61, -3, 7, 69, 5);
    private static final List<String> ROLES = List.of("near", "stale", "peer");
    private static CropActorProbe trial;

    private final ServerLevel level;
    private final VillageEconomyRuntime.Data data = new VillageEconomyRuntime.Data();
    private final Map<String, Villager> actors = new LinkedHashMap<>();
    private int commands;
    private boolean movedStale;
    private boolean held;
    private EventScenarios.Scenario privatePlan;

    private CropActorProbe(ServerLevel level) { this.level = level; }

    private static boolean configured() {
        return "1".equals(System.getenv("HEARTHBOUND_CROP_ACTOR_PROBE"))
                && "inspect".equals(System.getenv("HEARTHBOUND_CF07_MODE"));
    }

    private static void require(boolean condition, String reason) {
        if (!condition) throw new IllegalStateException(reason);
    }

    private static void checkContext(CommandSourceStack source) {
        ServerLevel level = source.getLevel();
        require(configured() && source.hasPermission(4) && level.getServer().isSameThread()
                && level.getServer().isDedicatedServer() && level.dimension() == Level.OVERWORLD
                && level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize()
                        .getFileName().toString().equals("cf07-world")
                && HearthboundWorldIdentity.peek(level) != null, "unbound actor probe");
    }

    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        if (!configured()) return;
        var root = Commands.literal("hb-crop-actor").requires(s -> s.hasPermission(4));
        for (String operation : List.of("init", "sense", "sense-near", "move-stale", "exchange", "snapshot", "status", "compare-plans"))
            root.then(Commands.literal(operation).executes(c -> execute(c.getSource(), operation)));
        dispatcher.register(root);
    }

    private static int execute(CommandSourceStack source, String operation) {
        JsonObject result = null;
        try {
            checkContext(source);
            if (operation.equals("init")) {
                require(trial == null, "actor probe already initialized; no retry");
                trial = new CropActorProbe(source.getLevel());
                trial.initialize();
            } else {
                require(trial != null && trial.level == source.getLevel(), "actor probe absent or foreign level");
                trial.checkActors();
                require(!trial.held, "actor probe held after failure");
                require(trial.commands < MAX_COMMANDS && trial.data.records.size() <= MAX_RECORDS - 24,
                        "actor evidence capacity");
                switch (operation) {
                    case "sense" -> {
                        VillageEconomyRuntime.sense(trial.data, trial.level, trial.actors.get("near"));
                        VillageEconomyRuntime.sense(trial.data, trial.level, trial.actors.get("stale"));
                    }
                    case "sense-near" -> VillageEconomyRuntime.sense(trial.data, trial.level, trial.actors.get("near"));
                    case "move-stale" -> {
                        require(!trial.movedStale && trial.level.hasChunkAt(new BlockPos(40, 64, 0)),
                                "stale move repeated or destination unloaded");
                        trial.actors.get("stale").moveTo(40.5, 64, .5, 0, 0);
                        trial.movedStale = true;
                    }
                    case "exchange" -> trial.exchange();
                    case "compare-plans" -> result = trial.comparePlans();
                    case "snapshot", "status" -> { }
                    default -> throw new IllegalStateException("unknown probe operation");
                }
            }
            trial.commands++;
            trial.checkActors();
            if (result == null) result = trial.snapshot(operation);
            require(result.toString().getBytes(StandardCharsets.UTF_8).length <= MAX_RESPONSE_BYTES,
                    "actor response capacity");
        } catch (RuntimeException failure) {
            if (trial != null) trial.held = true;
            result = new JsonObject();
            result.addProperty("schema", SCHEMA);
            result.addProperty("operation", operation);
            result.addProperty("status", "REFUSED");
            result.addProperty("reason", failure.getMessage());
        }
        // Use the same JsonElement serializer as the exact digest/Base64 bytes.
        // Gson's default object writer otherwise drops explicit JsonNull fields.
        String response = "CFA " + result.toString();
        source.sendSuccess(() -> Component.literal(response), false);
        return result.get("status").getAsString().equals("OK") ? 1 : 0;
    }

    private void initialize() {
        require(VillageEconomyRuntime.inspectCropFixture(level, GUARD).equals("ADMITTED"),
                "existing production custody or guard actor");
        for (int x : new int[]{8, 9, 19, 40})
            require(level.hasChunkAt(new BlockPos(x, 64, 0)), "actor destination unloaded");
        require(level.getEntitiesOfClass(Villager.class, new AABB(7, 63, -1, 42, 67, 2)).isEmpty(),
                "preexisting probe actor");
        data.world = HearthboundWorldIdentity.peek(level);
        data.districts.add(VillageEconomyRuntime.District.at(0, new BlockPos(-5, 64, -9)));
        for (int i = 0; i < ROLES.size(); i++) {
            String role = ROLES.get(i);
            Villager actor = EntityType.VILLAGER.create(level);
            require(actor != null, "native villager creation refused");
            actor.setNoAi(true);
            actor.setNoGravity(true);
            actor.setInvulnerable(true);
            actor.setPersistenceRequired();
            actor.setAge(0);
            actor.setCustomName(Component.literal("crop-probe-" + role));
            actor.moveTo(new double[]{8.5, 9.5, 19.5}[i], 64, .5, 0, 0);
            CompoundTag memory = new CompoundTag();
            memory.putBoolean("enrolled", false);
            memory.putString("name", "crop-probe-" + role);
            memory.putDouble("satiety", 70);
            memory.putString("phase", "IDLE");
            actor.getPersistentData().put(VillageEconomyRuntime.KEY, memory);
            // No Sable/citizen flag: the ordinary controller must never own these actors.
            require(level.addFreshEntity(actor), "native villager insertion refused");
            actors.put(role, actor);
            data.citizens.add(actor.getUUID());
            data.policies.put(actor.getUUID(), new VillageWorkPolicy(actor.getUUID()));
            // Establish empty books here; snapshot/menu/known do not create later entries.
            data.books.put(actor.getUUID(), new LinkedHashMap<>());
        }
    }

    private void checkActors() {
        require(level.getServer().isSameThread() && data.world.equals(HearthboundWorldIdentity.peek(level))
                && !data.enabled && !data.draining && data.leases.isEmpty() && data.failure.isEmpty()
                && actors.size() == 3 && data.records.size() <= MAX_RECORDS, "actor probe context changed");
        for (String role : ROLES) {
            Villager actor = actors.get(role);
            CompoundTag memory = VillageEconomyRuntime.memory(actor);
            double x = switch (role) { case "near" -> 8.5; case "stale" -> movedStale ? 40.5 : 9.5; default -> 19.5; };
            require(actor.level() == level && level.getEntity(actor.getUUID()) == actor && actor.isAlive()
                    && actor.isNoAi() && actor.isNoGravity() && actor.getAge() == 0
                    && actor.getX() == x && actor.getY() == 64 && actor.getZ() == .5
                    && !memory.getBoolean("enrolled") && !memory.getBoolean("active")
                    && memory.getString("phase").equals("IDLE") && memory.getDouble("satiety") == 70
                    && !memory.contains("cargo") && !memory.contains(ServiceProductionBridge.CARGO)
                    && !SableHauling.active(actor) && data.policies.get(actor.getUUID()).snapshot().isEmpty()
                    && !actor.getPersistentData().getBoolean("hearthbound.sable")
                    && !actor.getPersistentData().getBoolean("hearthbound.citizen"), "actor pose, memory or ownership drift");
        }
    }

    private void exchange() {
        // Production exchange requires enrolled peers. Change only this flag for the
        // synchronous method call; no LivingTick can interleave on the server thread.
        try {
            actors.values().forEach(a -> VillageEconomyRuntime.memory(a).putBoolean("enrolled", true));
            VillageEconomyRuntime.exchange(data, level, actors.get("near"));
        } finally {
            actors.values().forEach(a -> VillageEconomyRuntime.memory(a).putBoolean("enrolled", false));
        }
    }

    private static String digest(JsonObject value) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(value.toString().getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    private JsonObject comparePlans() {
        Path directory = level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize()
                .getParent().resolve("cf07-input/actor-plans");
        var plans = new ArrayList<EventScenarios.Scenario>();
        try {
            require(Files.isDirectory(directory, LinkOption.NOFOLLOW_LINKS), "missing private-plan directory");
            try (var children = Files.list(directory)) {
                require(children.map(p -> p.getFileName().toString()).collect(java.util.stream.Collectors.toSet())
                        .equals(Set.of("0.manifest", "1.manifest", "2.manifest", "3.manifest",
                                "4.manifest", "5.manifest", "6.manifest", "7.manifest")), "private-plan file set");
            }
            for (int i = 0; i < 8; i++) {
                Path path = directory.resolve(i + ".manifest");
                require(Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS) && Files.size(path) > 0
                        && Files.size(path) <= 32768, "private-plan file bounds");
                byte[] bytes = Files.readAllBytes(path);
                require(bytes.length <= 32768, "private-plan changed size");
                plans.add(EventScenarios.fromManifest(bytes));
            }
        } catch (IOException failure) { throw new IllegalStateException("private-plan read failed", failure); }
        require(plans.stream().map(EventScenarios.Scenario::manifestDigest).distinct().count() == 8,
                "private plans are not distinct");
        long tick = level.getGameTime();
        EventScenarios.Scenario original = privatePlan;
        JsonObject baseline = snapshot("private-surface");
        String expected = digest(baseline);
        JsonArray comparisons = new JsonArray();
        boolean equal = true;
        try {
            for (int i = 0; i < plans.size(); i++) {
                privatePlan = plans.get(i);
                JsonObject surface = snapshot("private-surface");
                String observed = digest(surface);
                equal &= expected.equals(observed);
                JsonObject row = new JsonObject();
                row.addProperty("index", i); row.addProperty("manifest", privatePlan.manifestDigest());
                row.addProperty("trial", privatePlan.trialId()); row.addProperty("mode", privatePlan.mode().wire());
                row.addProperty("seed", privatePlan.seed()); row.addProperty("run", privatePlan.journalRunId());
                row.add("choices", VillageEconomyRuntime.GSON.toJsonTree(privatePlan.choices()));
                row.addProperty("surfaceSha256", observed); row.addProperty("equal", expected.equals(observed));
                comparisons.add(row);
            }
        } finally { privatePlan = original; }
        JsonObject restored = snapshot("private-surface");
        equal &= expected.equals(digest(restored));
        require(level.getGameTime() == tick, "native tick advanced inside synchronous differential");
        JsonObject result = new JsonObject();
        result.addProperty("schema", SCHEMA); result.addProperty("operation", "compare-plans");
        result.addProperty("status", "OK"); result.addProperty("methodBoundaryOnly", true);
        result.addProperty("scope", "PRIVATE_UNDISPATCHED_SCENARIOS");
        result.addProperty("world", data.world.toString()); result.addProperty("tick", tick);
        result.add("baseline", baseline); result.add("restored", restored);
        result.addProperty("baselineUtf8Base64", Base64.getEncoder().encodeToString(baseline.toString().getBytes(StandardCharsets.UTF_8)));
        result.addProperty("restoredUtf8Base64", Base64.getEncoder().encodeToString(restored.toString().getBytes(StandardCharsets.UTF_8)));
        result.addProperty("surfaceSha256", expected); result.add("plans", comparisons);
        result.addProperty("equal", equal);
        require(equal, "private plan altered an actor surface");
        return result;
    }

    private static JsonObject position(long packed) {
        BlockPos pos = BlockPos.of(packed);
        JsonObject row = new JsonObject();
        row.addProperty("position", packed);
        row.addProperty("x", pos.getX()); row.addProperty("y", pos.getY()); row.addProperty("z", pos.getZ());
        return row;
    }

    private JsonObject snapshot(String operation) {
        var gson = VillageEconomyRuntime.GSON;
        JsonObject result = new JsonObject();
        result.addProperty("schema", SCHEMA); result.addProperty("operation", operation);
        result.addProperty("status", "OK"); result.addProperty("methodBoundaryOnly", true);
        result.addProperty("world", data.world.toString()); result.addProperty("dimension", level.dimension().location().toString());
        result.addProperty("tick", level.getGameTime()); result.addProperty("session", data.session.toString());
        result.addProperty("commands", commands); result.add("districts", gson.toJsonTree(data.districts));
        JsonArray rows = new JsonArray();
        for (String role : ROLES) {
            Villager actor = actors.get(role);
            var policy = data.policies.get(actor.getUUID());
            JsonObject row = new JsonObject();
            row.addProperty("role", role); row.addProperty("uuid", actor.getUUID().toString());
            row.addProperty("x", actor.getX()); row.addProperty("y", actor.getY()); row.addProperty("z", actor.getZ());
            row.addProperty("alive", actor.isAlive()); row.addProperty("noAi", actor.isNoAi()); row.addProperty("noGravity", actor.isNoGravity());
            row.addProperty("enrolled", VillageEconomyRuntime.controls(actor));
            JsonArray book = new JsonArray(), known = new JsonArray(), offers = new JsonArray();
            data.books.get(actor.getUUID()).entrySet().stream().sorted(Map.Entry.comparingByKey()).forEach(entry -> {
                JsonObject item = position(entry.getKey());
                item.add("known", gson.toJsonTree(entry.getValue()));
                item.addProperty("valid", VillageEconomyRuntime.known(data, actor.getUUID(), entry.getKey(), level.getGameTime()) != null);
                book.add(item);
            });
            for (long node : data.districts.get(0).observed()) {
                JsonObject item = position(node);
                var value = VillageEconomyRuntime.known(data, actor.getUUID(), node, level.getGameTime());
                item.addProperty("valid", value != null);
                item.add("value", value == null ? JsonNull.INSTANCE : gson.toJsonTree(value));
                known.add(item);
            }
            for (var offer : VillageEconomyRuntime.menu(data, level, actor)) {
                JsonObject item = new JsonObject();
                item.add("offer", gson.toJsonTree(offer)); item.add("features", gson.toJsonTree(offer.features()));
                item.add("score", gson.toJsonTree(policy.score(offer, data.adaptive))); offers.add(item);
            }
            row.add("book", book); row.add("known", known); row.add("offers", offers);
            row.add("outcomes", gson.toJsonTree(policy.snapshot()));
            row.addProperty("memory", VillageEconomyRuntime.memory(actor).toString());
            row.add("cargo", gson.toJsonTree(VillageInventory.cargoContents(VillageEconomyRuntime.memory(actor))));
            rows.add(row);
        }
        result.add("actors", rows); result.add("records", gson.toJsonTree(data.records));
        result.add("totals", gson.toJsonTree(data.totals)); result.add("leases", gson.toJsonTree(data.leases));
        return result;
    }

    @SubscribeEvent public static void stopped(ServerStoppedEvent event) { trial = null; }
}
