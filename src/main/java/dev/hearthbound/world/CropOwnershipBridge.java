package dev.hearthbound.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import dev.hearthbound.civilization.VillageWorkPolicy.Kind;
import dev.hearthbound.civilization.VillageWorkPolicy.Offer;
import dev.hearthbound.experiment.CropOwnership;
import dev.hearthbound.experiment.CropOwnershipJournal;
import dev.hearthbound.experiment.EventScheduler;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.IdentityHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.NbtIo;
import net.minecraft.nbt.Tag;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.npc.Villager;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraftforge.event.server.ServerStoppedEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;

/** Explicit bounded native integration. Every cold reopen is held for reconciliation, even after clean release. */
@Mod.EventBusSubscriber(modid="hearthbound")
public final class CropOwnershipBridge {
    static final String MARKER="hearthbound_crop_ownership_v1";
    private static final String DIRECTORY="crop-ownership-v1";
    private static final Map<ServerLevel,CropOwnershipBridge> LIVE=new IdentityHashMap<>();
    private static final Set<ServerLevel> INACTIVE=java.util.Collections.newSetFromMap(new IdentityHashMap<>());
    private final ServerLevel level;
    private final CropOwnership.Binding binding;
    private final CropOwnershipJournal journal;
    private final Marker marker;
    private final Path directory;
    private final EventScheduler scheduler;
    private final Map<UUID,CropOwnership.Token> workers=new HashMap<>();
    private final Map<Long,Long> eventTicks=new HashMap<>();
    private record Capture(long serial,long tick,String stage,boolean complete) {}
    private final Map<String,Capture> captures=new HashMap<>();
    private String failure="";
    private int evidenceSequence;
    private String markerFileDigest;

    static final class Marker extends SavedData {
        String world,dimension,context,epoch,tip="",schedulerRun,scheduleDigest,mode; long revision;
        Marker() {}
        Marker(CropOwnership.Binding b,UUID e,EventScheduler scheduler,CropOwnership.Mode mode){world=b.world().toString();dimension=b.dimension();context=b.contextDigest();epoch=e.toString();schedulerRun=scheduler.runId();scheduleDigest=scheduler.schedule().digest();this.mode=mode.name();setDirty();}
        static Marker load(CompoundTag tag){if(tag.getInt("schema")!=1)throw new IllegalStateException("unknown ownership marker");Marker m=new Marker();m.world=tag.getString("world");m.dimension=tag.getString("dimension");m.context=tag.getString("context");m.epoch=tag.getString("epoch");m.tip=tag.getString("tip");m.revision=tag.getLong("revision");m.schedulerRun=tag.getString("schedulerRun");m.scheduleDigest=tag.getString("scheduleDigest");m.mode=tag.getString("mode");if(m.schedulerRun.isEmpty()||!m.scheduleDigest.matches("[0-9a-f]{64}"))throw new IllegalStateException("incomplete ownership scheduler binding");CropOwnership.Mode.valueOf(m.mode);UUID.fromString(m.world);UUID.fromString(m.epoch);return m;}
        @Override public CompoundTag save(CompoundTag tag){tag.putInt("schema",1);tag.putString("world",world);tag.putString("dimension",dimension);tag.putString("context",context);tag.putString("epoch",epoch);tag.putString("tip",tip);tag.putLong("revision",revision);tag.putString("schedulerRun",schedulerRun);tag.putString("scheduleDigest",scheduleDigest);tag.putString("mode",mode);return tag;}
    }

    private CropOwnershipBridge(ServerLevel level,CropOwnership.Binding binding,CropOwnershipJournal journal,Marker marker,Path directory,EventScheduler scheduler){this.level=level;this.binding=binding;this.journal=journal;this.marker=marker;this.directory=directory;this.scheduler=scheduler;}

