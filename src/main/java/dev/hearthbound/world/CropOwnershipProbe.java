package dev.hearthbound.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import com.mojang.brigadier.arguments.StringArgumentType;
import dev.hearthbound.experiment.CropOwnership;
import dev.hearthbound.experiment.EventScheduler;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.UUID;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.npc.Villager;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.FarmBlock;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.phys.AABB;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.event.entity.living.LivingEvent;
import net.minecraftforge.event.level.BlockEvent;
import net.minecraftforge.event.server.ServerStoppedEvent;
import net.minecraftforge.eventbus.api.EventPriority;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;

/** Explicit disposable-world native ownership acceptance. Never selects or invokes worker skills. */
@Mod.EventBusSubscriber(modid="hearthbound")
public final class CropOwnershipProbe {
    public static final String SCHEMA="hearthbound-crop-ownership-probe-v1";
    private static final List<String> SLOTS=List.of(
        "ow-n01-treatment","ow-n02-sham","ow-n03-noevent","ow-n04-worker-before-pickup",
        "ow-n05-worker-cargo","ow-n06-event-first","ow-n07-disjoint","ow-n08-guard-alias",
        "ow-n09-foreign-entity","ow-n10-start-release","ow-n11-cut-0","ow-n12-cut-1",
        "ow-n12-cut-3","ow-n13-crash-prepared","ow-n13-crash-activated","ow-n14-crash-worker-cargo",
        "ow-n15-crash-release","ow-n16-foreign-release","ow-n17-reentrant",
        "ow-n18-missing","ow-n18-corrupt","ow-n18-orphan","ow-n18-rollback","ow-n19-refusal-retry");
    private static final List<BlockPos> CROPS=List.of(new BlockPos(2048,64,0),new BlockPos(2048,64,1),
        new BlockPos(2049,64,0),new BlockPos(2049,64,1));
    private static final AABB GUARD_BOX=new AABB(2047,63,-1,2051,66,3);
    private static final int MAX_FRAMES=384,MAX_COMMANDS=1024;
    private static CropOwnershipProbe trial;
    private final ServerLevel level;
    private final UUID world;
    private final String slot,context;
    private final CropOwnership.Mode mode;
    private final VillageEconomyRuntime.Data data;
    private final UUID actorId;
    private final long bindGameTick;
    private final int bindActorTick;
    private final long startTick;
    private final List<JsonObject> frames=new ArrayList<>();
    private final List<String> writes=new ArrayList<>();
    private CropOwnershipBridge bridge;
    private EventScheduler scheduler;
    private CropOwnership.Token eventToken;
    private String state="BOUND",eventState="UNSTARTED",reason="";
    private int commands,recordCursor;
    private boolean attempted,ended,retryChecked,challengesChecked,callbackFired,endReleaseChecked;
    private boolean openedFrame;
    private long openedTick=-1;

