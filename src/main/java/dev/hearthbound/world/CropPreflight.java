package dev.hearthbound.world;

import dev.hearthbound.experiment.EventScenarios.Choice;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.FarmBlock;
import net.minecraft.world.level.chunk.LevelChunk;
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
            if (!level.isInWorldBounds(corner) || !level.getWorldBorder().isWithinBounds(corner)
                    || !corner.equals(BlockPos.of(corner.asLong()))) return "BOUNDS";
        }
        int firstX = lo.getX() >> 4, firstZ = lo.getZ() >> 4;
        var loaded = new LevelChunk[(hi.getX() >> 4) - firstX + 1][(hi.getZ() >> 4) - firstZ + 1];
        for (int x = firstX; x <= hi.getX() >> 4; x++) {
            for (int z = firstZ; z <= hi.getZ() >> 4; z++) {
                var chunk = level.getChunkSource().getChunkNow(x, z);
                if (chunk == null) return "UNLOADED " + x + " " + z;
                loaded[x - firstX][z - firstZ] = chunk;
            }
        }
        for (var target : choice.targets()) {
            var pos = new BlockPos(target.x(), target.y(), target.z());
            var chunk = loaded[(pos.getX() >> 4) - firstX][(pos.getZ() >> 4) - firstZ];
            var soil = chunk.getBlockState(pos.below());
            String location = " " + target.x() + " " + target.y() + " " + target.z();
            if (!soil.is(Blocks.FARMLAND) || soil.getValue(FarmBlock.MOISTURE) != 7
                    || hasBlockEntity(chunk, pos.below())) return "SUPPORT" + location;
            var crop = chunk.getBlockState(pos);
            if (!crop.is(Blocks.WHEAT) || crop.getValue(CropBlock.AGE) != 7
                    || hasBlockEntity(chunk, pos)) return "CROP" + location;
        }
        var guard = new AABB(lo.getX(), lo.getY(), lo.getZ(),
                hi.getX() + 1.0, hi.getY() + 1.0, hi.getZ() + 1.0);
        return VillageEconomyRuntime.inspectCropFixture(level, guard);
    }

    private static boolean hasBlockEntity(LevelChunk chunk, BlockPos pos) {
        // getBlockEntity can consume pending NBT and register it with the level.
        return chunk.getBlockEntities().containsKey(pos) || chunk.getBlockEntityNbt(pos) != null;
    }
}
