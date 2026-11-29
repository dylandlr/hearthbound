package dev.hearthbound.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import dev.hearthbound.experiment.EventScenarios.Choice;
import dev.hearthbound.experiment.EventScenarios.Position;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.Tag;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.entity.EntityTypeTest;
import net.minecraft.world.phys.AABB;

/** Independent native observations for the registered, sealed eight-plot physical fixture. */
final class CropGuardWitness {
    record Snapshot(JsonObject evidence, String rejection, List<BlockPos> mature, BlockPos soleImmature) {}

    private static final Position MIN = new Position(-2, 62, -2);
    private static final Position MAX = new Position(5, 67, 3);
    private static final int X0 = -3, X1 = 6, Y0 = 61, Y1 = 68, Z0 = -3, Z1 = 4;
    private static final int BLOCKS = (X1-X0+1) * (Y1-Y0+1) * (Z1-Z0+1);
    private static final String AIR = "minecraft:air", WHEAT = "minecraft:wheat[age=7]";
    private static final Set<String> CHEST_FIELDS = Set.of("id", "x", "y", "z", "Items", "keepPacked");
    private static final Set<String> STACK_FIELDS = Set.of("Slot", "Count", "id");
    private static final String TEMPLATE = hashTemplate();

    private CropGuardWitness() {}

    static String templateDigest() { return TEMPLATE; }

    private static boolean plot(int x, int z) { return x >= 0 && x <= 3 && z >= 0 && z <= 1; }

    private static String expected(int x, int y, int z) {
        if (y == Y1) return "minecraft:glowstone";
        if (plot(x,z) && y == 64) return WHEAT;
        if (plot(x,z) && y == 63) return "minecraft:farmland[moisture=7]";
        if (x == -1 && y == 63 && z == -1) return "minecraft:water[level=0]";
        if (x == 5 && y == 64 && z == 3) return "minecraft:chest[facing=north,type=single,waterlogged=false]";
        if (x == X0 || x == X1 || z == Z0 || z == Z1 || y <= 63) return "minecraft:stone";
        return AIR;
    }

