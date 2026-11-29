package dev.hearthbound.world;

import dev.hearthbound.experiment.EventScenarios;
import dev.hearthbound.experiment.EventScheduler;
import java.io.IOException;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import com.mojang.brigadier.arguments.StringArgumentType;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Set;
import java.util.HashSet;
import java.util.UUID;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.Container;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.FarmBlock;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.phys.AABB;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.event.server.ServerStoppedEvent;
import net.minecraftforge.eventbus.api.EventPriority;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;

/** Private timing fixture; physical writes require an enrolled, explicitly named treatment slot. */
@Mod.EventBusSubscriber(modid = "hearthbound")
public final class CropTickWitness {
    private static final long[] TICKS = {1199, 1200, 1201, 1240, 1241, 1260, 1261};
    private static final Set<String> CASES = Set.of(
            "nominal", "miss-start", "miss-end", "backward", "duplicate", "receiver-failure",
            "lost-ack", "late-arm", "border-hold", "sham-nominal", "sham-preflight",
            "sham-start-capture", "sham-start-receipt", "sham-start-ack", "sham-end-capture",
            "sham-end-receipt", "sham-end-ack", "sham-unloaded", "sham-guard-edge",
            "sham-build-height", "sham-world-limit", "sham-packed", "sham-custody-farm",
            "sham-reservation", "sham-reservation-cut", "sham-reservation-end-cut", "reservation-no-event");
    private static final Set<String> PHYSICAL = Set.of(
            "physical-23001-treatment", "physical-23001-sham", "physical-23001-noevent",
            "physical-23002-treatment", "physical-23002-sham", "physical-23002-noevent",
            "physical-23001-cut-0", "physical-23001-cut-1", "physical-23001-cut-3",
            "physical-23001-drift", "physical-23001-crash-1",
            "physical-23001-crash-before-write", "physical-23001-crash-before-after");
    private static final Set<String> HARVEST = Set.of(
            "physical-23001-harvest-treatment", "physical-23001-harvest-sham", "physical-23001-harvest-noevent",
            "physical-23002-harvest-treatment", "physical-23002-harvest-sham", "physical-23002-harvest-noevent");
    static boolean harvest(String slot) { return slot != null && HARVEST.contains(slot); }
    static boolean physical(String slot) { return PHYSICAL.contains(slot) || harvest(slot); }

    static EventScenarios.Mode expectedMode(String slot) {
        if (physical(slot)) {
            if (slot.endsWith("-noevent")) return EventScenarios.Mode.NO_EVENT;
            return slot.endsWith("-sham") ? EventScenarios.Mode.SHAM : EventScenarios.Mode.TREATMENT;
        }
        return slot.startsWith("sham-") ? EventScenarios.Mode.SHAM : EventScenarios.Mode.NO_EVENT;
    }

    private static final String SLOT = System.getenv("HEARTHBOUND_TICK_SLOT");
    private static CropTickWitness trial;

    private final ServerLevel level;
    private final String world, run, context;
    private final List<String> records = new ArrayList<>(), hashes = new ArrayList<>(), order = new ArrayList<>();
    private long observed = -1;
    private int boundary, received;
    private String state = "RUNNING";
    private String rejection;
    private CropReservations reservations;
    private String foreignEndProof;
    private boolean open, harvested;
    private CropPublicationProbe.Binding binding;
    private CropWitnessStore physicalStore;
    private CropTreatment.Result treatment;
    private CropGuardWitness.Snapshot guard;
    private EventScenarios.Choice cropChoice;
    private EventScheduler scheduler;
    private EventScheduler.Intent transition;

    private CropTickWitness(ServerLevel level, String run, String context) {
        this.level = level;
        this.run = run;
        this.context = context;
        world = HearthboundWorldIdentity.peek(level).toString();
        if (level.getGameTime() > 1000) state = "LATE_ARM";
    }

