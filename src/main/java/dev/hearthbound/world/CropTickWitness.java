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

/** Private, read-only, disposable Forge timing fixture. No subscriptions perform crop actions. */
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
    private boolean open;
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
        if (SLOT == null || !CASES.contains(SLOT) || !"inspect".equals(System.getenv("HEARTHBOUND_CF07_MODE"))) return;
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
                trial.reservations = binding.reservations();
                trial.cropChoice = binding.scenario().choices().get(0);
                if (binding.scenario().mode() == EventScenarios.Mode.SHAM && trial.state.equals("RUNNING")) {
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
        root.then(Commands.literal("ack").then(Commands.argument("digest", StringArgumentType.word()).executes(c -> {
            if (trial == null || !trial.active() || trial.received >= trial.hashes.size()
                    || !trial.hashes.get(trial.received).equals(StringArgumentType.getString(c,"digest")))
                return reply(c.getSource(), "REFUSED");
            if (trial.scheduler != null && (trial.received == 3 || trial.received == 7)) {
                try {
                    var pending = trial.scheduler.pending();
                    long tick = TICKS[trial.received / 2];
                    if (pending == null || !pending.executable() || pending.transition().tick() != tick)
                        throw new IOException("foreign pending transition");
                    if (trial.reservations.state() != CropReservations.State.ACTIVE) throw new IOException("missing transition ownership");
                    trial.scheduler.acknowledge(pending.transition().transitionId(), EventScheduler.Outcome.APPLIED,
                            trial.hashes.get(trial.received), tick);
                    if (pending.transition().phase().equals("end")) {
                        if (SLOT.equals("sham-reservation-end-cut")) {
                            trial.state = "HELD";
                            return reply(c.getSource(), "END_ACK_HELD");
                        }
                        if (SLOT.equals("sham-reservation")) {
                            Path rootPath = trial.level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();
                            trial.foreignEndProof = CropPublicationProbe.apply(trial.level, rootPath, "reservation-foreign-release-proof");
                        }
                        trial.reservations.releaseTransition(trial.scheduler);
                    }
                } catch (IOException | RuntimeException e) { trial.state = "HELD"; return reply(c.getSource(), "HELD"); }
            }
            trial.received++;
            if (trial.boundary == TICKS.length && trial.received == 2 * TICKS.length) trial.state = "COMPLETE";
            return reply(c.getSource(), "ACK " + trial.received);
        })));
        root.then(Commands.literal("receiver-failed").executes(c -> {
            if (trial == null || !trial.active()) return reply(c.getSource(), "REFUSED");
            trial.state = "RECEIVER_FAILED";
            return reply(c.getSource(), trial.state);
        }));
        d.register(root);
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

    private boolean active() { return state.equals("RUNNING") || state.equals("AWAITING_ACK"); }

    @SubscribeEvent public static void stopped(ServerStoppedEvent event) {
        try {
            if (trial != null && trial.scheduler != null) trial.scheduler.close();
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
                    if (transition == null || !transition.executable() || transition.transition().severity() != 0)
                        throw new IOException("unexpected sham transition");
                    if (now == 1200 && !reservations.acquireTransition(scheduler))
                        throw new IOException("transition ownership already consumed");
                }
            }
        } catch (IOException | RuntimeException e) { state = "HELD"; return; }
        order.clear();
        order.add("highest");
        open = true;
        capture("before");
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
        if (t.state.equals("RUNNING") && ++t.boundary == TICKS.length) t.state = "AWAITING_ACK";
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
            for (int x : new int[]{-3,6}) for (int z : new int[]{-3,4})
                if (!level.hasChunkAt(new BlockPos(x,64,z))) throw new IllegalStateException("unloaded guard");
            JsonArray plots = new JsonArray();
            for (int x=0;x<4;x++) for (int z=0;z<2;z++) {
                BlockPos p = new BlockPos(x,64,z);
                var crop = level.getBlockState(p);
                var soil = level.getBlockState(p.below());
                plots.add(x + "," + z + "," + BuiltInRegistries.BLOCK.getKey(crop.getBlock()) + ","
                        + (crop.hasProperty(CropBlock.AGE) ? crop.getValue(CropBlock.AGE) : -1) + ","
                        + BuiltInRegistries.BLOCK.getKey(soil.getBlock()) + ","
                        + (soil.hasProperty(FarmBlock.MOISTURE) ? soil.getValue(FarmBlock.MOISTURE) : -1));
            }
            row.add("plots",plots);
            JsonArray items = new JsonArray();
            var drops = level.getEntitiesOfClass(ItemEntity.class,new AABB(-3,61,-3,7,69,5));
            if (drops.size() > 32) throw new IllegalStateException("item capacity");
            for (var drop : drops) items.add(drop.getUUID()+","+BuiltInRegistries.ITEM.getKey(drop.getItem().getItem())
                    +","+drop.getItem().getCount()+","+drop.getX()+","+drop.getY()+","+drop.getZ());
            row.add("items",items);
            var be = level.getBlockEntity(new BlockPos(5,64,3));
            if (!(be instanceof Container chest) || chest.getContainerSize()!=27) throw new IllegalStateException("missing chest");
            JsonArray stock = new JsonArray();
            for (int i=0;i<chest.getContainerSize();i++) {
                var stack=chest.getItem(i);
                if (!stack.isEmpty()) stock.add(i+","+BuiltInRegistries.ITEM.getKey(stack.getItem())+","+stack.getCount());
            }
            row.add("chest",stock);
            String raw = row.toString();
            byte[] bytes = raw.getBytes(StandardCharsets.UTF_8);
            if (bytes.length>3500 || records.size()>=14) throw new IllegalStateException("capture capacity");
            String hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
            records.add(raw);
            hashes.add(hash);
        } catch (Exception ex) { state="CAPTURE_FAILED"; }
    }
}