    private CropOwnershipProbe(ServerLevel level,String slot,String context,boolean reopen) throws IOException {
        this.level=level;this.slot=slot;this.context=context;world=HearthboundWorldIdentity.get(level);
        data=VillageEconomyRuntime.data(level);
        require(data.citizens.size()==1,"exactly one registered fixture worker required");
        actorId=data.citizens.iterator().next();
        Entity entity=level.getEntity(actorId);
        require(reopen || entity instanceof Villager,"loaded fixture worker required");
        bindGameTick=level.getGameTime();bindActorTick=entity instanceof Villager v?v.tickCount:0;
        startTick=slot.equals("ow-n19-refusal-retry")
            ?1200+Math.floorMod(20-Math.floorMod(bindActorTick+1200-bindGameTick,20),20):1200;
        mode=slot.equals("ow-n02-sham")?CropOwnership.Mode.SHAM:
            slot.equals("ow-n03-noevent")?CropOwnership.Mode.NO_EVENT:CropOwnership.Mode.TREATMENT;
        var binding=new CropOwnership.Binding(world,"minecraft:overworld",context,guard());
        String run=UUID.nameUUIDFromBytes((world+":"+slot+":"+context+":scheduler").getBytes(StandardCharsets.UTF_8)).toString();
        var events=mode==CropOwnership.Mode.NO_EVENT?List.<EventScheduler.Event>of():
            List.of(new EventScheduler.Event("ownership-crop","crop_failure",startTick,40,mode==CropOwnership.Mode.SHAM?0:0.5));
        Path schedule=root().resolve("ownership-scheduler-v1.log");
        if(reopen){
            state="FENCED";eventState="REOPEN_HELD";
            try{bridge=CropOwnershipBridge.openFenced(level,binding);}
            catch(IOException|RuntimeException invalid){reason="REOPEN: "+invalid;}
            try{scheduler=EventScheduler.open(schedule,events,world.toString(),run);}
            catch(IOException|RuntimeException invalid){reason+=(reason.isEmpty()?"":"; ")+"SCHEDULER: "+invalid;}
        }else{
            require(bindGameTick<1000,"bind too late for prospective onset");
            require(!data.enabled&&!data.draining&&!data.adaptive&&data.foodTarget==0,"bind stopped authored target-zero worker");
            scheduler=EventScheduler.create(schedule,events,world.toString(),run);
            bridge=CropOwnershipBridge.initialize(level,binding,scheduler,mode);
        }
    }
    public static boolean configured(){
        return "1".equals(System.getenv("HEARTHBOUND_CROP_OWNERSHIP_PROBE"))
            &&"1".equals(System.getenv("HEARTHBOUND_CROP_OWNERSHIP"))
            &&"inspect".equals(System.getenv("HEARTHBOUND_CF07_MODE"))
            &&System.getenv("HEARTHBOUND_TICK_SLOT")==null
            &&!"1".equals(System.getenv("HEARTHBOUND_CROP_WORKER_PROBE"));
    }
    private static void require(boolean value,String message){if(!value)throw new IllegalStateException(message);}
    private Path root(){return level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();}
    private static Set<CropOwnership.Cell> guard(){
        var cells=new TreeSet<CropOwnership.Cell>();
        for(int x=2047;x<=2050;x++)for(int y=63;y<=65;y++)for(int z=-1;z<=2;z++)cells.add(new CropOwnership.Cell(x,y,z));
        return Set.copyOf(cells);
    }
    public static void register(CommandDispatcher<CommandSourceStack> dispatcher){
        if(!configured())return;
        var command=Commands.literal("hb-crop-ownership").requires(s->s.hasPermission(4));
        for(String op:List.of("bind","inspect"))
            command.then(Commands.literal(op).then(Commands.argument("slot",StringArgumentType.word())
                .then(Commands.argument("context",StringArgumentType.word()).executes(c->execute(c.getSource(),op,
                    StringArgumentType.getString(c,"slot"),StringArgumentType.getString(c,"context"),0)))));
        for(String op:List.of("arm","status","snapshot","challenge","challenge-restart","orphan"))
            command.then(Commands.literal(op).executes(c->execute(c.getSource(),op,"","",0)));
        command.then(Commands.literal("records").then(Commands.argument("offset",IntegerArgumentType.integer(0,MAX_FRAMES))
            .executes(c->execute(c.getSource(),"records","","",IntegerArgumentType.getInteger(c,"offset")))));
        dispatcher.register(command);
    }
    private static int execute(CommandSourceStack source,String operation,String slot,String context,int offset){
        JsonObject row;
        try{
            var level=source.getLevel();
            require(configured()&&source.hasPermission(4)&&level.getServer().isSameThread()
                &&level.getServer().isDedicatedServer()&&level.dimension()==Level.OVERWORLD
                &&level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize().getFileName().toString().equals("cf07-world"),"unbound native probe");
            if(operation.equals("bind")||operation.equals("inspect")){
                require(trial==null&&SLOTS.contains(slot)&&context.matches("[0-9a-f]{64}")
                    &&context.equals(System.getenv("HEARTHBOUND_OWNERSHIP_CONTEXT"))
                    &&slot.equals(System.getenv("HEARTHBOUND_OWNERSHIP_SLOT")),"foreign or repeated probe binding");
                trial=new CropOwnershipProbe(level,slot,context,operation.equals("inspect"));
                trial.record(operation.toUpperCase());
            }
            require(trial!=null&&trial.level==level&&trial.world.equals(HearthboundWorldIdentity.peek(level)),"missing/foreign trial");
            require(++trial.commands<=MAX_COMMANDS,"probe command capacity");
            if(operation.equals("arm")){
                require(trial.state.equals("BOUND")&&level.getGameTime()<trial.startTick,"arming changed or late trial");
                trial.state="RUNNING";trial.record("ARMED");
            }else if(operation.equals("challenge"))trial.challenges();
            else if(operation.equals("orphan")){
                require(trial.slot.equals("ow-n18-orphan")&&trial.state.equals("BOUND"),"orphan fixture not authorized");
                require(level.getEntity(trial.actorId) instanceof Villager,"orphan worker unavailable");
                var m=VillageEconomyRuntime.memory((Villager)level.getEntity(trial.actorId));
                require(!m.getBoolean("active")&&!m.contains("cargo"),"orphan fixture has existing custody");
                m.putBoolean("active",true);m.putString("phase","FARM_CROP");m.putString("kind","HARVEST_REPLANT");
                m.putUUID("optionId",UUID.randomUUID());m.putUUID("session",trial.data.session);
                trial.record("DECLARED_ORPHAN_FAULT");
            }else if(operation.equals("challenge-restart")){
                require(trial.state.equals("FENCED")&&!CropOwnershipBridge.workerAllowed(level),"restored worker execution was not fenced");
                boolean denied=trial.bridge==null;
                if(trial.bridge!=null)try{trial.bridge.eventAcquire(trial.scheduler,trial.mode);}catch(IOException|RuntimeException expected){denied=true;}
                require(denied,"restored event acquired ownership");trial.challengesChecked=true;trial.record("REOPEN_EXECUTION_REFUSED");
            }
            row=trial.envelope(operation);
            if(operation.equals("snapshot")||operation.equals("bind")||operation.equals("inspect"))row.add("snapshot",trial.snapshot(0));
            if(operation.equals("records")){
                require(offset<=trial.frames.size(),"frame offset beyond retained prefix");
                var page=new JsonArray();if(offset<trial.frames.size())page.add(trial.frames.get(offset));
                row.addProperty("offset",offset);row.addProperty("next",offset+page.size());row.addProperty("total",trial.frames.size());row.add("records",page);
            }
            require(row.toString().getBytes(StandardCharsets.UTF_8).length<524288,"probe response capacity");
        }catch(IOException|RuntimeException invalid){
            row=new JsonObject();row.addProperty("schema",SCHEMA);row.addProperty("operation",operation);
            row.addProperty("status","REFUSED");row.addProperty("reason",invalid.toString());
        }
        String response="CFO "+row;
        source.sendSuccess(()->Component.literal(response),false);
        return row.get("status").getAsString().equals("OK")?1:0;
    }
    private JsonObject envelope(String operation){
        JsonObject row=new JsonObject();row.addProperty("schema",SCHEMA);row.addProperty("status","OK");
        row.addProperty("operation",operation);row.addProperty("slot",slot);row.addProperty("context",context);
        row.addProperty("world",world.toString());row.addProperty("pid",ProcessHandle.current().pid());
        row.addProperty("tick",level.getGameTime());row.addProperty("state",state);row.addProperty("eventState",eventState);
        row.addProperty("reason",reason);row.addProperty("recordCount",frames.size());row.addProperty("startTick",startTick);
        row.addProperty("bindGameTick",bindGameTick);row.addProperty("bindActorTick",bindActorTick);return row;
    }
    private JsonObject snapshot(int offset){
        var gson=VillageEconomyRuntime.GSON;var row=envelope("snapshot");
        row.addProperty("dimension","minecraft:overworld");row.addProperty("enabled",data.enabled);
        row.addProperty("draining",data.draining);row.addProperty("villageFailure",data.failure);
        row.addProperty("session",data.session.toString());row.addProperty("foodTarget",data.foodTarget);
        row.add("districts",gson.toJsonTree(data.districts));row.add("leases",gson.toJsonTree(data.leases));row.add("totals",gson.toJsonTree(data.totals));
        var actors=new JsonArray();
        for(UUID id:data.citizens){
            var actor=new JsonObject();actor.addProperty("uuid",id.toString());
            if(level.getEntity(id)instanceof Villager v){
                var m=VillageEconomyRuntime.memory(v);actor.addProperty("alive",v.isAlive());actor.addProperty("x",v.getX());actor.addProperty("y",v.getY());actor.addProperty("z",v.getZ());
                actor.addProperty("actorTick",v.tickCount);actor.addProperty("active",m.getBoolean("active"));actor.addProperty("phase",m.getString("phase"));actor.addProperty("kind",m.getString("kind"));
                if(m.hasUUID("optionId"))actor.addProperty("job",m.getUUID("optionId").toString());
                if(m.hasUUID("session"))actor.addProperty("session",m.getUUID("session").toString());
                actor.addProperty("memory",m.toString());actor.add("cargo",gson.toJsonTree(VillageInventory.cargoContents(m)));
                actor.add("book",gson.toJsonTree(data.books.getOrDefault(id,Map.of())));
                actor.add("outcomes",gson.toJsonTree(data.policies.get(id).snapshot()));
            }else actor.addProperty("alive",false);
            actors.add(actor);
        }
        row.add("actors",actors);
        var positions=new TreeSet<BlockPos>((a,b)->{int c=Integer.compare(a.getX(),b.getX());if(c==0)c=Integer.compare(a.getY(),b.getY());return c==0?Integer.compare(a.getZ(),b.getZ()):c;});
        for(var cell:guard())positions.add(new BlockPos(cell.x(),cell.y(),cell.z()));
        for(var d:data.districts){for(long p:d.observed())positions.add(BlockPos.of(p));for(long p:d.crops())positions.add(BlockPos.of(p).below());}
        var nodes=new JsonArray();
        for(BlockPos p:positions){
            var n=new JsonObject();n.addProperty("x",p.getX());n.addProperty("y",p.getY());n.addProperty("z",p.getZ());
            var chunk=level.getChunkSource().getChunkNow(p.getX()>>4,p.getZ()>>4);n.addProperty("loaded",chunk!=null);
            if(chunk==null){n.add("block",JsonNull.INSTANCE);n.add("age",JsonNull.INSTANCE);n.add("items",JsonNull.INSTANCE);}
            else{
                var s=chunk.getBlockState(p);n.addProperty("block",BuiltInRegistries.BLOCK.getKey(s.getBlock()).toString());
                n.add("age",s.hasProperty(CropBlock.AGE)?gson.toJsonTree(s.getValue(CropBlock.AGE)):JsonNull.INSTANCE);
                n.add("moisture",s.hasProperty(FarmBlock.MOISTURE)?gson.toJsonTree(s.getValue(FarmBlock.MOISTURE)):JsonNull.INSTANCE);
                var be=chunk.getBlockEntities().get(p);
                n.add("items",be instanceof net.minecraft.world.Container c?gson.toJsonTree(VillageInventory.contents(c)):JsonNull.INSTANCE);
            }nodes.add(n);
        }
        row.add("nodes",nodes);
        var entities=new JsonArray();for(var e:level.getEntities((Entity)null,GUARD_BOX,e->true)){
            var x=new JsonObject();x.addProperty("uuid",e.getUUID().toString());x.addProperty("type",BuiltInRegistries.ENTITY_TYPE.getKey(e.getType()).toString());
            x.addProperty("x",e.getX());x.addProperty("y",e.getY());x.addProperty("z",e.getZ());
            if(e instanceof ItemEntity item)x.addProperty("item",item.getItem().toString());entities.add(x);
        }row.add("guardEntities",entities);
        require(offset>=0&&offset<=data.records.size()&&data.records.size()<4096,"worker record bound/gap");
        row.addProperty("recordOffset",offset);row.addProperty("recordTotal",data.records.size());row.add("records",gson.toJsonTree(data.records.subList(offset,data.records.size())));
        JsonObject b;
        if(bridge==null){b=new JsonObject();b.addProperty("fenced",true);b.addProperty("reason",reason);}
        else{b=bridge.snapshotJson();for(String name:List.of("village","records","actors"))b.remove(name);}
        row.add("bridge",b);
        JsonObject schedule=new JsonObject();
        if(scheduler!=null){schedule.addProperty("world",scheduler.worldId());schedule.addProperty("run",scheduler.runId());schedule.addProperty("digest",scheduler.schedule().digest());schedule.add("pending",gson.toJsonTree(scheduler.pending()));schedule.add("receipts",gson.toJsonTree(scheduler.receipts()));}
        row.add("scheduler",schedule);row.add("eventWrites",gson.toJsonTree(writes));
        row.addProperty("callbackFired",callbackFired);row.addProperty("retryChecked",retryChecked);row.addProperty("challengesChecked",challengesChecked);
        row.addProperty("endReleaseChecked",endReleaseChecked);
        return row;
    }
    private void record(String phase){
        require(frames.size()<MAX_FRAMES,"native frame capacity");
        var frame=new JsonObject();frame.addProperty("sequence",frames.size());frame.addProperty("phase",phase);
        frame.add("snapshot",snapshot(recordCursor));frames.add(frame);recordCursor=data.records.size();
    }
    private void preflight(){
        require(level.getServer().isSameThread(),"event thread");
        for(var c:guard()){
            var p=new BlockPos(c.x(),c.y(),c.z());
            require(level.isInWorldBounds(p)&&level.getWorldBorder().isWithinBounds(p)
                &&level.getChunkSource().getChunkNow(p.getX()>>4,p.getZ()>>4)!=null,"unloaded/outside guard");
        }
        for(BlockPos p:CROPS){
            var chunk=level.getChunkSource().getChunkNow(p.getX()>>4,p.getZ()>>4);
            var crop=chunk.getBlockState(p);var soil=chunk.getBlockState(p.below());
            require(crop.is(Blocks.WHEAT)&&crop.getValue(CropBlock.AGE)==7&&soil.is(Blocks.FARMLAND)
                &&soil.getValue(FarmBlock.MOISTURE)==7&&!CropPreflight.hasBlockEntity(chunk,p)
                &&!CropPreflight.hasBlockEntity(chunk,p.below()),"candidate/source drift");
        }
    }
    private void start(){
        require(!attempted&&level.getGameTime()==startTick,"one on-time attempt required");attempted=true;
        try{
            record("START_BEFORE");
            if(mode==CropOwnership.Mode.NO_EVENT){preflight();eventState="NO_EVENT";record("NO_EVENT");return;}
            require(scheduler.poll(startTick)!=null,"missing scheduled START");
            // Shared custody is checked before physical admission: incumbent workers are never displaced.
            var grant=bridge.eventAcquire(scheduler,mode);
            if(grant.isEmpty()){eventState="REFUSED";record("EVENT_REFUSED");return;}
            eventToken=grant.get();
            crashBoundary(level,"event-prepared",eventToken);
            preflight();
            if(!level.getEntities((Entity)null,GUARD_BOX,e->true).isEmpty()){
                bridge.quarantine(eventToken,"OCCUPIED_GUARD");eventState="REFUSED";reason="OCCUPIED_GUARD";record("OCCUPIED_GUARD");return;
            }
            bridge.eventActivate(eventToken);crashBoundary(level,"event-activated",eventToken);
            bridge.eventBegin(eventToken);eventState="EXECUTING";record("EVENT_ACQUIRED");
            if(slot.equals("ow-n06-event-first")||slot.equals("ow-n16-foreign-release")){
                eventState="HELD";
                if(slot.equals("ow-n16-foreign-release")){
                    challenges();String proof=bridge.capture("EVENT_FAILED_NO_EFFECT",eventToken);
                    scheduler.acknowledge(scheduler.pending().transition().transitionId(),EventScheduler.Outcome.FAILED,proof,null);
                    bridge.quarantine(eventToken,"DECLARED_END_RELEASE_CHALLENGE");eventState="QUARANTINED";
                }
                record("EVENT_HELD");return;
            }
            int cut=slot.equals("ow-n11-cut-0")?0:slot.equals("ow-n12-cut-1")?1:slot.equals("ow-n12-cut-3")?3:-1;
            List<BlockPos> selected=slot.equals("ow-n12-cut-3")?CROPS:CROPS.subList(0,2);
            if(mode==CropOwnership.Mode.TREATMENT)for(BlockPos p:selected){
                if(writes.size()==cut){bridge.quarantine(eventToken,"DECLARED_PARTIAL_EFFECT");eventState="QUARANTINED";record("PARTIAL_EFFECT");return;}
                bridge.beforeEventWrite(eventToken,Set.of(CropOwnershipBridge.cell(p),CropOwnershipBridge.cell(p.below())));
                writeAdmission(p);
                boolean changed=level.setBlock(p,Blocks.AIR.defaultBlockState(),Block.UPDATE_ALL|Block.UPDATE_SUPPRESS_DROPS);
                writes.add(p.getX()+","+p.getY()+","+p.getZ()+"="+changed);require(changed,"native crop write refused");
                record("EVENT_WRITE");
            }
            require(level.getEntitiesOfClass(ItemEntity.class,GUARD_BOX).isEmpty(),"unexpected dropped items");
            for(BlockPos p:CROPS)require(level.getBlockState(p).is(mode==CropOwnership.Mode.TREATMENT&&selected.contains(p)?Blocks.AIR:Blocks.WHEAT),"independent after crop state");
            String proof=bridge.capture("EVENT_EFFECT_AFTER",eventToken);
            scheduler.acknowledge(scheduler.pending().transition().transitionId(),EventScheduler.Outcome.APPLIED,proof,startTick);
            bridge.eventRelease(eventToken,scheduler);eventState="RELEASED";record("EVENT_RELEASED");
        }catch(IOException|RuntimeException invalid){
            reason=invalid.toString();eventState="QUARANTINED";
            if(eventToken!=null)try{bridge.quarantine(eventToken,"EVENT_FAILURE");}catch(IOException|RuntimeException ignored){/* retain original failure */}
            record("EVENT_FAILURE");
        }
    }
    /** Evidence serialization may invoke native callbacks; physical admission must still hold afterward. */
    private void writeAdmission(BlockPos p){
        for(var c:guard()){
            var cell=new BlockPos(c.x(),c.y(),c.z());
            require(level.isInWorldBounds(cell)&&level.getWorldBorder().isWithinBounds(cell)
                &&level.getChunkSource().getChunkNow(cell.getX()>>4,cell.getZ()>>4)!=null,"guard changed before write");
        }
        require(level.getEntities((Entity)null,GUARD_BOX,e->true).isEmpty(),"guard occupied before write");
        var chunk=level.getChunkSource().getChunkNow(p.getX()>>4,p.getZ()>>4);
        var crop=chunk.getBlockState(p);var soil=chunk.getBlockState(p.below());
        require(crop.is(Blocks.WHEAT)&&crop.getValue(CropBlock.AGE)==7&&soil.is(Blocks.FARMLAND)
            &&soil.getValue(FarmBlock.MOISTURE)==7&&!CropPreflight.hasBlockEntity(chunk,p)
            &&!CropPreflight.hasBlockEntity(chunk,p.below()),"candidate/support changed before write");
    }
    private void challenges() throws IOException {
        require(eventToken!=null&&bridge!=null,"challenge requires owned native event");
        var beforeSnapshot=bridge.snapshotJson();
        var before=beforeSnapshot.get("ownership").toString();
        var token=eventToken;
        var foreignOwner=new CropOwnership.Owner(token.owner().domain(),UUID.randomUUID(),token.owner().run(),token.owner().operation());
        var foreign=new CropOwnership.Token(token.binding(),token.epoch(),foreignOwner,token.serial(),token.resourcesDigest());
        var stale=new CropOwnership.Token(token.binding(),UUID.randomUUID(),token.owner(),token.serial(),token.resourcesDigest());
        for(var candidate:List.of(foreign,stale)){
            boolean refused=false;try{bridge.eventRelease(candidate,scheduler);}catch(IOException|RuntimeException denied){refused=true;}
            require(refused,"foreign/stale owner accepted");
            require(before.equals(bridge.snapshotJson().get("ownership").toString()),"challenge changed incumbent");
            require(beforeSnapshot.get("failure").equals(bridge.snapshotJson().get("failure")),"challenge fenced incumbent");
        }
        boolean denied=false;try{bridge.eventRelease(token,scheduler);}catch(IOException|RuntimeException expected){denied=true;}
        require(denied&&before.equals(bridge.snapshotJson().get("ownership").toString()),"unsettled release changed owner");
        require(beforeSnapshot.get("failure").equals(bridge.snapshotJson().get("failure")),"unsettled release fenced incumbent");
        challengesChecked=true;record("FOREIGN_STALE_RELEASE_REFUSED");
    }
    private void endReleaseChallenge() throws IOException {
        require(scheduler.receipts().size()==2&&scheduler.receipts().get(0).outcome()==EventScheduler.Outcome.FAILED
            &&scheduler.receipts().get(1).outcome()==EventScheduler.Outcome.APPLIED,"genuine END receipt required");
        var before=bridge.snapshotJson();boolean denied=false;
        try{bridge.eventRelease(eventToken,scheduler);}catch(IOException|RuntimeException expected){denied=true;}
        var after=bridge.snapshotJson();
        require(denied&&before.get("ownership").equals(after.get("ownership"))&&before.get("failure").equals(after.get("failure")),"END-only release changed incumbent");
        endReleaseChecked=true;record("END_ONLY_RELEASE_REFUSED");
    }
    public static boolean workerTickAllowed(ServerLevel level,Villager actor){
        var t=trial;if(t==null||t.level!=level||!actor.getUUID().equals(t.actorId))return true;
        return t.state.equals("BOUND")||t.state.equals("RUNNING");
    }
    public static boolean allowWorkerMutation(ServerLevel level,Villager actor,String stage){
        var t=trial;if(t==null||t.level!=level||!actor.getUUID().equals(t.actorId))return true;
        if(!workerTickAllowed(level,actor))return false;
        if((t.slot.equals("ow-n04-worker-before-pickup")||t.slot.equals("ow-n08-guard-alias"))&&stage.equals("pickup")&&!t.attempted)return false;
        if((t.slot.equals("ow-n05-worker-cargo")||t.slot.equals("ow-n07-disjoint"))&&stage.equals("crop-remove")&&!t.attempted)return false;
        if(t.slot.equals("ow-n19-refusal-retry")&&stage.equals("deliver")&&level.getGameTime()<t.startTick)return false;
        return true;
    }
    public static void afterWorkerMutation(ServerLevel level,Villager actor,String stage){
        var t=trial;if(t==null||t.level!=level||!actor.getUUID().equals(t.actorId))return;
        t.record("WORKER_"+stage.toUpperCase(java.util.Locale.ROOT));
        if(t.slot.equals("ow-n14-crash-worker-cargo")&&stage.equals("pickup"))
            try{require(level.getServer().saveEverything(true,true,true),"worker cargo checkpoint refused");crashBoundary(level,"worker-cargo",null);}
            catch(IOException invalid){throw new IllegalStateException(invalid);}
    }
    public static void crashBoundary(ServerLevel level,String boundary,CropOwnership.Token token) throws IOException {
        var t=trial;if(t==null||t.level!=level)return;
        String expected=switch(t.slot){case "ow-n13-crash-prepared"->"event-prepared";case "ow-n13-crash-activated"->"event-activated";case "ow-n14-crash-worker-cargo"->"worker-cargo";case "ow-n15-crash-release"->"release-pending";default->"";};
        if(!boundary.equals(expected))return;
        t.state="CRASH_READY";t.record("CRASH_"+boundary);
        var marker=new JsonObject();marker.addProperty("schema","ownership-native-crash-v1");marker.addProperty("slot",t.slot);
        marker.addProperty("world",t.world.toString());marker.addProperty("pid",ProcessHandle.current().pid());marker.addProperty("tick",level.getGameTime());marker.addProperty("boundary",boundary);
        Path journal=t.root().resolve("crop-ownership-v1/crop-ownership-v1.log"),checkpoint=t.root().resolve("data/hearthbound_crop_ownership_v1.dat");
        marker.addProperty("journalSha256",hash(Files.readAllBytes(journal)));marker.addProperty("checkpointSha256",hash(Files.readAllBytes(checkpoint)));
        marker.add("snapshot",t.snapshot(0));marker.add("records",VillageEconomyRuntime.GSON.toJsonTree(t.frames));
        Path file=t.root().getParent().resolve("ownership-crash.json");
        Path pending=t.root().getParent().resolve("ownership-crash.pending");
        require(!Files.exists(file,LinkOption.NOFOLLOW_LINKS),"previous crash marker exists");
        byte[] bytes=(marker+"\n").getBytes(StandardCharsets.UTF_8);
        try(var channel=FileChannel.open(pending,StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS)){var b=ByteBuffer.wrap(bytes);while(b.hasRemaining())channel.write(b);channel.force(true);}
        Files.move(pending,file,StandardCopyOption.ATOMIC_MOVE);
        try(var dir=FileChannel.open(file.getParent(),StandardOpenOption.READ)){dir.force(true);}
        try{Thread.sleep(35_000);}catch(InterruptedException interrupted){Thread.currentThread().interrupt();throw new IOException("crash hold interrupted",interrupted);}
        throw new IOException("declared crash boundary was not killed");
    }
    @SubscribeEvent public static void neighbor(BlockEvent.NeighborNotifyEvent event){
        var t=trial;if(t==null||!t.slot.equals("ow-n17-reentrant")||t.callbackFired||event.getLevel()!=t.level
            ||!event.getPos().equals(CROPS.get(0))||!event.getState().isAir())return;
        t.callbackFired=true;
        try{t.bridge.quarantine(t.eventToken,"NATIVE_REENTRANT_OWNERSHIP_DRIFT");}
        catch(IOException invalid){throw new IllegalStateException(invalid);}
    }
    @SubscribeEvent(priority=EventPriority.HIGHEST) public static void before(LivingEvent.LivingTickEvent event){
        var t=trial;if(t==null||!(event.getEntity()instanceof Villager v)||v.level()!=t.level||!v.getUUID().equals(t.actorId)
            ||!t.state.equals("RUNNING")||v.tickCount%20!=0)return;
        t.openedFrame=true;t.openedTick=t.level.getGameTime();t.record("LIVING_BEFORE");
        if(t.slot.equals("ow-n19-refusal-retry")&&t.level.getGameTime()==t.startTick)t.start();
    }
    @SubscribeEvent(priority=EventPriority.LOWEST) public static void after(LivingEvent.LivingTickEvent event){
        var t=trial;if(t==null||!(event.getEntity()instanceof Villager v)||v.level()!=t.level||!v.getUUID().equals(t.actorId)
            ||!t.openedFrame)return;
        require(t.openedTick==t.level.getGameTime(),"native worker frame timing changed");t.openedFrame=false;t.record("LIVING_AFTER");
        if(t.slot.equals("ow-n19-refusal-retry")&&t.level.getGameTime()==t.startTick){
            try{
                require(t.eventState.equals("REFUSED"),"first event was not refused");
                boolean released=t.bridge.snapshotJson().getAsJsonObject("ownership").getAsJsonArray("claims").asList().stream()
                    .anyMatch(c->c.getAsJsonObject().get("state").getAsString().equals("RELEASED"));
                require(released,"ordinary worker did not release at same tick");
                var before=t.bridge.snapshotJson().get("ownership").toString();
                boolean denied=false;try{t.bridge.eventAcquire(t.scheduler,t.mode);}catch(IOException|RuntimeException expected){denied=true;}
                require(denied&&before.equals(t.bridge.snapshotJson().get("ownership").toString()),"same-tick refused event was retried");
                t.retryChecked=true;t.record("SAME_TICK_RETRY_REFUSED");
            }catch(RuntimeException invalid){t.reason=invalid.toString();t.state="FAILED";t.record("RETRY_CHECK_FAILED");}
        }
    }
    @SubscribeEvent(priority=EventPriority.HIGHEST) public static void tick(TickEvent.LevelTickEvent event){
        var t=trial;if(t==null||event.level!=t.level||event.phase!=TickEvent.Phase.END||!t.state.equals("RUNNING"))return;
        long now=t.level.getGameTime();
        if(now==t.startTick&&!t.slot.equals("ow-n19-refusal-retry"))t.start();
        if(now>t.startTick&&!t.attempted&&!t.slot.equals("ow-n14-crash-worker-cargo")){t.reason="MISSED_START";t.state="FAILED";t.record("MISSED_START");return;}
        if(now==t.startTick+40&&!t.ended){
            t.ended=true;
            if(t.eventState.equals("RELEASED")||t.slot.equals("ow-n16-foreign-release"))try{
                var end=t.scheduler.poll(now);require(end!=null&&end.transition().phase().equals("end"),"missing END");
                String proof=t.bridge.capture("END_OBSERVED",null);
                t.scheduler.acknowledge(end.transition().transitionId(),EventScheduler.Outcome.APPLIED,proof,now);
                if(t.slot.equals("ow-n16-foreign-release"))t.endReleaseChallenge();
            }catch(IOException|RuntimeException invalid){t.reason=invalid.toString();t.state="FAILED";}
            t.record("END_BOUNDARY");
        }
        if(now==t.startTick+400){t.state=t.state.equals("RUNNING")?"COMPLETE":t.state;t.record("HORIZON");}
    }
    private static String hash(byte[] bytes){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));}catch(java.security.NoSuchAlgorithmException impossible){throw new AssertionError(impossible);}}
    @SubscribeEvent public static void stopped(ServerStoppedEvent event){
        if(trial!=null&&trial.scheduler!=null)try{trial.scheduler.close();}catch(IOException ignored){/* no release inferred */}
        trial=null;
    }
}