    public static void register(CommandDispatcher<CommandSourceStack> d) {
        if (SLOT == null || (!CASES.contains(SLOT) && !physical(SLOT)) || !"inspect".equals(System.getenv("HEARTHBOUND_CF07_MODE"))) return;
        var root = Commands.literal("hb-tick").requires(s -> s.hasPermission(4));
        root.then(Commands.literal("arm").executes(c -> {
            var source = c.getSource();
            var level = source.getLevel();
            Path path = level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();
            if (trial != null || !level.getServer().isSameThread() || level.dimension() != Level.OVERWORLD
                    || !path.getFileName().toString().equals("cf07-world")) return reply(source, "REFUSED");
            try {
                var binding = CropPublicationProbe.inspectTickSlot(level, path, SLOT);
                trial = new CropTickWitness(level, binding.runId(), binding.digest());
                trial.binding = binding;
                if (physical(SLOT) && trial.state.equals("RUNNING"))
                    trial.physicalStore = CropWitnessStore.open(path.getParent().resolve("physical-witness"), trial.world, trial.run, trial.context, harvest(SLOT) ? 16384 : 4096);
                trial.reservations = binding.reservations();
                trial.cropChoice = binding.scenario().choices().get(0);
                if (binding.scenario().mode() != EventScenarios.Mode.NO_EVENT && trial.state.equals("RUNNING")) {
                    trial.scheduler = binding.scenario().openScheduler(path.resolve("cf07-journal"), trial.world);
                }
                return reply(source, trial.state + " " + level.getGameTime());
            } catch (Exception e) { if (trial != null) trial.state = "HELD"; return reply(source, "REFUSED " + e); }
        }));
        root.then(Commands.literal("status").executes(c -> reply(c.getSource(), trial == null ? "IDLE"
                : trial.state + " " + trial.records.size() + " " + trial.received + " " + trial.observed)));
        root.then(Commands.literal("rejection").executes(c -> reply(c.getSource(),
                trial != null && trial.rejection != null ? trial.rejection : "ABSENT")));
        if (SLOT.equals("sham-reservation")) {
            root.then(Commands.literal("foreign-release").executes(c -> reply(c.getSource(),
                    trial != null && trial.foreignEndProof != null ? trial.foreignEndProof : "ABSENT")));
        }
        root.then(Commands.literal("record").then(Commands.argument("index", IntegerArgumentType.integer(0,13))
                .executes(c -> {
                    int i = IntegerArgumentType.getInteger(c, "index");
                    return reply(c.getSource(), trial != null && i < trial.records.size() ? trial.records.get(i) : "ABSENT");
                })));
        root.then(Commands.literal("ack").then(Commands.argument("digest", StringArgumentType.word()).executes(c ->
                acknowledge(c.getSource(), StringArgumentType.getString(c, "digest"), false))));
        if (physical(SLOT)) {
            root.then(Commands.literal("ack-failed").then(Commands.argument("digest", StringArgumentType.word()).executes(c ->
                    acknowledge(c.getSource(), StringArgumentType.getString(c, "digest"), true))));
            root.then(Commands.literal("treatment").executes(c -> {
                if (trial == null || trial.treatment == null) return reply(c.getSource(), "ABSENT");
                var row = new JsonObject();
                row.addProperty("disposition", trial.treatment.disposition());
                var attempts = new JsonArray();
                trial.treatment.attempts().forEach(attempts::add);
                row.add("attempts", attempts);
                return reply(c.getSource(), row.toString());
            }));
        }
        root.then(Commands.literal("receiver-failed").executes(c -> {
            if (trial == null || !trial.active()) return reply(c.getSource(), "REFUSED");
            trial.state = "RECEIVER_FAILED";
            return reply(c.getSource(), trial.state);
        }));
        d.register(root);
    }

    private static int acknowledge(CommandSourceStack source, String digest, boolean failed) {
        if (trial == null || !trial.active() || trial.received >= trial.hashes.size()
                || !trial.hashes.get(trial.received).equals(digest))
            return reply(source, "REFUSED");
        boolean partial = trial.state.equals("AWAITING_FAILURE") && trial.received == 3;
        if (failed != partial) return reply(source, "REFUSED");
        if (trial.scheduler != null && (trial.received == 3 || trial.received == 7)) {
            try {
                var pending = trial.scheduler.pending();
                long tick = TICKS[trial.received / 2];
                if (pending == null || !pending.executable() || pending.transition().tick() != tick)
                    throw new IOException("foreign pending transition");
                if (trial.reservations.state() != CropReservations.State.ACTIVE) throw new IOException("missing transition ownership");
                if (partial) {
                    trial.scheduler.acknowledge(pending.transition().transitionId(), EventScheduler.Outcome.FAILED,
                            trial.hashes.get(trial.received), null);
                    trial.state = "QUARANTINED";
                    return reply(source, "ACK " + (++trial.received));
                }
                trial.scheduler.acknowledge(pending.transition().transitionId(), EventScheduler.Outcome.APPLIED,
                        trial.hashes.get(trial.received), tick);
                if (pending.transition().phase().equals("end")) {
                    if (SLOT.equals("sham-reservation-end-cut")) {
                        trial.state = "HELD";
                        return reply(source, "END_ACK_HELD");
                    }
                    if (SLOT.equals("sham-reservation")) {
                        Path rootPath = trial.level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();
                        trial.foreignEndProof = CropPublicationProbe.apply(trial.level, rootPath, "reservation-foreign-release-proof");
                    }
                    trial.reservations.releaseTransition(trial.scheduler);
                }
            } catch (IOException | RuntimeException e) { trial.state = "HELD"; return reply(source, "HELD"); }
        }
        trial.received++;
        if (trial.boundary == TICKS.length && trial.received == 2 * TICKS.length) trial.state = "COMPLETE";
        return reply(source, "ACK " + trial.received);
    }

