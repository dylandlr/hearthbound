package dev.hearthbound.world;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.Tag;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.saveddata.SavedData;

/**
 * Persistent, per-dimension source claims stored with the Minecraft world.
 *
 * A claim is not proof of a physical item transaction. Claims intentionally
 * survive restart and citizen removal until explicit release or admin repair.
 */
public final class HaulClaims extends SavedData {
    private static final String DATA_NAME = "hearthbound_haul_claims";
    private final Map<Long, UUID> claims = new HashMap<>();

    public static HaulClaims get(ServerLevel level) {
        return level.getDataStorage().computeIfAbsent(
            HaulClaims::load, HaulClaims::new, DATA_NAME);
    }

    public static HaulClaims load(CompoundTag tag) {
        HaulClaims data = new HaulClaims();
        ListTag entries = tag.getList("claims", Tag.TAG_COMPOUND);
        for (int i = 0; i < entries.size(); i++) {
            CompoundTag entry = entries.getCompound(i);
            if (entry.hasUUID("owner")) {
                data.claims.put(entry.getLong("source"), entry.getUUID("owner"));
            }
        }
        return data;
    }

    @Override
    public CompoundTag save(CompoundTag tag) {
        ListTag entries = new ListTag();
        claims.forEach((source, owner) -> {
            CompoundTag item = new CompoundTag();
            item.putLong("source", source);
            item.putUUID("owner", owner);
            entries.add(item);
        });
        tag.put("claims", entries);
        return tag;
    }

    public static boolean claim(ServerLevel level, BlockPos source, UUID citizenId) {
        if (!CropOwnershipBridge.allowNativeClaim(level, source, citizenId)) return false;
        HaulClaims data = get(level);
        UUID existing = data.claims.putIfAbsent(source.asLong(), citizenId);
        if (existing == null) data.setDirty();
        return existing == null || existing.equals(citizenId);
    }

    public static void release(ServerLevel level, BlockPos source, UUID citizenId) {
        HaulClaims data = get(level);
        if (data.claims.remove(source.asLong(), citizenId)) data.setDirty();
    }

    /**
     * Operator-initiated repair with optimistic owner matching.
     * Never removes a claim if its owner has changed since inspection.
     * Caller MUST separately verify physical cargo and inventories.
     */
    public static boolean releaseIfOwned(ServerLevel level, BlockPos source, UUID expectedOwner) {
        HaulClaims data = get(level);
        boolean removed = data.claims.remove(source.asLong(), expectedOwner);
        if (removed) data.setDirty();
        return removed;
    }

    public static int count(ServerLevel level) {
        return get(level).claims.size();
    }

    /** Exact read-only inventory for ownership enrollment; unreadable files are not empty state. */
    static Map<Long, UUID> ownershipSnapshot(ServerLevel level) {
        var path = level.getServer().getWorldPath(net.minecraft.world.level.storage.LevelResource.ROOT).resolve("data/" + DATA_NAME + ".dat");
        if (!java.nio.file.Files.notExists(path)) {
            try {
                if (!java.nio.file.Files.isRegularFile(path, java.nio.file.LinkOption.NOFOLLOW_LINKS) || java.nio.file.Files.size(path) > 16 * 1024 * 1024) throw new IllegalStateException("Invalid haul store file");
                CompoundTag disk = net.minecraft.nbt.NbtIo.readCompressed(path.toFile()).getCompound("data");
                if (!disk.contains("claims", Tag.TAG_LIST)) throw new IllegalStateException("Missing native haul claim list");
                ListTag claims = disk.getList("claims", Tag.TAG_COMPOUND);
                if (claims.size() != ((ListTag)disk.get("claims")).size() || claims.size() > 4096) throw new IllegalStateException("Invalid native haul claim list");
                var seen = new java.util.HashSet<Long>();
                for (int i=0;i<claims.size();i++) { CompoundTag row=claims.getCompound(i); if (!row.contains("source",Tag.TAG_LONG)||!row.hasUUID("owner")||!seen.add(row.getLong("source"))) throw new IllegalStateException("Malformed or duplicate native haul claim"); }
            } catch (java.io.IOException bad) { throw new IllegalStateException("Unreadable native haul claims", bad); }
        }
        HaulClaims existing = level.getDataStorage().get(HaulClaims::load, DATA_NAME);
        if (existing == null && !java.nio.file.Files.notExists(path)) throw new IllegalStateException("Unreadable native haul claims");
        return existing == null ? Map.of() : Map.copyOf(existing.claims);
    }

    public static UUID owner(ServerLevel level, BlockPos source) {
        return get(level).claims.get(source.asLong());
    }

    public record Snapshot(boolean storePresent, UUID sourceOwner, int totalClaims) {}

    /** Existing state only; may cache a disk read, never creates or refreshes claims. */
    public static Snapshot snapshot(ServerLevel level, BlockPos source) {
        HaulClaims existing = level.getDataStorage().get(HaulClaims::load, DATA_NAME);
        if (existing == null) return new Snapshot(false, null, 0);
        return new Snapshot(true, source == null ? null : existing.claims.get(source.asLong()),
            existing.claims.size());
    }
}