    public static CropOwnershipBridge initialize(ServerLevel level,CropOwnership.Binding binding,EventScheduler scheduler,CropOwnership.Mode mode) throws IOException {
        thread(level);
        if(!"1".equals(System.getenv("HEARTHBOUND_CROP_OWNERSHIP"))||level.dimension()!=Level.OVERWORLD
                ||!binding.world().equals(HearthboundWorldIdentity.get(level))
                ||!binding.dimension().equals(level.dimension().location().toString())||LIVE.containsKey(level))
            throw new IOException("ownership context is not a fresh explicit enrollment");
        if(scheduler==null||mode==null||!scheduler.worldId().equals(binding.world().toString())||!scheduler.ownsJournal(root(level).resolve("ownership-scheduler-v1.log"))
                ||scheduler.pending()!=null||!scheduler.receipts().isEmpty())throw new IOException("unbound fresh scheduler");
        var edges=scheduler.schedule().transitions();
        if(mode==CropOwnership.Mode.NO_EVENT?!edges.isEmpty():(edges.size()!=2||!edges.get(0).phase().equals("start")||!edges.get(1).phase().equals("end")||!edges.get(0).kind().equals("crop_failure")||edges.get(0).tick()<=level.getGameTime()))throw new IOException("unsupported ownership schedule");
        Path directory=root(level).resolve(DIRECTORY);
        if(Files.exists(directory,LinkOption.NOFOLLOW_LINKS)||markerPresent(level))throw new IOException("existing ownership enrollment requires review");
        var d=VillageEconomyRuntime.data(level);
        if(!d.failure.isEmpty()||!d.leases.isEmpty()||d.enabled||d.draining)throw new IOException("unresolved village enrollment");
        for(UUID id:d.citizens){
            if(!(level.getEntity(id) instanceof Villager v)||!v.isAlive()||!VillageEconomyRuntime.controls(v)||hasCargo(v)||VillageEconomyRuntime.memory(v).getBoolean("active"))
                throw new IOException("unresolved actor enrollment");
        }
        try{loadedCustody(level,d.citizens);}catch(RuntimeException unresolved){throw new IOException("unmapped loaded actor custody",unresolved);}
        if(!HaulClaims.ownershipSnapshot(level).isEmpty()||!MillReservations.ownershipSnapshot(level).isEmpty())throw new IOException("unmapped native custody");
        UUID epoch=UUID.randomUUID();
        var journal=CropOwnershipJournal.create(directory,binding,epoch);
        Marker marker=new Marker(binding,epoch,scheduler,mode);
        level.getDataStorage().set(MARKER,marker);
        var bridge=new CropOwnershipBridge(level,binding,journal,marker,directory,scheduler);
        INACTIVE.remove(level);
        LIVE.put(level,bridge);
        try{Files.createDirectory(directory.resolve("evidence"));bridge.checkpoint("ENROLLMENT",null);return bridge;}
        catch(IOException|RuntimeException bad){bridge.failure="ENROLLMENT_FAILED";throw bad;}
    }

    public static CropOwnershipBridge current(ServerLevel level){thread(level);return LIVE.get(level);}
    public static boolean configured(ServerLevel level){thread(level);if(LIVE.containsKey(level)||"1".equals(System.getenv("HEARTHBOUND_CROP_OWNERSHIP")))return true;if(INACTIVE.contains(level))return false;if(Files.exists(root(level).resolve(DIRECTORY),LinkOption.NOFOLLOW_LINKS)||markerPresent(level))return true;INACTIVE.add(level);return false;}
    public static CropOwnershipBridge openFenced(ServerLevel level,CropOwnership.Binding expected) throws IOException {
        thread(level);
        if(LIVE.containsKey(level)||level.dimension()!=Level.OVERWORLD||!expected.world().equals(HearthboundWorldIdentity.peek(level))||!expected.dimension().equals(level.dimension().location().toString()))throw new IOException("foreign or already open ownership context");
        var marker=level.getDataStorage().get(Marker::load,MARKER);
        if(marker==null||!marker.world.equals(expected.world().toString())||!marker.dimension.equals(expected.dimension())||!marker.context.equals(expected.contextDigest()))throw new IOException("missing or foreign native ownership marker");
        Path directory=root(level).resolve(DIRECTORY);
        var journal=CropOwnershipJournal.open(directory,expected,UUID.randomUUID());
        var bridge=new CropOwnershipBridge(level,expected,journal,marker,directory,null);
        bridge.failure=marker.revision<1||!marker.epoch.equals(journal.headerEpoch().toString())||!journal.containsDigest(marker.tip)?"COLD_CHECKPOINT_MISMATCH":"COLD_REOPEN_REQUIRES_REVIEW";
        LIVE.put(level,bridge);INACTIVE.remove(level);return bridge;
    }
    private static boolean markerPresent(ServerLevel level){
        try{return level.getDataStorage().get(Marker::load,MARKER)!=null||Files.exists(root(level).resolve("data/"+MARKER+".dat"),LinkOption.NOFOLLOW_LINKS);}
        catch(RuntimeException unreadable){return true;}
    }
    private static Path root(ServerLevel level){return level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();}
    private static void thread(ServerLevel level){if(level==null||!level.getServer().isSameThread())throw new IllegalStateException("ownership server thread required");}
    private void usable(){
        thread(level);if(!failure.isEmpty()||journal.fenced())throw new IllegalStateException("OWNERSHIP_HELD");
        try{Path saved=root(level).resolve("data/"+MARKER+".dat");if(markerFileDigest==null||!Files.isRegularFile(saved,LinkOption.NOFOLLOW_LINKS)||!markerFileDigest.equals(hash(Files.readAllBytes(saved))))throw new IOException("ownership checkpoint changed outside bridge");}
        catch(IOException bad){failure="NATIVE_MARKER_DRIFT";journal.fence();throw new IllegalStateException("OWNERSHIP_HELD",bad);}
    }
    private static CropOwnershipBridge require(ServerLevel level){var b=LIVE.get(level);if(b==null)throw new IllegalStateException("OWNERSHIP_REOPEN_REQUIRES_REVIEW");b.usable();return b;}

