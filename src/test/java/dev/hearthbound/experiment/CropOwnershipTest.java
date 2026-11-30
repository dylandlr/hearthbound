package dev.hearthbound.experiment;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;

import dev.hearthbound.experiment.CropOwnership.Binding;
import dev.hearthbound.experiment.CropOwnership.Cell;
import dev.hearthbound.experiment.CropOwnership.ClaimSnapshot;
import dev.hearthbound.experiment.CropOwnership.Domain;
import dev.hearthbound.experiment.CropOwnership.EventRefusal;
import dev.hearthbound.experiment.CropOwnership.Mode;
import dev.hearthbound.experiment.CropOwnership.Owner;
import dev.hearthbound.experiment.CropOwnership.Settlement;
import dev.hearthbound.experiment.CropOwnership.SettlementKind;
import dev.hearthbound.experiment.CropOwnership.Snapshot;
import dev.hearthbound.experiment.CropOwnership.State;
import dev.hearthbound.experiment.CropOwnership.Token;

/** Independent contract tests. Attestations below are fixtures, never physical or durable IO proof. */
public final class CropOwnershipTest {
    @FunctionalInterface interface Checked { void run() throws Exception; }
    private static int passed;
    private static final UUID WORLD = id(1), EPOCH = id(2), RUN = id(3);
    private static final String CONTEXT = "a".repeat(64), PROOF = "b".repeat(64), RELEASE = "c".repeat(64);
    private static final Cell A = new Cell(0,64,0), B = new Cell(1,64,0), C = new Cell(2,64,0);
    private static final Set<Cell> GUARD = Set.of(A,B,C,new Cell(0,63,0));

    private static UUID id(long n) { return new UUID(0,n); }
    private static Binding binding() { return new Binding(WORLD,"minecraft:overworld",CONTEXT,GUARD); }
    private static CropOwnership ledger() { return new CropOwnership(binding(),EPOCH); }
    private static Owner worker(long n) { return new Owner(Domain.WORKER,id(100+n),RUN,id(200+n)); }
    private static Owner event(long n) { return new Owner(Domain.EVENT,id(300+n),RUN,id(400+n)); }
    private static void check(boolean value,String message) { if(!value) throw new AssertionError(message); }
    private static void reject(Checked code) throws Exception {
        try { code.run(); } catch(IllegalArgumentException | IllegalStateException expected) { return; }
        throw new AssertionError("invalid operation accepted");
    }
    private static void immutable(Checked code) throws Exception {
        try { code.run(); } catch(UnsupportedOperationException expected) { return; }
        throw new AssertionError("mutable contract value");
    }
    private static void test(String name,Checked code) throws Exception { code.run(); passed++; System.out.println("PASS "+name); }
    private static Token take(Optional<Token> token) { return token.orElseThrow(()->new AssertionError("valid acquisition refused")); }
    private static ClaimSnapshot claim(CropOwnership ledger,Token token) {
        return ledger.snapshot().claims().stream().filter(c->c.token().equals(token)).findFirst().orElseThrow();
    }
    private static Settlement proof(Token token,SettlementKind kind,boolean clear) {
        return new Settlement(token,kind,PROOF,PROOF,PROOF,clear);
    }
    private static Token runningWorker(CropOwnership ledger,Owner owner,Set<Cell> cells) {
        Token token=take(ledger.acquireWorker(owner,cells)); ledger.activate(token,PROOF); ledger.beginExecution(token); return token;
    }
    private static void finishWorker(CropOwnership ledger,Token token) {
        ledger.prepareRelease(token,proof(token,SettlementKind.WORK_SETTLED,true)); ledger.acknowledgeRelease(token,RELEASE);
    }
    private static Snapshot snapshotWith(Snapshot old,List<ClaimSnapshot> claims) {
        return new Snapshot(old.schema(),old.binding(),old.epoch(),old.nextSerial(),claims,old.refusals());
    }
    private static ClaimSnapshot altered(ClaimSnapshot c,Token token,Set<Cell> cells,State state,String acquisition,
            Settlement settlement,String release) {
        return new ClaimSnapshot(token,cells,state,acquisition,settlement,release);
    }
    private static void rejectsRestore(Snapshot bad) throws Exception { reject(()->CropOwnership.restore(binding(),id(900),bad)); }

