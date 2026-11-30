package dev.hearthbound.experiment;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.FileTime;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;

import dev.hearthbound.experiment.CropOwnership.Binding;
import dev.hearthbound.experiment.CropOwnership.Cell;
import dev.hearthbound.experiment.CropOwnership.Domain;
import dev.hearthbound.experiment.CropOwnership.Mode;
import dev.hearthbound.experiment.CropOwnership.Owner;
import dev.hearthbound.experiment.CropOwnership.Settlement;
import dev.hearthbound.experiment.CropOwnership.SettlementKind;
import dev.hearthbound.experiment.CropOwnership.State;
import dev.hearthbound.experiment.CropOwnership.Token;

/** Real local-Linux filesystem contracts. No Minecraft save/physical-evidence truth is simulated. */
public final class CropOwnershipJournalTest {
    @FunctionalInterface interface Checked { void run() throws Exception; }
    private static final UUID WORLD = id(1), EPOCH = id(2);
    private static final String HASH = "a".repeat(64), PROOF = "b".repeat(64);
    private static final Cell A = new Cell(1,64,1), B = new Cell(2,64,1);
    private static int passed;
    private static Path root;
    private static UUID id(long n) { return new UUID(0,n); }
    private static Binding binding() { return new Binding(WORLD,"minecraft:overworld",HASH,Set.of(A,B)); }
    private static Owner worker(long n) { return new Owner(Domain.WORKER,id(100+n),id(200),id(300+n)); }
    private static Owner event(long n) { return new Owner(Domain.EVENT,id(400+n),id(500),id(600+n)); }
    private static Path folder() throws IOException { return Files.createTempDirectory(root,"case-").resolve("owner"); }
    private static void check(boolean condition,String message) { if(!condition)throw new AssertionError(message); }
    private static void reject(Checked code) throws Exception {
        try { code.run(); } catch(IOException|IllegalArgumentException|IllegalStateException expected) { return; }
        throw new AssertionError("invalid ownership IO accepted");
    }
    private static void test(String name,Checked code) throws Exception { code.run();passed++;System.out.println("PASS "+name); }
    private static Token take(CropOwnershipJournal j,long n,Set<Cell> cells) throws IOException {
        return j.acquireWorker(worker(n),cells).orElseThrow();
    }
    private static Token execute(CropOwnershipJournal j,long n,Set<Cell> cells) throws IOException {
        Token token=take(j,n,cells);j.activate(token,PROOF);j.beginExecution(token);return token;
    }
    private static void release(CropOwnershipJournal j,Token token) throws IOException {
        j.prepareRelease(token,new Settlement(token,SettlementKind.WORK_SETTLED,PROOF,PROOF,PROOF,true));
        j.acknowledgeRelease(token,PROOF);
    }
    private static String read(Path dir) throws IOException { return Files.readString(dir.resolve(CropOwnershipJournal.JOURNAL)); }
    private static void rewrite(Path dir,String value) throws IOException { Files.writeString(dir.resolve(CropOwnershipJournal.JOURNAL),value); }
    private static String hash(String value) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.US_ASCII)));
    }
    private static List<String> payloads(String text) {
        var out=new ArrayList<String>();for(String line:text.split("\n"))out.add(line.substring(0,line.lastIndexOf('\t')));return out;
    }
    private static String chain(List<String> payloads) throws Exception {
        String previous="0".repeat(64);var out=new StringBuilder();
        for(String payload:payloads){previous=hash(previous+"\n"+payload+"\n");out.append(payload).append('\t').append(previous).append('\n');}
        return out.toString();
    }
    private static Path prepared() throws Exception {
        Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){take(j,1,Set.of(A));}return dir;
    }
    private static void noOpen(Path dir) throws Exception { reject(()->{try(var ignored=CropOwnershipJournal.open(dir,binding(),id(9))){check(ignored.fenced(),"open fence");}}); }

    public static void main(String[] args) throws Exception {
        if(args.length==2&&args[0].equals("locked-child")){
            try(var ignored=CropOwnershipJournal.open(Path.of(args[1]),binding(),id(9))){
                if(ignored.fenced())System.exit(2);
                System.exit(3);
            }catch(IOException expected){System.exit(0);}
        }
        root=Files.createTempDirectory("hearthbound-ownership-journal-tests-");
        test("durable lifecycle records replay to fenced terminal history",()->{
            Path dir=folder();Token token;String tip;
            try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                check(j.recordCount()==1&&!j.fenced(),"fresh header");
                token=execute(j,1,Set.of(A));j.recordWitness(token,PROOF);
                check(j.authorizes(token,Set.of(A)),"live write refused");
                release(j,token);check(!j.authorizes(token,Set.of(A)),"released write");
                tip=j.journalDigest();check(j.recordCount()==7,"lifecycle durable record count");
                check(j.headerEpoch().equals(EPOCH)&&j.containsDigest(tip)&&!j.containsDigest("0".repeat(64)),"header epoch or prefix proof");
                check(read(dir).endsWith("\t"+tip+"\n"),"tip differs on disk");
            }
            String before=read(dir);
            try(var j=CropOwnershipJournal.open(dir,binding(),id(9))){
                check(j.fenced()&&j.snapshot().claims().get(0).state()==State.RELEASED,"terminal reopen fence");
                check(j.journalDigest().equals(tip)&&!j.authorizes(token,Set.of(A)),"reopened authorization");
                check(j.headerEpoch().equals(EPOCH)&&j.containsDigest(tip),"reopen lost original epoch/prefix");
                reject(()->j.acquireWorker(worker(2),Set.of(A)));
            }
            check(before.equals(read(dir)),"read-only reopen modified journal");
        });
        test("on-time event refusal is durable through release and restart",()->{
            Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                Token w=execute(j,1,Set.of(A));
                check(j.acquireEvent(event(1),Mode.TREATMENT,10,10).isEmpty(),"event stole claim");
                release(j,w);reject(()->j.acquireEvent(event(1),Mode.SHAM,10,10));
                check(j.snapshot().refusals().size()==1,"missing refusal");
            }
            try(var j=CropOwnershipJournal.open(dir,binding(),id(9))){
                check(j.snapshot().refusals().size()==1,"lost durable refusal");
                check(j.snapshot().refusals().get(0).binding().equals(binding()),"refusal binding");
            }
        });
        test("no event early late and worker conflict leave disk unchanged",()->{
            Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                take(j,1,Set.of(A));String before=read(dir);
                check(j.acquireWorker(worker(2),Set.of(A)).isEmpty(),"worker stole claim");
                check(j.acquireEvent(event(1),Mode.NO_EVENT,10,10).isEmpty(),"no-event claim");
                check(j.acquireEvent(event(2),Mode.TREATMENT,10,9).isEmpty(),"early claim");
                check(j.acquireEvent(event(3),Mode.SHAM,10,11).isEmpty(),"late claim");
                check(before.equals(read(dir)),"nonattempt changed disk");
            }
        });
        test("every unresolved state reopens quarantined without mutation permission",()->{
            for(int stage=0;stage<5;stage++){
                Path dir=folder();Token t;
                try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                    t=take(j,1,Set.of(A));
                    if(stage>=1)j.activate(t,PROOF);
                    if(stage>=2)j.beginExecution(t);
                    if(stage==3)j.prepareRelease(t,new Settlement(t,SettlementKind.WORK_SETTLED,PROOF,PROOF,PROOF,true));
                    if(stage==4)j.quarantine(t);
                }
                try(var j=CropOwnershipJournal.open(dir,binding(),id(9))){
                    check(j.snapshot().claims().get(0).state()==State.QUARANTINED,"unresolved owner restored active");
                    check(!j.authorizes(t,Set.of(A)),"old token authorized after restore");
                    reject(()->j.acknowledgeRelease(t,PROOF));
                }
            }
        });
        test("missing or incomplete pair is never recreated",()->{
            Path absent=folder();noOpen(absent);check(!Files.exists(absent),"open created directory");
            Path empty=folder();Files.createDirectory(empty);noOpen(empty);
            reject(()->CropOwnershipJournal.create(empty,binding(),EPOCH));
            try(var entries=Files.list(empty)){check(entries.findAny().isEmpty(),"adopted orphaned enrollment directory");}
            Path onlyMarker=folder();Files.createDirectory(onlyMarker);Files.writeString(onlyMarker.resolve(CropOwnershipJournal.MARKER),"");
            noOpen(onlyMarker);reject(()->CropOwnershipJournal.create(onlyMarker,binding(),EPOCH));
            check(!Files.exists(onlyMarker.resolve(CropOwnershipJournal.JOURNAL)),"recreated missing journal");
            Path onlyJournal=prepared();Files.delete(onlyJournal.resolve(CropOwnershipJournal.MARKER));noOpen(onlyJournal);
            reject(()->CropOwnershipJournal.create(onlyJournal,binding(),EPOCH));
            check(Files.exists(onlyJournal.resolve(CropOwnershipJournal.JOURNAL)),"existing journal erased");
        });
        test("new creation refuses existing empty files and foreign context",()->{
            Path dir=prepared();String before=read(dir);
            reject(()->CropOwnershipJournal.create(dir,binding(),id(9)));
            Binding wrong=new Binding(id(99),"minecraft:overworld",HASH,Set.of(A,B));
            reject(()->{try(var ignored=CropOwnershipJournal.open(dir,wrong,id(9))){check(ignored.fenced(),"must fence");}});
            check(before.equals(read(dir)),"conflict altered original");
        });
        test("marker corruption and absent journal fail closed",()->{
            Path bad=prepared();Files.writeString(bad.resolve(CropOwnershipJournal.MARKER),"foreign\n");noOpen(bad);
            Path missing=prepared();Files.delete(missing.resolve(CropOwnershipJournal.JOURNAL));noOpen(missing);
        });
        test("truncated and unterminated record prefixes are retained and rejected",()->{
            for(int length:new int[]{0,1,17}){
                Path dir=prepared();byte[] bytes=Files.readAllBytes(dir.resolve(CropOwnershipJournal.JOURNAL));
                Files.write(dir.resolve(CropOwnershipJournal.JOURNAL),java.util.Arrays.copyOf(bytes,length));noOpen(dir);
                check(Files.size(dir.resolve(CropOwnershipJournal.JOURNAL))==length,"partial prefix repaired");
            }
            Path dir=prepared();String full=read(dir);rewrite(dir,full.substring(0,full.length()-1));noOpen(dir);
        });
        test("checksum and canonical byte violations reject",()->{
            Path bad=prepared();String text=read(bad);rewrite(bad,text.replace("WORKER","W0RKER"));noOpen(bad);
            Path crlf=prepared();rewrite(crlf,read(crlf).replace("\n","\r\n"));noOpen(crlf);
            Path unicode=prepared();rewrite(unicode,read(unicode)+"\u00e9\n");noOpen(unicode);
        });
        test("valid checksums cannot admit impossible ownership histories",()->{
            Path dir=prepared();var p=payloads(read(dir));p.add("2\tBEGIN\t1");rewrite(dir,chain(p));noOpen(dir);
            Path released=prepared();p=payloads(read(released));p.add("2\tRELEASE\t1\t"+PROOF);rewrite(released,chain(p));noOpen(released);
            Path witness=prepared();p=payloads(read(witness));p.add("2\tWITNESS\t1\t"+PROOF);rewrite(witness,chain(p));noOpen(witness);
        });
        test("canonical record shape sequence coordinates and domains reject",()->{
            for(String mutation:List.of("sequence","coordinates","domain","extra","unknown")){
                Path dir=prepared();var p=payloads(read(dir));String line=p.get(1);
                switch(mutation){
                    case "sequence"->line=line.replaceFirst("^1","2");
                    case "coordinates"->line=line.replace("1,64,1","01,64,1");
                    case "domain"->line=line.replace("\tWORKER\tWORKER\t","\tWORKER\tEVENT\t");
                    case "extra"->line+="\textra";
                    case "unknown"->line=line.replace("\tWORKER\tWORKER\t","\tUNKNOWN\tWORKER\t");
                    default->throw new AssertionError();
                }
                p.set(1,line);rewrite(dir,chain(p));noOpen(dir);
            }
        });
        test("foreign token and settlement leave journal unchanged",()->{
            Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                Token t=execute(j,1,Set.of(A));String before=read(dir);
                Token foreign=new Token(t.binding(),id(77),t.owner(),t.serial(),t.resourcesDigest());
                check(!j.authorizes(foreign,Set.of(A)),"foreign token wrote");
                reject(()->j.activate(foreign,PROOF));
                reject(()->j.prepareRelease(t,new Settlement(t,SettlementKind.EVENT_START_APPLIED,PROOF,PROOF,PROOF,true)));
                reject(()->j.prepareRelease(t,new Settlement(t,SettlementKind.WORK_SETTLED,PROOF,PROOF,PROOF,false)));
                check(before.equals(read(dir)),"invalid request appended");
            }
        });
        test("same-process and hardlink alias opens preserve original OS lock",()->{
            Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                noOpen(dir);
                Path alias=folder();Files.createDirectory(alias);
                Files.copy(dir.resolve(CropOwnershipJournal.MARKER),alias.resolve(CropOwnershipJournal.MARKER));
                Files.createLink(alias.resolve(CropOwnershipJournal.JOURNAL),dir.resolve(CropOwnershipJournal.JOURNAL));
                noOpen(alias);
                String java=Path.of(System.getProperty("java.home"),"bin","java").toString();
                var child=new ProcessBuilder(java,"-cp",System.getProperty("java.class.path"),
                    CropOwnershipJournalTest.class.getName(),"locked-child",dir.toString()).inheritIO().start();
                check(child.waitFor()==0,"alias rejection released original OS lock");
                check(!j.fenced(),"foreign open fenced original");
            }
        });
        test("symlink directory marker and journal are refused",()->{
            Path dir=prepared();Path alias=root.resolve("dir-link");Files.createSymbolicLink(alias,dir);noOpen(alias);
            Path marker=prepared();Path original=marker.resolve("original-marker");
            Files.move(marker.resolve(CropOwnershipJournal.MARKER),original);
            Files.createSymbolicLink(marker.resolve(CropOwnershipJournal.MARKER),original);noOpen(marker);
            Path journal=prepared();original=journal.resolve("original-log");
            Files.move(journal.resolve(CropOwnershipJournal.JOURNAL),original);
            Files.createSymbolicLink(journal.resolve(CropOwnershipJournal.JOURNAL),original);noOpen(journal);
        });
        test("live external append fences authorization and further acquisition",()->{
            Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                Token t=execute(j,1,Set.of(A));Files.writeString(dir.resolve(CropOwnershipJournal.JOURNAL),"x",StandardOpenOption.APPEND);
                check(!j.authorizes(t,Set.of(A))&&j.fenced(),"external append not fenced");
                reject(()->j.acquireWorker(worker(2),Set.of(B)));
            }
            noOpen(dir);
        });
        test("same-size journal overwrite and marker loss fence live authorization",()->{
            Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                Token t=execute(j,1,Set.of(A));String text=read(dir);rewrite(dir,text.replace("WORKER","W0RKER"));
                Files.setLastModifiedTime(dir.resolve(CropOwnershipJournal.JOURNAL),FileTime.fromMillis(System.currentTimeMillis()+2000));
                check(!j.authorizes(t,Set.of(A))&&j.fenced(),"same-size modification not fenced");
            }
            Path other=folder();try(var j=CropOwnershipJournal.create(other,binding(),EPOCH)){
                Token t=execute(j,1,Set.of(A));Files.delete(other.resolve(CropOwnershipJournal.MARKER));
                check(!j.authorizes(t,Set.of(A))&&j.fenced(),"marker loss not fenced");
            }
        });
        test("failed persistence after in-memory state change globally fences",()->{
            Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                Token t=execute(j,1,Set.of(A));
                // A before-return persistence failure is simulated by exhausting the bounded command capacity.
                for(int n=j.recordCount();n<CropOwnershipJournal.MAX_RECORDS;n++)j.recordWitness(t,PROOF);
                reject(()->j.prepareRelease(t,new Settlement(t,SettlementKind.WORK_SETTLED,PROOF,PROOF,PROOF,true)));
                check(j.fenced()&&!j.authorizes(t,Set.of(A)),"uncertain prepare still authorized");
                check(j.snapshot().claims().get(0).state()==State.RELEASE_PENDING,"fault did not cross memory/persist boundary");
            }
            try(var j=CropOwnershipJournal.open(dir,binding(),id(9))){
                check(j.snapshot().claims().get(0).state()==State.QUARANTINED,"disk executing state not fenced");
            }
        });
        test("durable partial append returns no grant and retained prefix cannot reopen",()->{
            Path dir=folder();String prefix;
            try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                prefix=read(dir);
                j.failNextAppendForTest(CropOwnershipJournal.AppendFault.AFTER_PARTIAL_WRITE);
                reject(()->j.acquireWorker(worker(1),Set.of(A)));
                check(j.fenced(),"partial append left live instance");
                Token retained=j.snapshot().claims().get(0).token();
                check(!j.authorizes(retained,Set.of(A)),"partial acquisition authorized");
                check(read(dir).startsWith(prefix)&&read(dir).length()>prefix.length()&&!read(dir).endsWith("\n"),"partial prefix not retained");
            }
            noOpen(dir);
        });
        test("force-before-ack failure retains complete claim but always fences reopen",()->{
            Path dir=folder();try(var j=CropOwnershipJournal.create(dir,binding(),EPOCH)){
                j.failNextAppendForTest(CropOwnershipJournal.AppendFault.AFTER_FORCE);
                reject(()->j.acquireWorker(worker(1),Set.of(A)));
                check(j.fenced()&&read(dir).endsWith("\n"),"forced record lost or instance active");
            }
            try(var j=CropOwnershipJournal.open(dir,binding(),id(9))){
                check(j.fenced()&&j.snapshot().claims().get(0).state()==State.QUARANTINED,"forced acquisition resurrected");
            }
        });
        test("thread confinement and close are permanent",()->{
            Path dir=folder();var j=CropOwnershipJournal.create(dir,binding(),EPOCH);Token t=execute(j,1,Set.of(A));
            AtomicReference<Throwable> failure=new AtomicReference<>();
            Thread other=new Thread(()->{try{j.authorizes(t,Set.of(A));}catch(Throwable ex){failure.set(ex);}});
            other.start();other.join();check(failure.get()instanceof IllegalStateException,"cross thread inspected live owner");
            j.close();j.close();check(j.fenced()&&!j.authorizes(t,Set.of(A)),"closed handle authorized");
            reject(()->j.acquireWorker(worker(2),Set.of(B)));
        });
        test("fresh epoch required on cold open",()->{
            Path dir=prepared();reject(()->{try(var ignored=CropOwnershipJournal.open(dir,binding(),EPOCH)){check(ignored.fenced(),"open fence");}});
        });
        System.out.println("PASS "+passed+" durable crop ownership journal groups; retained filesystem fixtures="+root
                +"; Minecraft save atomicity and physical evidence truth not tested");
    }
}