    /** Stops competing action controllers and every restored enrolled runtime without changing their cargo. */
    public static boolean fenceForeignController(ServerLevel level,Villager actor){
        if(!configured(level))return false;
        var b=LIVE.get(level);
        if(b==null||!b.failure.isEmpty()||b.journal.fenced()){
            if(VillageEconomyRuntime.controls(actor)||SableHauling.active(actor)||actor.getPersistentData().getBoolean("hearthbound.sable")){VillageEconomyRuntime.stopMotion(actor);return true;}
            return false;
        }
        if(VillageEconomyRuntime.controls(actor))return false;
        if(SableHauling.active(actor)||NeedServiceRuntime.controls(actor)||PrivateCommunicationTrial.controls(actor)
                ||actor.getPersistentData().contains("hearthbound.civilization.v1")){
            b.failure="UNMAPPED_CONTROLLER";VillageEconomyRuntime.stopMotion(actor);return true;
        }
        return false;
    }

    public static boolean workerAllowed(ServerLevel level){if(!configured(level))return true;try{require(level);return true;}catch(RuntimeException held){return false;}}
    public static boolean allowNativeClaim(ServerLevel level,BlockPos position,UUID citizen){
        // This first explicit native mode supports harvest only. Native haul/mill motors
        // require their own per-write ownership gates before they may join this authority.
        return !configured(level);
    }

    static Set<CropOwnership.Cell> footprint(Offer offer,VillageEconomyRuntime.District s){
        var p=new TreeSet<CropOwnership.Cell>();
        switch(offer.kind()){
            case HARVEST_REPLANT -> p.addAll(CropOwnership.farmResources(cell(BlockPos.of(offer.auxiliary())),cell(BlockPos.of(s.depot()))));
            case MILL_FLOUR -> add(p,s.depot(),s.mill(),s.flour());
            case PREPARE_DOUGH -> add(p,s.flour(),s.water(),s.table(),s.dough());
            case BAKE_BREAD -> add(p,s.dough(),s.furnace(),s.pantry());
            case REFILL_WATER -> add(p,s.water(),s.well());
            case EAT_BREAD -> add(p,s.pantry());
            default -> throw new IllegalArgumentException("read-only action has no mutation footprint");
        }
        return Set.copyOf(p);
    }
    private static void add(Set<CropOwnership.Cell> target,long...positions){for(long p:positions)target.add(cell(BlockPos.of(p)));}
    public static CropOwnership.Cell cell(BlockPos p){return new CropOwnership.Cell(p.getX(),p.getY(),p.getZ());}
    private static BlockPos pos(CropOwnership.Cell p){return new BlockPos(p.x(),p.y(),p.z());}
    private static boolean hasCargo(Villager v){var m=VillageEconomyRuntime.memory(v);return m.contains("cargo")||m.contains(ServiceProductionBridge.CARGO)||SableHauling.active(v);}

    /** Read only loaded entities; an idle ordinary villager has no material/controller representation. */
    private static String foreignCustody(Villager actor,Set<UUID> registered){
        var nativeData=actor.getPersistentData();
        for(String key:java.util.List.of("hearthbound.haul","hearthbound.need_services.v1",VillageEconomyRuntime.KEY,"hearthbound.civilization.v1"))
            if(nativeData.contains(key)&&!nativeData.contains(key,Tag.TAG_COMPOUND))return "MALFORMED_LOADED_CONTROLLER";
        var haul=nativeData.getCompound("hearthbound.haul");
        if(haul.contains("cargo")||SableHauling.active(actor))return "UNMAPPED_LOADED_HAUL_CUSTODY";
        if(!haul.isEmpty()&&(!haul.contains("phase",Tag.TAG_INT)||!haul.hasUUID("jobId")))return "MALFORMED_LOADED_HAUL_HISTORY";
        var service=nativeData.getCompound("hearthbound.need_services.v1");
        if(service.getBoolean("enrolled")||service.contains("optionId")||service.contains("cargo")||service.contains(ServiceProductionBridge.CARGO))return "UNMAPPED_LOADED_SERVICE_OWNER";
        if(nativeData.getBoolean("hearthbound.private_communication_trial.v1")||nativeData.contains("hearthbound.civilization.v1"))return "UNMAPPED_LOADED_CONTROLLER";
        if(!registered.contains(actor.getUUID())&&!nativeData.getCompound(VillageEconomyRuntime.KEY).isEmpty())return "UNMAPPED_LOADED_VILLAGE_OWNER";
        return "";
    }
    private static void loadedCustody(ServerLevel level,Set<UUID> registered){
        for(var entity:level.getAllEntities())if(entity instanceof Villager actor){String reason=foreignCustody(actor,registered);if(!reason.isEmpty())throw new IllegalStateException(reason+":"+actor.getUUID());}
    }

