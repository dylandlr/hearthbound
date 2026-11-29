package dev.hearthbound.world;

import dev.hearthbound.experiment.EventScenarios;
import dev.hearthbound.experiment.EventScheduler;
import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.phys.AABB;
import net.minecraftforge.event.level.BlockEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;

/** Native START operation for an enrolled, disposable crop-loss fixture. */
@Mod.EventBusSubscriber(modid = "hearthbound")
public final class CropTreatment {
    private static final int NO_DROP_UPDATE = Block.UPDATE_ALL | Block.UPDATE_SUPPRESS_DROPS;

    record Result(String disposition, List<String> attempts) {
        Result { attempts = List.copyOf(attempts); }
        boolean complete() { return disposition.equals("COMPLETE"); }
    }

    private record Target(BlockPos pos, BlockState crop, BlockState support) {
        boolean matches(ServerLevel level) {
            var chunk = level.getChunkSource().getChunkNow(pos.getX() >> 4, pos.getZ() >> 4);
            return chunk != null && level.getWorldBorder().isWithinBounds(pos)
                    && crop.equals(chunk.getBlockState(pos)) && support.equals(chunk.getBlockState(pos.below()))
                    && !CropPreflight.hasBlockEntity(chunk, pos) && !CropPreflight.hasBlockEntity(chunk, pos.below());
        }
    }

    private record DriftFixture(ServerLevel level, BlockPos first, Target next) {}
    private static DriftFixture driftFixture;
    private CropTreatment() {}

    /** Adversarial fixture: another writer changes the next candidate inside the first write's native callback. */
    @SubscribeEvent
    public static void onNeighborNotify(BlockEvent.NeighborNotifyEvent event) {
        var fault = driftFixture;
        if (fault == null || event.getLevel() != fault.level() || !event.getPos().equals(fault.first())
                || !event.getState().isAir()) return;
        driftFixture = null;
        if (fault.next().matches(fault.level())) {
            var immature = fault.next().crop().setValue(CropBlock.AGE, 6);
            if (!fault.level().setBlock(fault.next().pos(), immature, NO_DROP_UPDATE))
                throw new IllegalStateException("native drift fixture refused");
        }
    }

    static Result apply(ServerLevel level, CropPublicationProbe.Binding binding, EventScheduler scheduler, String slot)
            throws IOException {
        var scenario = binding.scenario();
        var choice = scenario.choices().get(0);
        var pending = scheduler == null ? null : scheduler.pending();
        var world = HearthboundWorldIdentity.peek(level);
        Path root = level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();
        if (!level.getServer().isSameThread() || level.dimension() != Level.OVERWORLD
                || !root.getFileName().toString().equals("cf07-world") || world == null
                || !"inspect".equals(System.getenv("HEARTHBOUND_CF07_MODE"))
                || !slot.equals(System.getenv("HEARTHBOUND_TICK_SLOT")) || !slot.startsWith("physical-")
                || !scenario.trialId().equals(slot) || scenario.mode() != EventScenarios.Mode.TREATMENT
                || !choice.scope().dimension().equals(level.dimension().location().toString())
                || !binding.fixture().digest().equals(binding.digest()) || !binding.runId().equals(scenario.journalRunId())
                || pending == null || !pending.executable() || !world.toString().equals(scheduler.worldId())
                || !scheduler.ownsJournal(root.resolve("cf07-journal")) || !scheduler.runId().equals(binding.runId())
                || !pending.transition().phase().equals("start") || pending.transition().tick() != level.getGameTime()
                || !pending.transition().eventId().equals(choice.event().eventId())
                || Double.compare(pending.transition().severity(), choice.event().severity()) != 0)
            throw new IOException("unbound physical crop START");
        String preflight = CropPreflight.inspect(level, choice);
        if (!preflight.equals("ADMITTED")) throw new IOException("crop preflight " + preflight);
        var lo = choice.scope().minimum();
        var hi = choice.scope().maximum();
        var guard = new AABB(lo.x()-1.0, lo.y()-1.0, lo.z()-1.0, hi.x()+2.0, hi.y()+2.0, hi.z()+2.0);
        if (!level.getEntities((Entity)null, guard, entity -> true).isEmpty()) throw new IOException("occupied crop guard");

        var targets = new ArrayList<Target>();
        for (var point : binding.fixture().intendedSubset()) {
            if (!choice.targets().contains(point)) throw new IOException("crop outside enrolled candidates");
            var pos = new BlockPos(point.x(), point.y(), point.z());
            var chunk = level.getChunkSource().getChunkNow(pos.getX() >> 4, pos.getZ() >> 4);
            if (chunk == null) throw new IOException("crop chunk unavailable after admission");
            targets.add(new Target(pos, chunk.getBlockState(pos), chunk.getBlockState(pos.below())));
        }
        if (!binding.reservations().acquireTransition(scheduler)) throw new IOException("crop START already attempted");
        var attempts = new ArrayList<String>();
        int cut = switch (slot) {
            case "physical-23001-cut-0" -> 0;
            case "physical-23001-cut-1", "physical-23001-crash-1" -> 1;
            case "physical-23001-cut-3" -> 3;
            default -> -1;
        };
        boolean injectDrift = slot.equals("physical-23001-drift");
        for (var target : targets) {
            if (attempts.size() == cut) return new Result("CUT_" + cut, attempts);
            if (!target.matches(level)) return new Result("DRIFT", attempts);
            if (injectDrift && attempts.isEmpty()) {
                if (targets.size() < 2) throw new IOException("drift fixture requires a second target");
                driftFixture = new DriftFixture(level, target.pos(), targets.get(1));
            }
            var p = target.pos();
            String coordinates = p.getX() + "," + p.getY() + "," + p.getZ() + "=";
            try {
                boolean changed = level.setBlock(p, Blocks.AIR.defaultBlockState(), NO_DROP_UPDATE);
                attempts.add(coordinates + changed);
                if (!changed) return new Result("WRITE_REFUSED", attempts);
                if (driftFixture != null) return new Result("DRIFT_FIXTURE_MISSED", attempts);
            } catch (RuntimeException failure) {
                attempts.add(coordinates + "error:" + failure.getClass().getSimpleName());
                return new Result("WRITE_ERROR", attempts);
            } finally {
                driftFixture = null;
            }
        }
        return new Result("COMPLETE", attempts);
    }
}