    public static void main(String[] args) throws Exception {
        test("canonical farm footprint includes crop support and depot",()->{
            Cell crop=new Cell(2,64,4),depot=new Cell(8,64,2);
            check(CropOwnership.farmResources(crop,depot).equals(Set.of(crop,new Cell(2,63,4),depot)),"farm footprint oracle");
            reject(()->CropOwnership.farmResources(new Cell(2,-2048,4),depot));
            var forward=new LinkedHashSet<>(List.of(A,B,C));var reverse=new LinkedHashSet<>(List.of(C,B,A));
            check(CropOwnership.resourceDigest(forward).equals(CropOwnership.resourceDigest(reverse)),"ordering changed digest");
            check(CropOwnership.resourceDigest(forward).equals("012c93792fac8401b113daaa9f0d2ea831800df450c81bf00af514473eafad81"),"fixed canonical digest oracle");
            check(!CropOwnership.resourceDigest(Set.of(A,B)).equals(CropOwnership.resourceDigest(Set.of(A,C))),"different footprints aliased");
        });
        test("binding and footprint reject invalid shapes and oversized guards",()->{
            reject(()->new Binding(null,"minecraft:overworld",CONTEXT,GUARD));
            reject(()->new Binding(WORLD,"",CONTEXT,GUARD));
            reject(()->new Binding(WORLD,"minecraft:overworld","a",GUARD));
            reject(()->new Binding(WORLD,"minecraft:overworld",CONTEXT,Set.of()));
            var tooMany=new HashSet<Cell>();for(int i=0;i<4097;i++)tooMany.add(new Cell(i,64,0));
            reject(()->new Binding(WORLD,"minecraft:overworld",CONTEXT,tooMany));
            var d=ledger();Snapshot before=d.snapshot();
            reject(()->d.acquireWorker(worker(1),Set.of()));
            reject(()->d.acquireWorker(worker(1),tooMany));
            check(before.equals(d.snapshot()),"invalid acquisition mutated ledger");
        });
        test("domain separation rejects worker event substitutions",()->{
            var d=ledger();Snapshot before=d.snapshot();
            reject(()->d.acquireWorker(event(1),Set.of(A)));
            reject(()->d.acquireEvent(worker(1),Mode.TREATMENT,10,10));
            check(before.equals(d.snapshot()),"domain rejection changed state");
        });
        test("native coordinate representability and exact resource bound",()->{
            new Cell(-33554432,-2048,-33554432);new Cell(33554431,2047,33554431);
            reject(()->new Cell(-33554433,0,0));reject(()->new Cell(33554432,0,0));
            reject(()->new Cell(0,-2049,0));reject(()->new Cell(0,2048,0));
            reject(()->new Cell(0,0,-33554433));reject(()->new Cell(0,0,33554432));
            var exact=new HashSet<Cell>();for(int i=0;i<4096;i++)exact.add(new Cell(i,64,0));
            var d=ledger();Token t=runningWorker(d,worker(1),exact);
            check(claim(d,t).resources().size()==4096&&d.authorizes(t,exact),"exact resource bound refused");
        });
        test("prospective claim blocks immediately but grants no PREPARED mutation",()->{
            var d=ledger();Token t=take(d.acquireWorker(worker(1),Set.of(A,B)));
            check(claim(d,t).state()==State.PREPARED,"missing PREPARED");
            check(!d.authorizes(t,Set.of(A)),"PREPARED can write");
            check(d.acquireWorker(worker(2),Set.of(B,C)).isEmpty(),"PREPARED failed to reserve");
            reject(()->d.beginExecution(t));
            check(claim(d,t).state()!=State.RELEASED,"invalid transition released claim");
        });
        test("verified activation and execution gate every write footprint",()->{
            var d=ledger();Token t=take(d.acquireWorker(worker(1),Set.of(A,B)));
            d.activate(t,PROOF);check(claim(d,t).state()==State.OWNED,"missing OWNED");
            check(!d.authorizes(t,Set.of(A)),"OWNED permits write before execution");
            d.beginExecution(t);check(claim(d,t).state()==State.EXECUTING,"missing EXECUTING");
            check(d.authorizes(t,Set.of(A))&&d.authorizes(t,Set.of(A,B)),"owned writes denied");
            check(!d.authorizes(t,Set.of(C))&&!d.authorizes(t,Set.of(A,C)),"outside or mixed write authorized");
        });
        test("overlap acquisition is all or none in both ownership orders",()->{
            for(boolean workerFirst:new boolean[]{true,false}) {
                var d=ledger();Token incumbent=workerFirst?take(d.acquireWorker(worker(1),Set.of(A))):take(d.acquireEvent(event(1),Mode.TREATMENT,10,10));
                Snapshot before=d.snapshot();Optional<Token> loser=workerFirst?d.acquireEvent(event(1),Mode.TREATMENT,10,10):d.acquireWorker(worker(1),Set.of(A,new Cell(20,64,0)));
                check(loser.isEmpty(),"overlap was acquired");
                if(workerFirst){
                    check(before.claims().equals(d.snapshot().claims()),"event refusal changed incumbent claims");
                    check(d.snapshot().refusals().size()==1&&d.snapshot().nextSerial()==before.nextSerial()+1,"event conflict refusal missing");
                }else check(before.equals(d.snapshot()),"worker conflict mutated ledger");
                check(claim(d,incumbent).state()==State.PREPARED,"incumbent stolen");
                take(d.acquireWorker(worker(2),Set.of(new Cell(20,64,0))));
            }
        });
        test("disjoint active work survives event and worker release",()->{
            var d=ledger();Token worker=runningWorker(d,worker(1),Set.of(new Cell(20,64,0)));
            Token ev=take(d.acquireEvent(event(1),Mode.TREATMENT,10,10));d.activate(ev,PROOF);d.beginExecution(ev);
            finishWorker(d,worker);check(d.authorizes(ev,GUARD),"worker release removed event ownership");
            check(claim(d,ev).state()==State.EXECUTING,"event was altered");
        });
        test("full public guard is identical in treatment and sham",()->{
            var treatment=ledger();var sham=ledger();Owner owner=event(1);
            Token a=take(treatment.acquireEvent(owner,Mode.TREATMENT,10,10));Token b=take(sham.acquireEvent(owner,Mode.SHAM,10,10));
            check(a.equals(b)&&treatment.snapshot().equals(sham.snapshot()),"arm affected ownership record");
            check(claim(treatment,a).resources().equals(GUARD),"event took less than full guard");
        });
        test("no event early and missed onsets have no reservation side effects",()->{
            var d=ledger();Snapshot before=d.snapshot();
            check(d.acquireEvent(event(1),Mode.NO_EVENT,10,10).isEmpty(),"no-event claimed");
            check(d.acquireEvent(event(1),Mode.TREATMENT,10,9).isEmpty(),"early event claimed");
            check(d.acquireEvent(event(1),Mode.SHAM,10,11).isEmpty(),"late event claimed");
            check(before.equals(d.snapshot()),"non-onset mutated state");
            take(d.acquireEvent(event(1),Mode.SHAM,10,10));
        });
        test("event conflict is terminal even if worker releases during the same tick",()->{
            for(Mode mode:List.of(Mode.TREATMENT,Mode.SHAM)){
                var d=ledger();Token w=runningWorker(d,worker(1),Set.of(A));Owner ev=event(1);
                check(d.acquireEvent(ev,mode,10,10).isEmpty(),"conflicting event acquired");
                check(d.snapshot().refusals().size()==1,"missing refusal history");
                EventRefusal refused=d.snapshot().refusals().get(0);
                check(refused.binding().equals(binding())&&refused.owner().equals(ev)&&refused.epoch().equals(EPOCH)&&refused.dueTick()==10&&refused.serial()==2,"refusal binding mismatch");
                finishWorker(d,w);Snapshot before=d.snapshot();
                reject(()->d.acquireEvent(ev,mode,10,10));
                reject(()->d.acquireEvent(ev,mode==Mode.SHAM?Mode.TREATMENT:Mode.SHAM,10,10));
                reject(()->d.acquireWorker(new Owner(Domain.WORKER,id(888),id(889),ev.operation()),Set.of(A)));
                check(before.equals(d.snapshot()),"refused operation was replayed or mutated history");
                take(d.acquireWorker(worker(2),Set.of(A)));
            }
        });
        test("event refusals survive multiple new epochs without recreating a claim",()->{
            var d=ledger();Token w=runningWorker(d,worker(1),Set.of(A));Owner ev=event(1);
            check(d.acquireEvent(ev,Mode.TREATMENT,10,10).isEmpty(),"expected refusal");finishWorker(d,w);
            List<EventRefusal> history=d.snapshot().refusals();
            var restored=CropOwnership.restore(binding(),id(906),d.snapshot());
            check(restored.snapshot().refusals().equals(history)&&restored.snapshot().claims().size()==1,"restore lost or promoted refusal");
            reject(()->restored.acquireEvent(ev,Mode.SHAM,10,10));
            var twice=CropOwnership.restore(binding(),id(907),restored.snapshot());
            check(twice.snapshot().refusals().equals(history),"second restore lost refusal");
            reject(()->twice.acquireEvent(ev,Mode.TREATMENT,10,10));take(twice.acquireWorker(worker(2),Set.of(A)));
        });
        test("refusal and claim histories share a bounded serial budget",()->{
            var d=ledger();Token w=runningWorker(d,worker(1),Set.of(A));
            for(int i=0;i<127;i++)check(d.acquireEvent(event(i),Mode.SHAM,10,10).isEmpty(),"conflict unexpectedly succeeded");
            Snapshot before=d.snapshot();check(before.claims().size()==1&&before.refusals().size()==127&&before.nextSerial()==129,"mixed history bound");
            reject(()->d.acquireEvent(event(128),Mode.TREATMENT,10,10));
            check(before.equals(d.snapshot()),"capacity overflow appended refusal");finishWorker(d,w);
            reject(()->d.acquireWorker(worker(2),Set.of(B)));
            var restored=CropOwnership.restore(binding(),id(908),d.snapshot());
            reject(()->restored.acquireWorker(worker(2),Set.of(B)));
        });
        test("restore rejects malformed and duplicated refusal history",()->{
            var d=ledger();take(d.acquireWorker(worker(1),Set.of(A)));check(d.acquireEvent(event(1),Mode.TREATMENT,10,10).isEmpty(),"expected refusal");
            Snapshot s=d.snapshot();EventRefusal r=s.refusals().get(0);
            reject(()->new EventRefusal(binding(),worker(1),EPOCH,10,2));reject(()->new EventRefusal(binding(),event(1),EPOCH,-1,2));
            reject(()->new EventRefusal(binding(),event(1),EPOCH,10,0));reject(()->new EventRefusal(binding(),event(1),EPOCH,10,129));
            rejectsRestore(new Snapshot(s.schema(),s.binding(),s.epoch(),4,s.claims(),List.of(r,r)));
            rejectsRestore(new Snapshot(s.schema(),s.binding(),s.epoch(),s.nextSerial(),s.claims(),List.of(new EventRefusal(binding(),r.owner(),r.epoch(),r.dueTick(),1))));
            Owner duplicate=new Owner(Domain.EVENT,id(555),RUN,s.claims().get(0).token().owner().operation());
            rejectsRestore(new Snapshot(s.schema(),s.binding(),s.epoch(),s.nextSerial(),s.claims(),List.of(new EventRefusal(binding(),duplicate,EPOCH,10,2))));
            reject(()->CropOwnership.restore(binding(),EPOCH,s));
            reject(()->CropOwnership.restore(binding(),id(999),new Snapshot(s.schema(),s.binding(),s.epoch(),s.nextSerial(),s.claims(),List.of(new EventRefusal(binding(),r.owner(),id(999),10,2)))));
        });
        test("restore binds refusal history independently to world dimension context and guard",()->{
            var d=ledger();take(d.acquireWorker(worker(1),Set.of(A)));check(d.acquireEvent(event(1),Mode.TREATMENT,10,10).isEmpty(),"expected refusal");
            Snapshot s=d.snapshot();EventRefusal r=s.refusals().get(0);
            reject(()->new EventRefusal(null,r.owner(),r.epoch(),r.dueTick(),r.serial()));
            List<Binding> foreign=List.of(new Binding(id(999),"minecraft:overworld",CONTEXT,GUARD),
                new Binding(WORLD,"minecraft:the_nether",CONTEXT,GUARD),
                new Binding(WORLD,"minecraft:overworld","d".repeat(64),GUARD),
                new Binding(WORLD,"minecraft:overworld",CONTEXT,Set.of(A,B)));
            for(Binding changed:foreign){
                EventRefusal transplanted=new EventRefusal(changed,r.owner(),r.epoch(),r.dueTick(),r.serial());
                rejectsRestore(new Snapshot(s.schema(),s.binding(),s.epoch(),s.nextSerial(),s.claims(),List.of(transplanted)));
            }
            check(d.snapshot().equals(s),"rejected foreign reconstruction mutated source");
        });
        test("interleaved claim refusal history restores without serial reuse or aliasing",()->{
            var d=ledger();Token first=runningWorker(d,worker(1),Set.of(A));
            check(d.acquireEvent(event(1),Mode.TREATMENT,10,10).isEmpty(),"first refusal");
            Token second=runningWorker(d,worker(2),Set.of(new Cell(30,64,0)));
            check(d.acquireEvent(event(2),Mode.SHAM,10,10).isEmpty(),"second refusal");
            Snapshot s=d.snapshot();check(first.serial()==1&&second.serial()==3&&s.refusals().get(0).serial()==2&&s.refusals().get(1).serial()==4&&s.nextSerial()==5,"interleaved serial oracle");
            var restored=CropOwnership.restore(binding(),id(909),s);
            check(restored.snapshot().nextSerial()==5&&restored.snapshot().refusals().equals(s.refusals()),"interleaved restore lost history");
            Token next=take(restored.acquireWorker(worker(3),Set.of(new Cell(40,64,0))));check(next.serial()==5,"restored serial reused");
            rejectsRestore(new Snapshot(s.schema(),s.binding(),s.epoch(),s.nextSerial(),List.of(s.claims().get(1),s.claims().get(0)),s.refusals()));
            rejectsRestore(new Snapshot(s.schema(),s.binding(),s.epoch(),s.nextSerial(),s.claims(),List.of(s.refusals().get(1),s.refusals().get(0))));
            immutable(()->s.refusals().clear());var list=new ArrayList<>(s.refusals());Snapshot copy=new Snapshot(s.schema(),s.binding(),s.epoch(),s.nextSerial(),s.claims(),list);list.clear();
            check(copy.refusals().size()==2,"refusal snapshot aliases mutable list");
        });
        test("START proof releases mutation hold without an END event",()->{
            var d=ledger();Token t=take(d.acquireEvent(event(1),Mode.TREATMENT,10,10));d.activate(t,PROOF);d.beginExecution(t);
            d.prepareRelease(t,proof(t,SettlementKind.EVENT_START_APPLIED,true));
            check(claim(d,t).state()==State.RELEASE_PENDING&&!d.authorizes(t,Set.of(A)),"release intent still writes");
            check(d.acquireWorker(worker(1),Set.of(A)).isEmpty(),"release intent freed resource");
            d.acknowledgeRelease(t,RELEASE);check(claim(d,t).state()==State.RELEASED,"durable release missing");
            take(d.acquireWorker(worker(1),Set.of(A)));
        });
        test("missing release acknowledgement never frees resources",()->{
            var d=ledger();Token t=runningWorker(d,worker(1),Set.of(A));
            d.prepareRelease(t,proof(t,SettlementKind.WORK_SETTLED,true));
            check(d.acquireWorker(worker(2),Set.of(A)).isEmpty(),"pending release not exclusive");
            var reopened=CropOwnership.restore(binding(),id(901),d.snapshot());
            check(claim(reopened,t).state()==State.QUARANTINED,"pending release not quarantined");
            check(reopened.acquireWorker(worker(2),Set.of(A)).isEmpty(),"restart implicitly acknowledged release");
        });
        test("safe unstarted cancellation requires release acknowledgement and terminal history",()->{
            for(boolean activate:new boolean[]{false,true})for(Domain domain:Domain.values()){
                var d=ledger();Token t=domain==Domain.WORKER?take(d.acquireWorker(worker(1),Set.of(A))):take(d.acquireEvent(event(1),Mode.SHAM,10,10));
                if(activate)d.activate(t,PROOF);
                d.prepareRelease(t,proof(t,SettlementKind.CANCELLED_UNSTARTED,true));
                check(d.acquireWorker(worker(2),Set.of(A)).isEmpty(),"cancellation released before acknowledgement");
                d.acknowledgeRelease(t,RELEASE);check(claim(d,t).state()==State.RELEASED,"cancellation did not terminate");
                var restored=CropOwnership.restore(binding(),id(990),d.snapshot());
                check(claim(restored,t).state()==State.RELEASED,"cancel tombstone did not restore");
                take(restored.acquireWorker(worker(2),Set.of(A)));
            }
            var d=ledger();Token t=runningWorker(d,worker(1),Set.of(A));
            reject(()->d.prepareRelease(t,proof(t,SettlementKind.CANCELLED_UNSTARTED,true)));
            check(d.authorizes(t,Set.of(A)),"rejected cancellation changed active claim");
        });
        test("malformed attestations fail without acquiring or releasing authority",()->{
            for(String bad:new String[]{null,"","proof","A".repeat(64),"b".repeat(63),"b".repeat(65)}){
                var d=ledger();Token t=take(d.acquireWorker(worker(1),Set.of(A)));Snapshot before=d.snapshot();
                reject(()->d.activate(t,bad));check(before.equals(d.snapshot()),"invalid activation mutated state");
                reject(()->new Settlement(t,SettlementKind.WORK_SETTLED,bad,PROOF,PROOF,true));
                reject(()->new Settlement(t,SettlementKind.WORK_SETTLED,PROOF,bad,PROOF,true));
                reject(()->new Settlement(t,SettlementKind.WORK_SETTLED,PROOF,PROOF,bad,true));
                d.activate(t,PROOF);d.beginExecution(t);d.prepareRelease(t,proof(t,SettlementKind.WORK_SETTLED,true));Snapshot pending=d.snapshot();
                reject(()->d.acknowledgeRelease(t,bad));check(pending.equals(d.snapshot()),"invalid release mutated state");
            }
        });
        test("cargo and uncertain ownership cannot use a successful proof release",()->{
            for(Domain domain:Domain.values()) {
                var d=ledger();Token t=domain==Domain.WORKER?runningWorker(d,worker(1),Set.of(A)):take(d.acquireEvent(event(1),Mode.TREATMENT,10,10));
                if(domain==Domain.EVENT){d.activate(t,PROOF);d.beginExecution(t);}
                SettlementKind kind=domain==Domain.WORKER?SettlementKind.WORK_SETTLED:SettlementKind.EVENT_START_APPLIED;
                reject(()->d.prepareRelease(t,proof(t,kind,false)));
                check(claim(d,t).state()!=State.RELEASED,"owned cargo released");
                d.quarantine(t);reject(()->d.prepareRelease(t,proof(t,kind,true)));
                reject(()->d.acknowledgeRelease(t,RELEASE));
                check(d.acquireWorker(worker(2),Set.of(A)).isEmpty(),"quarantine does not fence resources");
            }
        });
        test("worker and event settlement kinds are not interchangeable",()->{
            var a=ledger();Token w=runningWorker(a,worker(1),Set.of(A));
            reject(()->a.prepareRelease(w,proof(w,SettlementKind.EVENT_START_APPLIED,true)));
            var b=ledger();Token e=take(b.acquireEvent(event(1),Mode.SHAM,10,10));b.activate(e,PROOF);b.beginExecution(e);
            reject(()->b.prepareRelease(e,proof(e,SettlementKind.WORK_SETTLED,true)));
            check(a.acquireWorker(worker(2),Set.of(A)).isEmpty()&&b.acquireWorker(worker(2),Set.of(A)).isEmpty(),"wrong settlement freed resource");
        });
        test("successful operation tombstone prevents replay and footprint substitution",()->{
            var d=ledger();Owner owner=worker(1);Token t=runningWorker(d,owner,Set.of(A));finishWorker(d,t);Snapshot before=d.snapshot();
            reject(()->d.acquireWorker(owner,Set.of(A)));reject(()->d.acquireWorker(owner,Set.of(B)));
            reject(()->d.beginExecution(t));reject(()->d.acknowledgeRelease(t,RELEASE));
            check(before.equals(d.snapshot())&&!d.authorizes(t,Set.of(A)),"terminal replay changed state");
            take(d.acquireWorker(worker(2),Set.of(A)));
        });
        test("same live operation cannot be reacquired with changed resources",()->{
            var d=ledger();Owner owner=worker(1);take(d.acquireWorker(owner,Set.of(A)));Snapshot before=d.snapshot();
            reject(()->d.acquireWorker(owner,Set.of(A)));reject(()->d.acquireWorker(owner,Set.of(A,B)));reject(()->d.acquireWorker(owner,Set.of(B)));
            check(before.equals(d.snapshot()),"same operation was reused");
        });
        test("owner identity and every token binding resist forged release",()->{
            var d=ledger();Token t=runningWorker(d,worker(1),Set.of(A));Snapshot before=d.snapshot();
            var variants=new ArrayList<Token>();
            variants.add(new Token(t.binding(),id(999),t.owner(),t.serial(),t.resourcesDigest()));
            variants.add(new Token(t.binding(),t.epoch(),worker(2),t.serial(),t.resourcesDigest()));
            variants.add(new Token(t.binding(),t.epoch(),new Owner(Domain.EVENT,t.owner().principal(),t.owner().run(),t.owner().operation()),t.serial(),t.resourcesDigest()));
            variants.add(new Token(t.binding(),t.epoch(),new Owner(Domain.WORKER,id(998),t.owner().run(),t.owner().operation()),t.serial(),t.resourcesDigest()));
            variants.add(new Token(t.binding(),t.epoch(),new Owner(Domain.WORKER,t.owner().principal(),id(998),t.owner().operation()),t.serial(),t.resourcesDigest()));
            variants.add(new Token(t.binding(),t.epoch(),new Owner(Domain.WORKER,t.owner().principal(),t.owner().run(),id(998)),t.serial(),t.resourcesDigest()));
            variants.add(new Token(t.binding(),t.epoch(),t.owner(),t.serial()+1,t.resourcesDigest()));
            variants.add(new Token(t.binding(),t.epoch(),t.owner(),t.serial(),"d".repeat(64)));
            variants.add(new Token(new Binding(id(998),"minecraft:overworld",CONTEXT,GUARD),t.epoch(),t.owner(),t.serial(),t.resourcesDigest()));
            variants.add(new Token(new Binding(WORLD,"minecraft:the_nether",CONTEXT,GUARD),t.epoch(),t.owner(),t.serial(),t.resourcesDigest()));
            variants.add(new Token(new Binding(WORLD,"minecraft:overworld","d".repeat(64),GUARD),t.epoch(),t.owner(),t.serial(),t.resourcesDigest()));
            variants.add(new Token(new Binding(WORLD,"minecraft:overworld",CONTEXT,Set.of(A,B)),t.epoch(),t.owner(),t.serial(),t.resourcesDigest()));
            for(Token foreign:variants) {
                check(!d.authorizes(foreign,Set.of(A)),"forged token authorized");
                reject(()->d.prepareRelease(foreign,proof(foreign,SettlementKind.WORK_SETTLED,true)));
                reject(()->d.quarantine(foreign));
                check(before.equals(d.snapshot()),"foreign token altered incumbent");
            }
        });
        test("a genuine proof cannot release another genuine owner",()->{
            var d=ledger();Token a=runningWorker(d,worker(1),Set.of(A)),b=runningWorker(d,worker(2),Set.of(B));
            reject(()->d.prepareRelease(a,proof(b,SettlementKind.WORK_SETTLED,true)));
            check(d.authorizes(b,Set.of(B)),"foreign proof damaged other owner");
            check(d.acquireWorker(worker(3),Set.of(A)).isEmpty(),"proof substitution released target");
        });
        test("reconstructed exact token is identity equivalent not authentication",()->{
            var d=ledger();Token t=runningWorker(d,worker(1),Set.of(A));
            Token equal=new Token(t.binding(),t.epoch(),t.owner(),t.serial(),t.resourcesDigest());
            check(t.equals(equal)&&d.authorizes(equal,Set.of(A)),"identity model was treated as an unforgeable capability");
            finishWorker(d,equal);check(claim(d,t).state()==State.RELEASED,"equivalent exact identity refused");
        });
        test("all live states restore quarantined while released history remains terminal",()->{
            for(State state:List.of(State.PREPARED,State.OWNED,State.EXECUTING,State.RELEASE_PENDING,State.QUARANTINED)) {
                var d=ledger();Token t=take(d.acquireWorker(worker(1),Set.of(A)));
                if(state!=State.PREPARED&&state!=State.QUARANTINED)d.activate(t,PROOF);
                if(state==State.EXECUTING||state==State.RELEASE_PENDING)d.beginExecution(t);
                if(state==State.RELEASE_PENDING)d.prepareRelease(t,proof(t,SettlementKind.WORK_SETTLED,true));
                if(state==State.QUARANTINED)d.quarantine(t);
                var restored=CropOwnership.restore(binding(),id(902),d.snapshot());
                check(claim(restored,t).state()==State.QUARANTINED&&!restored.authorizes(t,Set.of(A)),"restored state gained authority: "+state);
                check(restored.acquireWorker(worker(2),Set.of(A)).isEmpty(),"restored state lost exclusion: "+state);
                reject(()->restored.activate(t,PROOF));reject(()->restored.beginExecution(t));
                reject(()->restored.prepareRelease(t,proof(t,SettlementKind.WORK_SETTLED,true)));
            }
            var d=ledger();Token t=runningWorker(d,worker(1),Set.of(A));finishWorker(d,t);
            var restored=CropOwnership.restore(binding(),id(903),d.snapshot());
            check(claim(restored,t).state()==State.RELEASED,"terminal became live");
            reject(()->restored.acquireWorker(worker(1),Set.of(A)));take(restored.acquireWorker(worker(2),Set.of(A)));
        });
        test("restore rejects wrong context schema epoch and serial progression",()->{
            var d=ledger();take(d.acquireWorker(worker(1),Set.of(A)));Snapshot s=d.snapshot();
            rejectsRestore(new Snapshot(s.schema()+1,s.binding(),s.epoch(),s.nextSerial(),s.claims()));
            rejectsRestore(new Snapshot(s.schema(),new Binding(id(991),"minecraft:overworld",CONTEXT,GUARD),s.epoch(),s.nextSerial(),s.claims()));
            rejectsRestore(new Snapshot(s.schema(),s.binding(),s.epoch(),0,s.claims()));
            rejectsRestore(new Snapshot(s.schema(),s.binding(),s.epoch(),s.claims().get(0).token().serial(),s.claims()));
            reject(()->CropOwnership.restore(binding(),EPOCH,s));
        });
        test("restore rejects duplicate serials operations and live overlapping resources",()->{
            var d=ledger();Token a=runningWorker(d,worker(1),Set.of(A)),b=runningWorker(d,worker(2),Set.of(B));Snapshot s=d.snapshot();
            ClaimSnapshot ca=claim(d,a),cb=claim(d,b);
            rejectsRestore(snapshotWith(s,List.of(ca,ca)));
            Token sameSerial=new Token(b.binding(),b.epoch(),b.owner(),a.serial(),b.resourcesDigest());
            rejectsRestore(snapshotWith(s,List.of(ca,altered(cb,sameSerial,cb.resources(),cb.state(),cb.acquisitionEvidence(),cb.settlement(),cb.durableReleaseEvidence()))));
            Token sameOperation=new Token(b.binding(),b.epoch(),a.owner(),b.serial(),b.resourcesDigest());
            rejectsRestore(snapshotWith(s,List.of(ca,altered(cb,sameOperation,cb.resources(),cb.state(),cb.acquisitionEvidence(),cb.settlement(),cb.durableReleaseEvidence()))));
            Token overlap=new Token(b.binding(),b.epoch(),b.owner(),b.serial(),CropOwnership.resourceDigest(Set.of(A)));
            rejectsRestore(snapshotWith(s,List.of(ca,altered(cb,overlap,Set.of(A),cb.state(),cb.acquisitionEvidence(),cb.settlement(),cb.durableReleaseEvidence()))));
        });
        test("restore rejects resource digest tampering and incomplete event footprint",()->{
            var d=ledger();Token t=take(d.acquireEvent(event(1),Mode.TREATMENT,10,10));Snapshot s=d.snapshot();ClaimSnapshot c=claim(d,t);
            rejectsRestore(snapshotWith(s,List.of(altered(c,t,Set.of(A),c.state(),c.acquisitionEvidence(),c.settlement(),c.durableReleaseEvidence()))));
            Token narrowed=new Token(t.binding(),t.epoch(),t.owner(),t.serial(),CropOwnership.resourceDigest(Set.of(A)));
            rejectsRestore(snapshotWith(s,List.of(altered(c,narrowed,Set.of(A),c.state(),c.acquisitionEvidence(),c.settlement(),c.durableReleaseEvidence()))));
        });
        test("restore rejects fabricated release and missing acquisition or settlement",()->{
            var d=ledger();Token t=take(d.acquireWorker(worker(1),Set.of(A)));Snapshot s=d.snapshot();ClaimSnapshot c=claim(d,t);
            rejectsRestore(snapshotWith(s,List.of(altered(c,t,c.resources(),State.OWNED,c.acquisitionEvidence(),null,c.durableReleaseEvidence()))));
            rejectsRestore(snapshotWith(s,List.of(altered(c,t,c.resources(),State.RELEASED,PROOF,null,RELEASE))));
            rejectsRestore(snapshotWith(s,List.of(altered(c,t,c.resources(),State.RELEASE_PENDING,PROOF,null,c.durableReleaseEvidence()))));
            rejectsRestore(snapshotWith(s,List.of(altered(c,t,c.resources(),State.EXECUTING,PROOF,proof(t,SettlementKind.WORK_SETTLED,true),c.durableReleaseEvidence()))));
        });
        test("restore rejects foreign settlement uncleared custody and incompatible evidence",()->{
            var d=ledger();Token a=runningWorker(d,worker(1),Set.of(A)),b=runningWorker(d,worker(2),Set.of(B));Snapshot s=d.snapshot();ClaimSnapshot c=claim(d,a),other=claim(d,b);
            for(Settlement bad:List.of(proof(b,SettlementKind.WORK_SETTLED,true),proof(a,SettlementKind.WORK_SETTLED,false),proof(a,SettlementKind.EVENT_START_APPLIED,true)))
                rejectsRestore(snapshotWith(s,List.of(altered(c,a,c.resources(),State.RELEASED,PROOF,bad,RELEASE),other)));
            rejectsRestore(snapshotWith(s,List.of(altered(c,a,c.resources(),State.QUARANTINED,PROOF,null,RELEASE),other)));
            rejectsRestore(snapshotWith(s,List.of(altered(c,a,c.resources(),State.PREPARED,PROOF,null,null),other)));
            rejectsRestore(snapshotWith(s,List.of(altered(c,a,c.resources(),State.RELEASE_PENDING,PROOF,proof(a,SettlementKind.WORK_SETTLED,true),RELEASE),other)));
        });
        test("history and nested resource values are defensive immutable copies",()->{
            var guard=new HashSet<>(GUARD);Binding b=new Binding(WORLD,"minecraft:overworld",CONTEXT,guard);guard.clear();check(b.fullGuard().equals(GUARD),"binding aliases input");
            var d=new CropOwnership(b,EPOCH);var footprint=new HashSet<>(Set.of(A,B));Token t=take(d.acquireWorker(worker(1),footprint));footprint.clear();
            Snapshot s=d.snapshot();check(claim(d,t).resources().equals(Set.of(A,B)),"claim aliases input");
            immutable(()->b.fullGuard().clear());immutable(()->s.claims().clear());immutable(()->s.claims().get(0).resources().clear());
            var list=new ArrayList<>(s.claims());Snapshot copy=new Snapshot(s.schema(),s.binding(),s.epoch(),s.nextSerial(),list);list.clear();check(copy.claims().size()==1,"snapshot aliases list");
        });
        test("claim limit includes released tombstones and is failure atomic",()->{
            var d=ledger();for(int i=0;i<128;i++){Token t=runningWorker(d,worker(i),Set.of(new Cell(1000+i,64,0)));finishWorker(d,t);}
            Snapshot before=d.snapshot();check(before.claims().size()==128,"lost terminal history");
            reject(()->d.acquireWorker(worker(129),Set.of(C)));check(before.equals(d.snapshot()),"capacity failure changed state");
            var restored=CropOwnership.restore(binding(),id(904),before);reject(()->restored.acquireWorker(worker(129),Set.of(C)));
        });
        test("cross thread mutation observation and release are refused",()->{
            var d=ledger();Token t=runningWorker(d,worker(1),Set.of(A));Snapshot before=d.snapshot();
            List<Checked> calls=List.of(()->d.acquireWorker(worker(2),Set.of(B)),()->d.acquireEvent(event(1),Mode.SHAM,10,10),
                ()->d.activate(t,PROOF),()->d.beginExecution(t),()->d.authorizes(t,Set.of(A)),()->d.snapshot(),
                ()->d.prepareRelease(t,proof(t,SettlementKind.WORK_SETTLED,true)),()->d.acknowledgeRelease(t,RELEASE),()->d.quarantine(t));
            for(Checked call:calls){AtomicReference<Throwable> failure=new AtomicReference<>();Thread thread=new Thread(()->{try{call.run();}catch(Throwable ex){failure.set(ex);}});thread.start();thread.join();
                check(failure.get() instanceof IllegalStateException,"cross-thread access accepted or wrong failure: "+failure.get());}
            check(before.equals(d.snapshot()),"cross-thread access mutated state");
        });
        test("bounded exhaustive independent three worker acquisition release quarantine oracle",()->exhaustive());
        System.out.println("PASS "+passed+" crop ownership contract groups; 6561 independent model sequences; Forge and durable IO not executed");
    }