    /** Audit all legacy representations before admitting an owner; unknown means globally held. */
    private void custody(UUID pending,UUID settling){try{custodyChecked(pending,settling);}catch(RuntimeException invalid){failure="CUSTODY_DISAGREEMENT";journal.fence();throw invalid;}}
    private void custodyChecked(UUID pending,UUID settling){
        usable();var d=VillageEconomyRuntime.data(level);
        if(!d.failure.isEmpty()||!binding.world().equals(d.world))throw new IllegalStateException("UNRESOLVED_VILLAGE");
        loadedCustody(level,d.citizens);
        var expectedLeases=new HashMap<String,UUID>();
        for(UUID id:d.citizens){
            if(!(level.getEntity(id) instanceof Villager v)||!v.isAlive()||!VillageEconomyRuntime.controls(v))throw new IllegalStateException("UNRESOLVED_CITIZEN");
            var m=VillageEconomyRuntime.memory(v);
            if(!m.getBoolean("active")){
                if(hasCargo(v)||(!m.getString("phase").isEmpty()&&!m.getString("phase").equals("IDLE")))throw new IllegalStateException("ORPHANED_CUSTODY");
                continue;
            }
            if(!m.hasUUID("optionId")||!m.hasUUID("session")||!m.getUUID("session").equals(d.session)||m.getString("phase").equals("HELD"))throw new IllegalStateException("STALE_WORK");
            UUID operation=m.getUUID("optionId");
            if(operation.equals(pending)){if(hasCargo(v))throw new IllegalStateException("PENDING_CARGO");continue;}
            Kind kind=Kind.valueOf(m.getString("kind"));
            if(kind==Kind.WAIT||kind==Kind.OBSERVE){if(hasCargo(v))throw new IllegalStateException("READ_ONLY_CARGO");continue;}
            if(kind!=Kind.HARVEST_REPLANT)throw new IllegalStateException("UNMAPPED_PRODUCTIVE_SKILL");
            var token=workers.get(operation);
            if(token==null||!token.owner().principal().equals(id)||!token.owner().run().equals(d.session))throw new IllegalStateException("UNMAPPED_WORK");
            Offer offer=VillageEconomyRuntime.GSON.fromJson(m.getString("offer"),Offer.class);
            var site=VillageEconomyRuntime.district(d,m);
            if(!journal.authorizes(token,footprint(offer,site)))throw new IllegalStateException("WORK_OWNERSHIP_DRIFT");
            for(String key:VillageEconomyRuntime.locks(offer,site))if(expectedLeases.put(key,operation)!=null)throw new IllegalStateException("ALIASED_LEASE");
        }
        if(!expectedLeases.equals(d.leases))throw new IllegalStateException("UNMAPPED_VILLAGE_LEASE");
        if(!HaulClaims.ownershipSnapshot(level).isEmpty())throw new IllegalStateException("UNMAPPED_HAUL");
        if(!MillReservations.ownershipSnapshot(level).isEmpty())throw new IllegalStateException("UNMAPPED_MILL");
        for(var c:journal.snapshot().claims())if(c.token().owner().domain()==CropOwnership.Domain.WORKER&&c.state()!=CropOwnership.State.RELEASED){
            UUID op=c.token().owner().operation();
            if(op.equals(settling)||op.equals(pending))continue;
            if(!(level.getEntity(c.token().owner().principal()) instanceof Villager v)||!VillageEconomyRuntime.memory(v).getBoolean("active")
                    ||!VillageEconomyRuntime.memory(v).hasUUID("optionId")||!VillageEconomyRuntime.memory(v).getUUID("optionId").equals(op))throw new IllegalStateException("ORPHANED_SHARED_CLAIM");
        }
    }
    static boolean acquireWorker(VillageEconomyRuntime.Data d,ServerLevel level,Villager actor,Offer offer){
        if(!configured(level))return true;
        if(offer.kind()!=Kind.HARVEST_REPLANT)return false;
        try{
            var b=require(level);var m=VillageEconomyRuntime.memory(actor);UUID op=m.getUUID("optionId");b.custody(op,null);
            var owner=new CropOwnership.Owner(CropOwnership.Domain.WORKER,actor.getUUID(),d.session,op);
            var result=b.journal.acquireWorker(owner,footprint(offer,VillageEconomyRuntime.district(d,m)));
            if(result.isEmpty())return false;
            var token=result.get();b.workers.put(op,token);
            String proof=b.checkpoint("WORKER_ACQUIRED",token);b.journal.activate(token,proof);b.journal.beginExecution(token);return true;
        }catch(IOException|RuntimeException invalid){var b=LIVE.get(level);if(b!=null)b.failure="WORKER_ACQUISITION_FAILED";throw new IllegalStateException("OWNERSHIP_HELD",invalid);}
    }

    static void beforeWorkerMutation(ServerLevel level,Villager actor,BlockPos...positions){
        if(!configured(level))return;
        try{
            var b=require(level);b.custody(null,null);var m=VillageEconomyRuntime.memory(actor);var token=b.workers.get(m.getUUID("optionId"));
            Set<CropOwnership.Cell> cells=new HashSet<>();for(BlockPos p:positions)cells.add(cell(p));
            if(token==null||!b.journal.authorizes(token,cells))throw new IllegalStateException("WORKER_WRITE_NOT_OWNED");
            b.journal.recordWitness(token,b.capture("BEFORE_WORKER_WRITE",token,true));
            b.custody(null,null);if(!b.journal.authorizes(token,cells))throw new IllegalStateException("WORKER_WRITE_OWNERSHIP_CHANGED");
        }catch(IOException|RuntimeException invalid){workerFailed(level,actor);throw new IllegalStateException("OWNERSHIP_HELD",invalid);}
    }