    static boolean challengeForeign(ServerLevel level, CropReservations foreign, Path path, UUID world,
            EventScenarios.Scenario scenario, boolean acquire) throws IOException {
        if (trial != null && trial.level == level && trial.scheduler != null)
            return foreignRefused(foreign, trial.scheduler, acquire);
        try (var scheduler = scenario.openScheduler(path.resolve("cf07-journal"), world.toString())) {
            return foreignRefused(foreign, scheduler, acquire);
        }
    }

    private static boolean foreignRefused(CropReservations foreign, EventScheduler scheduler, boolean acquire) {
        try {
            if (acquire) foreign.acquireTransition(scheduler);
            else foreign.releaseTransition(scheduler);
            return false;
        } catch (IOException conflict) { return true; }
    }

    private static int reply(CommandSourceStack s, String msg) {
        s.sendSuccess(() -> Component.literal("CFT " + msg), false);
        return 1;
    }

    private boolean active() { return state.equals("RUNNING") || state.equals("AWAITING_ACK") || state.equals("AWAITING_FAILURE"); }

    @SubscribeEvent public static void stopped(ServerStoppedEvent event) {
        try {
            if (trial != null) {
                try { if (trial.scheduler != null) trial.scheduler.close(); }
                finally { if (trial.physicalStore != null) trial.physicalStore.close(); }
            }
        } catch (IOException e) { throw new IllegalStateException(e); }
        finally { trial = null; }
    }

    @SubscribeEvent(priority=EventPriority.HIGHEST)
    public static void before(TickEvent.LevelTickEvent event) {
        var t = trial;
        if (t == null || !t.state.equals("RUNNING") || event.phase != TickEvent.Phase.END || event.level != t.level) return;
        long now = t.level.getGameTime();
        if ((SLOT.equals("miss-start") && now == 1200) || (SLOT.equals("miss-end") && now == 1240)) return;
        t.begin(now);
        if (SLOT.equals("duplicate") && now == 1200) t.begin(now);
        if (SLOT.equals("backward") && now == 1200) t.begin(now - 1);
    }