    private static String hashTemplate() {
        var text = new StringBuilder("hearthbound:crop-guard-template:v1\nscope\t-3\t61\t-3\t6\t68\t4\n");
        for (int x=X0; x<=X1; x++) for (int y=Y0; y<=Y1; y++) for (int z=Z0; z<=Z1; z++) {
            text.append(x).append('\t').append(y).append('\t').append(z).append('\t')
                    .append(expected(x,y,z)).append('\n');
        }
        text.append("chest\t5\t64\t3\t0\tminecraft:stone\t3\nentities\t0\nminimum-block-light\t9\n");
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(text.toString().getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    private static <T extends Comparable<T>> String property(BlockState state, Property<T> property) {
        return property.getName() + "=" + property.getName(state.getValue(property));
    }

    private static String describe(BlockState state) {
        String name = BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString();
        if (state.getProperties().isEmpty()) return name;
        return name + state.getProperties().stream().sorted(Comparator.comparing(Property::getName))
                .map(p -> property(state, p)).collect(Collectors.joining(",", "[", "]"));
    }

    private static boolean extraChestData(CompoundTag tag) {
        for (String key : tag.getAllKeys()) {
            if (CHEST_FIELDS.contains(key)) continue;
            if ((key.equals("ForgeData") || key.equals("ForgeCaps"))
                    && tag.contains(key, Tag.TAG_COMPOUND) && tag.getCompound(key).isEmpty()) continue;
            return true;
        }
        return false;
    }

    private static JsonObject blockEntity(BlockPos pos, CompoundTag tag) throws IOException {
        var row = new JsonObject();
        row.addProperty("x", pos.getX()); row.addProperty("y", pos.getY()); row.addProperty("z", pos.getZ());
        row.addProperty("type", tag.getString("id"));
        var stock = new JsonArray();
        boolean extra = extraChestData(tag) || tag.getInt("x") != pos.getX()
                || tag.getInt("y") != pos.getY() || tag.getInt("z") != pos.getZ();
        var inventory = tag.getList("Items", Tag.TAG_COMPOUND);
        if (inventory.size() > 27) throw new IOException("guard inventory capacity");
        for (var entry : inventory) {
            var item = (CompoundTag) entry;
            stock.add(Byte.toUnsignedInt(item.getByte("Slot")) + "," + item.getString("id") + "," + item.getByte("Count"));
            if (!STACK_FIELDS.equals(item.getAllKeys())) extra = true;
        }
        row.add("stock", stock);
        row.addProperty("extra", extra);
        return row;
    }

    static Snapshot capture(ServerLevel level, Choice choice) throws IOException {
        if (!level.getServer().isSameThread() || !choice.kind().equals("crop_failure")
                || !choice.scope().dimension().equals(level.dimension().location().toString())
                || !choice.scope().minimum().equals(MIN) || !choice.scope().maximum().equals(MAX)
                || choice.targets().size() != 8
                || !choice.targets().stream().allMatch(p -> p.y()==64 && plot(p.x(),p.z())))
            throw new IOException("guard fixture context");
        int firstX=X0>>4, firstZ=Z0>>4;
        var chunks = new LevelChunk[(X1>>4)-firstX+1][(Z1>>4)-firstZ+1];
        for (int x=firstX; x<=X1>>4; x++) for (int z=firstZ; z<=Z1>>4; z++) {
            var chunk = level.getChunkSource().getChunkNow(x,z);
            if (chunk == null) throw new IOException("unloaded witness chunk " + x + " " + z);
            chunks[x-firstX][z-firstZ] = chunk;
        }
        var states = new LinkedHashMap<String,Integer>();
        var descriptions = new java.util.IdentityHashMap<BlockState,String>();
        byte[] indices = new byte[BLOCKS];
        var mature = new ArrayList<BlockPos>();
        var observedBE = new JsonArray();
        var lights = new JsonArray();
        String rejection = null;
        int violations = 0;
        BlockPos immature = null;
        int at=0;
        for (int x=X0; x<=X1; x++) for (int y=Y0; y<=Y1; y++) for (int z=Z0; z<=Z1; z++) {
            var pos = new BlockPos(x,y,z);
            var chunk = chunks[(x>>4)-firstX][(z>>4)-firstZ];
            var block = chunk.getBlockState(pos);
            String seen = descriptions.computeIfAbsent(block,CropGuardWitness::describe);
            int index = states.computeIfAbsent(seen, k -> states.size());
            if (index > 255) throw new IOException("guard palette capacity");
            indices[at++] = (byte) index;
            boolean candidate = y == 64 && plot(x,z);
            if (candidate && seen.equals(WHEAT)) mature.add(pos);
            if (!expected(x,y,z).equals(seen) && !(candidate && seen.equals(AIR))) {
                violations++;
                if (candidate && seen.equals("minecraft:wheat[age=6]")) immature = pos;
                if (rejection == null) rejection = "GUARD_BLOCK " + x + " " + y + " " + z;
            }
            if (candidate) {
                int light = level.getBrightness(LightLayer.BLOCK,pos);
                lights.add(light);
                if (light < 9) {
                    violations++;
                    if (rejection == null) rejection = "GUARD_LIGHT " + x + " " + y + " " + z;
                }
            }
            // Read live NBT without invoking container getters (which may unpack a loot table).
            // Looking up only the native entity map and pending NBT also avoids materializing an entity.
            var live = chunk.getBlockEntities().get(pos);
            var tag = live == null ? chunk.getBlockEntityNbt(pos) : live.saveWithFullMetadata();
            boolean chest = x == 5 && y == 64 && z == 3;
            boolean valid = tag == null && !chest;
            if (tag != null) {
                if (observedBE.size() >= 16) throw new IOException("guard block entity capacity");
                var row = blockEntity(pos,tag);
                observedBE.add(row);
                var stock = row.getAsJsonArray("stock");
                valid = chest && row.get("type").getAsString().equals("minecraft:chest")
                        && !row.get("extra").getAsBoolean() && stock.size()==1
                        && stock.get(0).getAsString().equals("0,minecraft:stone,3");
            }
            if (!valid) {
                violations++;
                if (rejection == null) rejection = "GUARD_CONTAINER " + x + " " + y + " " + z;
            }
        }
        var entities = new JsonArray();
        var guard = new AABB(X0,Y0,Z0,X1+1,Y1+1,Z1+1);
        var inGuard = new ArrayList<Entity>();
        level.getEntities(EntityTypeTest.forClass(Entity.class), guard, e -> true, inGuard, 33);
        if (inGuard.size() > 32) throw new IOException("guard entity capacity");
        for (var entity : inGuard.stream().sorted(Comparator.comparing(Entity::getUUID)).toList()) {
            var row = new JsonObject();
            row.addProperty("uuid",entity.getUUID().toString());
            row.addProperty("type",BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()).toString());
            row.addProperty("x",entity.getX()); row.addProperty("y",entity.getY()); row.addProperty("z",entity.getZ());
            if (entity instanceof ItemEntity item) {
                row.addProperty("item",BuiltInRegistries.ITEM.getKey(item.getItem().getItem()).toString());
                row.addProperty("count",item.getItem().getCount());
            }
            entities.add(row);
        }
        if (entities.size() != 0) {
            violations++;
            if (rejection == null) rejection = "GUARD_ENTITY";
        }
        var evidence = new JsonObject();
        evidence.addProperty("version",1); evidence.addProperty("template",TEMPLATE);
        var palette = new JsonArray(); states.keySet().forEach(palette::add);
        evidence.add("palette",palette); evidence.addProperty("blocks",Base64.getEncoder().encodeToString(indices));
        evidence.add("blockEntities",observedBE); evidence.add("entities",entities); evidence.add("light",lights);
        evidence.addProperty("rejection",rejection == null ? "" : rejection);
        if (evidence.toString().getBytes(StandardCharsets.UTF_8).length > (CropTickWitness.harvest(System.getenv("HEARTHBOUND_TICK_SLOT")) ? 12000 : 2450))
            throw new IOException("guard frame capacity");
        return new Snapshot(evidence,rejection,List.copyOf(mature),violations == 1 ? immature : null);
    }
}