    static void afterWorkerSettlement(VillageEconomyRuntime.Data d,ServerLevel level,Villager actor,UUID operation){
        if(!configured(level))return;
        var b=require(level);var token=b.workers.get(operation);if(token==null)return; // Ordinary denied/read-only work owned no resources.
        try{
            b.workerSettlement(d,actor,operation,token);
            String physical=b.capture("WORKER_SETTLED",token,true),checkpoint=b.checkpoint("WORKER_SETTLEMENT_CHECKPOINT",token);
            b.workerSettlement(d,actor,operation,token);
            b.journal.prepareRelease(token,new CropOwnership.Settlement(token,CropOwnership.SettlementKind.WORK_SETTLED,physical,physical,checkpoint,true));
            String release=b.checkpoint("WORKER_RELEASE_PENDING",token);
            b.workerSettlement(d,actor,operation,token);
            b.journal.acknowledgeRelease(token,release);
        }catch(IOException|RuntimeException invalid){b.failure="WORKER_RELEASE_FAILED";b.journal.fence();throw new IllegalStateException("OWNERSHIP_HELD",invalid);}
    }

    /** No serialization or save callback may reintroduce custody between settlement and release. */
    private void workerSettlement(VillageEconomyRuntime.Data d,Villager actor,UUID operation,CropOwnership.Token token){
        usable();
        if(d!=VillageEconomyRuntime.data(level)||level.getEntity(actor.getUUID())!=actor||!actor.isAlive()
                ||!VillageEconomyRuntime.controls(actor)||!actor.getUUID().equals(token.owner().principal())
                ||!d.session.equals(token.owner().run())||!operation.equals(token.owner().operation())
                ||!token.equals(workers.get(operation))||hasCargo(actor)||VillageEconomyRuntime.memory(actor).getBoolean("active")
                ||d.leases.containsValue(operation))throw new IllegalStateException("WORKER_SETTLEMENT_NOT_CLEAR");
        if(d.records.isEmpty())throw new IllegalStateException("WORKER_SETTLEMENT_RECEIPT_MISSING");
        var last=d.records.get(d.records.size()-1);
        if(!last.has("type")||!last.has("job")||!"WORK_SETTLED".equals(last.get("type").getAsString())
                ||!operation.toString().equals(last.get("job").getAsString()))throw new IllegalStateException("WORKER_SETTLEMENT_RECEIPT_MISMATCH");
        custody(null,operation);
    }

    static void workerFailed(ServerLevel level,Villager actor){
        var b=LIVE.get(level);if(b==null)return;
        try{var m=VillageEconomyRuntime.memory(actor);var t=m.hasUUID("optionId")?b.workers.get(m.getUUID("optionId")):null;if(t!=null)b.journal.quarantine(t);}catch(IOException|RuntimeException ignored){/* The global fence remains. */}
        b.failure="WORKER_UNCERTAIN";
    }