    private void begin(long now) {
        if (!level.getServer().isSameThread()) { state = "WRONG_THREAD"; return; }
        if (now <= observed) { state = now == observed ? "DUPLICATE" : "BACKWARD"; return; }
        if (now > TICKS[boundary]) { state = "MISSED"; observed = now; return; }
        observed = now;
        if (now != TICKS[boundary]) return;
        transition = null;
        try {
            var ownership = reservations.state();
            if (scheduler == null || now <= 1200) {
                if (ownership != CropReservations.State.FIXTURE) throw new IOException("fixture ownership mismatch");
            } else if (ownership != CropReservations.State.ACTIVE
                    && !(now > 1240 && ownership == CropReservations.State.ENDED)) {
                throw new IOException("transition ownership mismatch");
            }
            if (now == 1200 || now == 1240) {
                if (now == 1200) {
                    String result = CropPreflight.inspect(level, cropChoice);
                    if (!result.equals("ADMITTED")) {
                        rejection = result;
                        state = "PREFLIGHT_HELD";
                        return;
                    }
                }
                if (scheduler != null) {
                    transition = scheduler.poll(now);
                    var event = cropChoice.event();
                    if (transition == null || !transition.executable() || event == null
                            || !transition.transition().eventId().equals(event.eventId()) || transition.transition().severity() != event.severity()
                            || !transition.transition().phase().equals(now == 1200 ? "start" : "end")
                            || transition.transition().tick() != now)
                        throw new IOException("unexpected bound transition");
                    if (now == 1200 && binding.scenario().mode() == EventScenarios.Mode.SHAM && !reservations.acquireTransition(scheduler))
                        throw new IOException("transition ownership already consumed");
                }
            }
        } catch (IOException | RuntimeException e) { state = "HELD"; return; }
        order.clear();
        order.add("highest");
        open = true;
        capture("before");
        if (state.equals("RUNNING") && now == 1260 && harvest(SLOT)) {
            // The normal BEFORE frame has already verified the entire fixture and standing subset.
            // END must have settled before any measurement is allowed to consume a crop.
            try {
                if (harvested || (scheduler != null && reservations.state() != CropReservations.State.ENDED))
                    throw new IOException("unsettled harvest");
                for (BlockPos pos : guard.mature()) {
                    if (!level.destroyBlock(pos, true)) throw new IOException("native break refused at " + pos);
                }
                harvested = true;
            } catch (IOException | RuntimeException e) { state = "HELD"; rejection = e.toString(); }
        }
        if (state.equals("RUNNING") && now == 1200 && binding.scenario().mode() == EventScenarios.Mode.TREATMENT) {
            try {
                treatment = CropTreatment.apply(level, binding, scheduler, SLOT);
            } catch (IOException | RuntimeException e) { state = "HELD"; }
        }
    }

    public static void mark(ServerLevel level, String handler) {
        var t = trial;
        if (t != null && t.level == level && t.open && t.state.equals("RUNNING")) t.order.add(handler);
    }

    @SubscribeEvent(priority=EventPriority.LOWEST)
    public static void after(TickEvent.LevelTickEvent event) {
        var t = trial;
        if (t == null || !t.open || !t.state.equals("RUNNING") || event.phase != TickEvent.Phase.END || event.level != t.level) return;
        if (t.observed != t.level.getGameTime() || t.order.size() != 3 || !t.order.contains("perception-watch")
                || !t.order.contains("communication")) { t.state = "HOOK_ORDER"; return; }
        t.order.add("lowest");
        t.capture("after");
        t.open = false;
        if (t.state.equals("RUNNING") && t.observed == 1200 && t.treatment != null && !t.treatment.complete())
            t.state = t.knownFailure() ? "AWAITING_FAILURE" : "HELD";
        if (t.state.equals("RUNNING") && ++t.boundary == TICKS.length) t.state = "AWAITING_ACK";
    }

    private boolean knownFailure() {
        return switch (treatment.disposition()) {
            case "CUT_0", "CUT_1", "CUT_3", "DRIFT" -> true;
            default -> false;
        };
    }

    private boolean guardMatches() {
        var mature = new HashSet<BlockPos>();
        for (var p : cropChoice.targets()) mature.add(new BlockPos(p.x(), p.y(), p.z()));
        String allowedRejection = null;
        if (treatment != null) {
            var subset = binding.intendedSubset();
            int removed = switch (treatment.disposition()) {
                case "COMPLETE" -> subset.size();
                case "CUT_0" -> 0;
                case "CUT_1" -> 1;
                case "CUT_3" -> 3;
                case "DRIFT" -> 2; // first is gone; second is immature
                default -> -1;
            };
            if (removed < 0 || removed > subset.size()) return false;
            for (var p : subset.subList(0, removed)) mature.remove(new BlockPos(p.x(), p.y(), p.z()));
            if (treatment.disposition().equals("DRIFT")) {
                var p = subset.get(1);
                if (!new BlockPos(p.x(), p.y(), p.z()).equals(guard.soleImmature())) return false;
                allowedRejection = "GUARD_BLOCK " + p.x() + " " + p.y() + " " + p.z();
            }
        }
        if (harvested) {
            mature.clear();
            allowedRejection = "GUARD_ENTITY";
        }
        return java.util.Objects.equals(allowedRejection, guard.rejection()) && mature.equals(new HashSet<>(guard.mature()));
    }