    /** Oracle has only occupancy and tombstones; it does not implement the production state machine. */
    private static void exhaustive() throws Exception {
        List<Set<Cell>> resources=List.of(Set.of(A),Set.of(A,B),Set.of(B));
        int sequences=9*9*9*9;
        for(int sequence=0;sequence<sequences;sequence++){
            var d=ledger();Token[] tokens=new Token[3];int[] state=new int[3]; // 0 unseen, 1 executing, 2 released, 3 quarantined
            int encoded=sequence;
            for(int step=0;step<4;step++){
                int action=encoded%9;encoded/=9;int actor=action%3;int operation=action/3;
                if(operation==0){
                    Snapshot before=d.snapshot();
                    if(state[actor]!=0){final int who=actor;reject(()->d.acquireWorker(worker(who),resources.get(who)));check(before.equals(d.snapshot()),"oracle replay mutated");}
                    else{
                        boolean blocked=false;for(int other=0;other<3;other++)if(state[other]==1||state[other]==3){var overlap=new HashSet<>(resources.get(actor));overlap.retainAll(resources.get(other));blocked|=!overlap.isEmpty();}
                        Optional<Token> result=d.acquireWorker(worker(actor),resources.get(actor));check(result.isEmpty()==blocked,"oracle conflict mismatch seq="+sequence+" step="+step);
                        if(blocked)check(before.equals(d.snapshot()),"oracle conflict partially acquired");
                        else{tokens[actor]=take(result);d.activate(tokens[actor],PROOF);d.beginExecution(tokens[actor]);state[actor]=1;}
                    }
                }else if(tokens[actor]!=null){
                    if(operation==1){
                        if(state[actor]==1){finishWorker(d,tokens[actor]);state[actor]=2;}
                        else{final Token token=tokens[actor];reject(()->d.prepareRelease(token,proof(token,SettlementKind.WORK_SETTLED,true)));}
                    }else if(state[actor]==1){d.quarantine(tokens[actor]);state[actor]=3;}
                    else if(state[actor]==2){final Token token=tokens[actor];reject(()->d.quarantine(token));}
                }
                int count=0;for(int who=0;who<3;who++)if(tokens[who]!=null){count++;State expected=state[who]==1?State.EXECUTING:state[who]==2?State.RELEASED:State.QUARANTINED;
                    check(claim(d,tokens[who]).state()==expected,"oracle state mismatch seq="+sequence+" step="+step);
                    check(d.authorizes(tokens[who],resources.get(who))==(state[who]==1),"oracle write authorization mismatch");}
                check(d.snapshot().claims().size()==count,"oracle leaked or lost claim");
            }
        }
    }
}