    public Optional<CropOwnership.Token> eventAcquire(EventScheduler scheduler,CropOwnership.Mode mode) throws IOException {
        usable();requireScheduler(scheduler);if(!marker.mode.equals(mode.name()))throw new IOException("foreign event mode");var intent=scheduler.pending();long now=level.getGameTime();
        if(intent==null||!intent.executable()||!intent.transition().phase().equals("start")||intent.transition().tick()!=now
                ||!scheduler.worldId().equals(binding.world().toString()))throw new IOException("unbound live ownership START");
        custody(null,null);
        var t=journal.acquireEvent(eventOwner(scheduler),mode,now,now);
        if(t.isPresent())eventTicks.put(t.get().serial(),now);
        return t;
    }
    public static CropOwnership.Owner eventOwner(EventScheduler scheduler){
        var pending=scheduler.pending();if(pending==null)throw new IllegalStateException("event intent missing");
        UUID run=UUID.nameUUIDFromBytes(scheduler.runId().getBytes(StandardCharsets.UTF_8));
        UUID operation=UUID.nameUUIDFromBytes((scheduler.worldId()+"\n"+scheduler.runId()+"\n"+pending.transition().transitionId()).getBytes(StandardCharsets.UTF_8));
        return new CropOwnership.Owner(CropOwnership.Domain.EVENT,UUID.fromString(scheduler.worldId()),run,operation);
    }
    public void eventActivate(CropOwnership.Token token) throws IOException {usable();liveEvent(token);custody(null,null);journal.activate(token,checkpoint("EVENT_ACQUIRED",token));}
    public void eventBegin(CropOwnership.Token token) throws IOException {usable();liveEvent(token);custody(null,null);journal.beginExecution(token);}
    private void eventTick(CropOwnership.Token token){if(token.owner().domain()!=CropOwnership.Domain.EVENT||!Long.valueOf(level.getGameTime()).equals(eventTicks.get(token.serial())))throw new IllegalStateException("event execution not at bound onset");}
    private void liveEvent(CropOwnership.Token token){
        eventTick(token);
        try{requireScheduler(scheduler);var pending=scheduler.pending();if(pending==null||!pending.executable()||pending.transition().index()!=0||!pending.transition().phase().equals("start")||!pending.transition().kind().equals("crop_failure")||pending.transition().tick()!=level.getGameTime()||!eventOwner(scheduler).equals(token.owner()))throw new IOException("event intent is no longer live");}
        catch(IOException bad){throw new IllegalStateException("EVENT_INTENT_NOT_LIVE",bad);}
    }
    public boolean authorizes(CropOwnership.Token token,Set<CropOwnership.Cell> cells){usable();liveEvent(token);custody(null,null);return journal.authorizes(token,cells);}
    public void beforeEventWrite(CropOwnership.Token token,Set<CropOwnership.Cell> cells) throws IOException {
        if(!authorizes(token,cells))throw new IOException("event write not owned");journal.recordWitness(token,capture("BEFORE_EVENT_WRITE",token,true));if(!authorizes(token,cells))throw new IOException("event ownership changed during witness");
    }
    public void eventRelease(CropOwnership.Token token,EventScheduler scheduler) throws IOException {
        thread(level);var current=journal.snapshot();
        if(token==null||token.owner().domain()!=CropOwnership.Domain.EVENT||!token.epoch().equals(current.epoch())
                ||current.claims().stream().noneMatch(c->c.token().equals(token)&&c.state()==CropOwnership.State.EXECUTING))throw new IOException("foreign, stale or unsettled event release request");
        var receipt=eventSettlement(token,scheduler);
        try{
        String physical=capture("EVENT_SETTLED",token,true),checkpoint=checkpoint("EVENT_SETTLEMENT_CHECKPOINT",token);
        if(!receipt.equals(eventSettlement(token,scheduler)))throw new IOException("event settlement changed during checkpoint");
        journal.prepareRelease(token,new CropOwnership.Settlement(token,CropOwnership.SettlementKind.EVENT_START_APPLIED,receipt.evidenceId(),physical,checkpoint,true));
        CropOwnershipProbe.crashBoundary(level,"release-pending",token);
        String release=checkpoint("EVENT_RELEASE_PENDING",token);
        if(!receipt.equals(eventSettlement(token,scheduler)))throw new IOException("event settlement changed before release");
        journal.acknowledgeRelease(token,release);
        }catch(IOException|RuntimeException uncertain){failure="EVENT_RELEASE_UNCERTAIN";journal.fence();throw uncertain;}
    }
    private EventScheduler.Receipt eventSettlement(CropOwnership.Token token,EventScheduler scheduler) throws IOException {
        usable();requireScheduler(scheduler);eventTick(token);
        var receipts=scheduler.receipts();
        if(scheduler.pending()!=null||receipts.size()!=1)throw new IOException("successful START receipt required");
        var receipt=receipts.get(0);
        UUID run=UUID.nameUUIDFromBytes(scheduler.runId().getBytes(StandardCharsets.UTF_8));
        UUID operation=UUID.nameUUIDFromBytes((scheduler.worldId()+"\n"+scheduler.runId()+"\n"+receipt.transitionId()).getBytes(StandardCharsets.UTF_8));
        if(!scheduler.worldId().equals(binding.world().toString())||!token.owner().run().equals(run)||!token.owner().operation().equals(operation)
                ||receipt.index()!=0||receipt.outcome()!=EventScheduler.Outcome.APPLIED||receipt.effectTick()==null||receipt.effectTick()!=level.getGameTime()
                ||!new Capture(token.serial(),level.getGameTime(),"EVENT_EFFECT_AFTER",true).equals(captures.get(receipt.evidenceId())))throw new IOException("foreign or unverified START settlement");
        custody(null,null);return receipt;
    }
    public void quarantine(CropOwnership.Token token,String reason) throws IOException {
        thread(level);var snapshot=journal.snapshot();
        if(token==null||!token.epoch().equals(snapshot.epoch())||snapshot.claims().stream().noneMatch(c->c.token().equals(token)&&c.state()!=CropOwnership.State.RELEASED))throw new IOException("foreign or stale quarantine request");
        try{journal.quarantine(token);}finally{failure=reason;}
    }
    private void requireScheduler(EventScheduler scheduler) throws IOException {if(scheduler==null||scheduler!=this.scheduler||!scheduler.worldId().equals(binding.world().toString())||!scheduler.runId().equals(marker.schedulerRun)||!scheduler.schedule().digest().equals(marker.scheduleDigest)||!scheduler.ownsJournal(root(level).resolve("ownership-scheduler-v1.log")))throw new IOException("foreign native scheduler owner");}