    private void capture(String phase) {
        try {
            JsonObject row = new JsonObject();
            row.addProperty("version",1); row.addProperty("slot",SLOT); row.addProperty("world",world);
            row.addProperty("dimension",level.dimension().location().toString());
            row.addProperty("run",run); row.addProperty("context",context);
            row.addProperty("tick",level.getGameTime()); row.addProperty("phase",phase);
            row.addProperty("sequence",records.size());
            row.addProperty("previous",hashes.isEmpty() ? "genesis" : hashes.get(hashes.size()-1));
            if (transition != null) row.addProperty("transition", transition.transition().transitionId());
            row.addProperty("order",String.join(",",order));
            if (physicalStore != null) {
                guard = CropGuardWitness.capture(level, cropChoice);
                row.add("guard", guard.evidence());
            }
            if (physicalStore == null) {
                for (int x : new int[]{-3,6}) for (int z : new int[]{-3,4})
                    if (!level.hasChunkAt(new BlockPos(x,64,z))) throw new IllegalStateException("unloaded guard");
            }
            JsonArray plots = new JsonArray();
            for (int x=0;x<4;x++) for (int z=0;z<2;z++) {
                BlockPos p = new BlockPos(x,64,z);
                var chunk = level.getChunkSource().getChunkNow(x >> 4, z >> 4);
                if (chunk == null) throw new IllegalStateException("unloaded witness plot");
                var crop = chunk.getBlockState(p);
                var soil = chunk.getBlockState(p.below());
                plots.add(x + "," + z + "," + BuiltInRegistries.BLOCK.getKey(crop.getBlock()) + ","
                        + (crop.hasProperty(CropBlock.AGE) ? crop.getValue(CropBlock.AGE) : -1) + ","
                        + BuiltInRegistries.BLOCK.getKey(soil.getBlock()) + ","
                        + (soil.hasProperty(FarmBlock.MOISTURE) ? soil.getValue(FarmBlock.MOISTURE) : -1));
            }
            row.add("plots",plots);
            JsonArray stock = new JsonArray(), items = new JsonArray();
            if (physicalStore != null) {
                for (var element : guard.evidence().getAsJsonArray("entities")) {
                    var e = element.getAsJsonObject();
                    if (e.has("item")) items.add(e.get("uuid").getAsString() + "," + e.get("item").getAsString()
                            + "," + e.get("count") + "," + e.get("x") + "," + e.get("y") + "," + e.get("z"));
                }
                for (var element : guard.evidence().getAsJsonArray("blockEntities")) {
                    var e = element.getAsJsonObject();
                    if (e.get("x").getAsInt() == 5 && e.get("y").getAsInt() == 64 && e.get("z").getAsInt() == 3)
                        stock.addAll(e.getAsJsonArray("stock"));
                }
            } else {
                var drops = level.getEntitiesOfClass(ItemEntity.class,new AABB(-3,61,-3,7,69,5));
                if (drops.size() > 32) throw new IllegalStateException("item capacity");
                for (var drop : drops) items.add(drop.getUUID()+","+BuiltInRegistries.ITEM.getKey(drop.getItem().getItem())
                        +","+drop.getItem().getCount()+","+drop.getX()+","+drop.getY()+","+drop.getZ());
                var be = level.getBlockEntity(new BlockPos(5,64,3));
                if (!(be instanceof Container chest) || chest.getContainerSize()!=27) throw new IllegalStateException("missing chest");
                for (int i=0;i<chest.getContainerSize();i++) {
                    var stack=chest.getItem(i);
                    if (!stack.isEmpty()) stock.add(i+","+BuiltInRegistries.ITEM.getKey(stack.getItem())+","+stack.getCount());
                }
            }
            row.add("items",items);
            row.add("chest",stock);
            String raw = row.toString();
            byte[] bytes = raw.getBytes(StandardCharsets.UTF_8);
            if (bytes.length>(harvest(SLOT) ? 16383 : 3500) || records.size()>=14) throw new IllegalStateException("capture capacity");
            String hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
            if (physicalStore != null) physicalStore.capture(records.size(), bytes);
            records.add(raw);
            hashes.add(hash);
            if (physicalStore != null && !guardMatches()) {
                rejection = guard.rejection() == null ? "UNEXPECTED_CROP_STATE" : guard.rejection();
                state = "WITNESS_HELD";
            }
        } catch (Exception ex) {
            rejection = ex.getClass().getSimpleName() + " " + ex.getMessage();
            state = "CAPTURE_FAILED";
        }
    }
}
