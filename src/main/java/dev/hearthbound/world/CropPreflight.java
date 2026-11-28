package dev.hearthbound.world;

import dev.hearthbound.experiment.EventScenarios.Choice;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.FarmBlock;
import net.minecraft.world.phys.AABB;

/** Read-only physical admission for a validated, bounded crop fixture context. */
final class CropPreflight {
    private CropPreflight() {}

    static String inspect(ServerLevel level, Choice choice) {
        var scope = choice.scope();
        if (!level.getServer().isSameThread() || !scope.dimension().equals(level.dimension().location().toString()))
            return "CONTEXT";
        var min = scope.minimum();
        var max = scope.maximum();
        // CropFixtureContext checked bounded extents and one-block expansion for overflow.
        var lo = new BlockPos(min.x()-1, min.y()-1, min.z()-1);
        var hi = new BlockPos(max.x()+1, max.y()+1, max.z()+1);
        for (var corner : new BlockPos[]{lo, hi}) {
            if (!corner.equals(BlockPos.of(corner.asLong())) || !level.isInWorldBounds(corner)
                    || !level.getWorldBorder().isWithinBounds(corner)) return "BOUNDS";
        }
        for (int x = lo.getX() >> 4; x <= hi.getX() >> 4; x++) {
            for (int z = lo.getZ() >> 4; z <= hi.getZ() >> 4; z++) {
                if (!level.hasChunk(x, z)) return "UNLOADED " + x + " " + z;
            }
        }
        for (var target : choice.targets()) {
            var pos = new BlockPos(target.x(), target.y(), target.z());
            var soil = level.getBlockState(pos.below());
            String location = " " + target.x() + " " + target.y() + " " + target.z();
            if (!soil.is(Blocks.FARMLAND) || soil.getValue(FarmBlock.MOISTURE) != 7
                    || level.getBlockEntity(pos.below()) != null) return "SUPPORT" + location;
            var crop = level.getBlockState(pos);
            if (!crop.is(Blocks.WHEAT) || crop.getValue(CropBlock.AGE) != 7
                    || level.getBlockEntity(pos) != null) return "CROP" + location;
        }
        var guard = new AABB(lo.getX(), lo.getY(), lo.getZ(),
                hi.getX() + 1.0, hi.getY() + 1.0, hi.getZ() + 1.0);
        return VillageEconomyRuntime.inspectCropFixture(level, guard);
    }
}