    /** Captures actual loaded native state to an exclusively created, fsynced evaluator evidence file. */
    public String capture(String stage,CropOwnership.Token token) throws IOException {
        return capture(stage,token,false);
    }
    private String capture(String stage,CropOwnership.Token token,boolean requireComplete) throws IOException {
        thread(level);
        if(!stage.matches("[A-Za-z0-9_.-]{1,64}")||++evidenceSequence>2048)throw new IOException("native ownership evidence bound");
        JsonObject value=snapshotJson();boolean complete=value.get("snapshot_complete").getAsBoolean();
        if(requireComplete&&!complete)throw new IOException("native ownership snapshot is incomplete");
        value.addProperty("stage",stage);value.addProperty("evidence_sequence",evidenceSequence);
        Set<CropOwnership.Cell> resources=new TreeSet<>(binding.fullGuard());
        if(token!=null){value.add("token",VillageEconomyRuntime.GSON.toJsonTree(token));for(var claim:journal.snapshot().claims())if(claim.token().equals(token))resources.addAll(claim.resources());}
        JsonArray physical=new JsonArray();
        for(var cell:resources){BlockPos p=pos(cell);var chunk=level.getChunkSource().getChunkNow(p.getX()>>4,p.getZ()>>4);if(chunk==null)throw new IOException("ownership evidence source unloaded");
            JsonObject row=new JsonObject();row.addProperty("x",p.getX());row.addProperty("y",p.getY());row.addProperty("z",p.getZ());row.addProperty("state",chunk.getBlockState(p).toString());
            var be=chunk.getBlockEntities().get(p);if(be!=null)row.addProperty("block_entity",be.saveWithFullMetadata().toString());else if(chunk.getBlockEntityNbt(p)!=null)row.addProperty("pending_block_entity",chunk.getBlockEntityNbt(p).toString());
            physical.add(row);
        }
        value.add("physical",physical);
        byte[] bytes=(value+"\n").getBytes(StandardCharsets.UTF_8);if(bytes.length>8*1024*1024)throw new IOException("native evidence size bound");
        Path path=directory.resolve("evidence").resolve(String.format(java.util.Locale.ROOT,"%04d-%s.json",evidenceSequence,stage));
        try(var file=FileChannel.open(path,StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS)){var data=ByteBuffer.wrap(bytes);while(data.hasRemaining())file.write(data);file.force(true);}
        try(var dir=FileChannel.open(directory.resolve("evidence"),StandardOpenOption.READ)){dir.force(true);}
        String hash=hash(bytes);if(token!=null)captures.put(hash,new Capture(token.serial(),level.getGameTime(),stage,complete));return hash;
    }
    private String checkpoint(String stage,CropOwnership.Token token) throws IOException {
        marker.revision++;marker.tip=journal.journalDigest();marker.setDirty();
        if(!level.getServer().saveEverything(true,true,true))throw new IOException("world save refused");
        Path file=root(level).resolve("data/"+MARKER+".dat");
        CompoundTag saved=NbtIo.readCompressed(file.toFile()).getCompound("data");
        if(saved.getInt("schema")!=1||!saved.getString("world").equals(marker.world)||!saved.getString("dimension").equals(marker.dimension)
                ||!saved.getString("context").equals(marker.context)||!saved.getString("epoch").equals(marker.epoch)
                ||!saved.getString("schedulerRun").equals(marker.schedulerRun)||!saved.getString("scheduleDigest").equals(marker.scheduleDigest)||!saved.getString("mode").equals(marker.mode)
                ||saved.getLong("revision")!=marker.revision||!saved.getString("tip").equals(marker.tip))throw new IOException("world checkpoint readback disagrees");
        try(var channel=FileChannel.open(file,StandardOpenOption.READ)){channel.force(true);}
        markerFileDigest=hash(Files.readAllBytes(file));
        return capture(stage,token,true);
    }
    public JsonObject snapshotJson(){
        thread(level);JsonObject out=new JsonObject();out.addProperty("schema","hearthbound.crop-ownership-native.v1");out.addProperty("world",binding.world().toString());out.addProperty("dimension",binding.dimension());out.addProperty("tick",level.getGameTime());out.addProperty("failure",failure);out.addProperty("fenced",!failure.isEmpty()||journal.fenced());out.addProperty("journal_digest",journal.journalDigest());out.addProperty("journal_records",journal.recordCount());out.addProperty("checkpoint",marker.revision);out.addProperty("scheduler_run",marker.schedulerRun);out.addProperty("schedule_digest",marker.scheduleDigest);out.addProperty("mode",marker.mode);out.add("ownership",VillageEconomyRuntime.GSON.toJsonTree(journal.snapshot()));
        JsonObject errors=new JsonObject();
        try{
            var d=VillageEconomyRuntime.data(level);
            try{out.addProperty("village",d.save(new CompoundTag()).toString());}catch(RuntimeException bad){errors.addProperty("village_serialization",error(bad));}
            out.addProperty("enabled",d.enabled);out.addProperty("draining",d.draining);out.addProperty("village_failure",d.failure);out.add("leases",VillageEconomyRuntime.GSON.toJsonTree(d.leases));out.add("totals",VillageEconomyRuntime.GSON.toJsonTree(d.totals));out.add("records",VillageEconomyRuntime.GSON.toJsonTree(d.records));
            JsonArray actors=new JsonArray();
            for(UUID id:d.citizens){
                JsonObject a=new JsonObject();a.addProperty("citizen",id.toString());
                if(level.getEntity(id)instanceof Villager v){
                    var m=VillageEconomyRuntime.memory(v);a.addProperty("alive",v.isAlive());a.addProperty("memory",m.toString());
                    try{a.addProperty("native",v.saveWithoutId(new CompoundTag()).toString());}catch(RuntimeException bad){errors.addProperty("actor_native_"+id,error(bad));}
                    a.addProperty("active",m.getBoolean("active"));a.addProperty("phase",m.getString("phase"));a.addProperty("kind",m.getString("kind"));a.addProperty("x",v.getX());a.addProperty("y",v.getY());a.addProperty("z",v.getZ());if(m.hasUUID("optionId"))a.addProperty("job",m.getUUID("optionId").toString());if(m.hasUUID("session"))a.addProperty("session",m.getUUID("session").toString());
                    try{a.add("cargo",VillageEconomyRuntime.GSON.toJsonTree(VillageInventory.cargoContents(m)));}catch(RuntimeException bad){errors.addProperty("actor_cargo_"+id,error(bad));}
                    a.addProperty("native_haul_active",SableHauling.active(v));
                }else{a.addProperty("missing",true);}
                actors.add(a);
            }
            out.add("actors",actors);
            JsonArray foreignActors=new JsonArray();
            for(var entity:level.getAllEntities())if(entity instanceof Villager actor){String reason=foreignCustody(actor,d.citizens);if(reason.isEmpty())continue;
                JsonObject row=new JsonObject();row.addProperty("citizen",actor.getUUID().toString());row.addProperty("reason",reason);row.addProperty("alive",actor.isAlive());row.addProperty("x",actor.getX());row.addProperty("y",actor.getY());row.addProperty("z",actor.getZ());row.addProperty("persistent",actor.getPersistentData().toString());foreignActors.add(row);
            }
            out.add("foreign_actors",foreignActors);
        }catch(RuntimeException bad){errors.addProperty("village",error(bad));}
        try{out.add("haul",VillageEconomyRuntime.GSON.toJsonTree(HaulClaims.ownershipSnapshot(level)));}
        catch(RuntimeException bad){errors.addProperty("haul",error(bad));out.add("haul_saved_data",savedCustody("hearthbound_haul_claims"));}
        try{out.add("mills",VillageEconomyRuntime.GSON.toJsonTree(MillReservations.ownershipSnapshot(level)));}
        catch(RuntimeException bad){errors.addProperty("mills",error(bad));out.add("mills_saved_data",savedCustody("hearthbound_mill_reservations_v1"));}
        out.addProperty("snapshot_complete",errors.size()==0);out.add("snapshot_errors",errors);return out;
    }
    /** A malformed legacy store is evidence, never an empty ownership map. */
    private JsonObject savedCustody(String name){
        JsonObject out=new JsonObject();Path path=root(level).resolve("data/"+name+".dat");out.addProperty("path","data/"+name+".dat");
        try{
            out.addProperty("exists",Files.exists(path,LinkOption.NOFOLLOW_LINKS));
            if(!Files.isRegularFile(path,LinkOption.NOFOLLOW_LINKS))return out;
            long size=Files.size(path);out.addProperty("bytes",size);if(size>16*1024*1024){out.addProperty("read_error","native store exceeds evidence bound");return out;}
            byte[] bytes=Files.readAllBytes(path);out.addProperty("sha256",hash(bytes));
            try{String raw=NbtIo.readCompressed(path.toFile()).toString();if(raw.length()<=2*1024*1024)out.addProperty("native",raw);else out.addProperty("decode_error","native NBT exceeds snapshot bound");}
            catch(IOException|RuntimeException bad){out.addProperty("decode_error",error(bad));out.addProperty("raw_prefix_base64",java.util.Base64.getEncoder().encodeToString(java.util.Arrays.copyOf(bytes,Math.min(bytes.length,4096))));}
        }catch(IOException|RuntimeException bad){out.addProperty("read_error",error(bad));}
        return out;
    }
    private static String error(Exception bad){String message=bad.getClass().getSimpleName()+": "+String.valueOf(bad.getMessage());return message.length()>1024?message.substring(0,1024):message;}
    private static String hash(byte[] bytes){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));}catch(java.security.NoSuchAlgorithmException impossible){throw new AssertionError(impossible);}}
    @SubscribeEvent public static void stopped(ServerStoppedEvent event){for(var b:LIVE.values())try{b.journal.close();}catch(IOException ignored){/* No release is inferred from close. */}LIVE.clear();INACTIVE.clear();}
}
