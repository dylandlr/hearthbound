"""Independent native ownership evidence replay. No native action is invoked here."""
import hashlib
import gzip
import json
import re
import struct
import uuid
import zlib
from pathlib import Path

from crop_treatment_evidence import strict_object
from crop_ownership_protocol import CASES, COMMAND, PREFIX, SCHEMA, EVENT_GUARD, SEED, cold_load_commands, cold_ticket_commands, geometry
from run_colony_reliability_trial import NbtReader

HEX = re.compile(r"[0-9a-f]{64}\Z")
DECIMAL = re.compile(r"0|[1-9][0-9]*\Z")
SIGNED = re.compile(r"0|-?[1-9][0-9]*\Z")
ZERO = "0" * 64
LIVE = {"PREPARED", "OWNED", "EXECUTING", "RELEASE_PENDING", "QUARANTINED"}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=strict_object,
                      parse_constant=lambda v: (_ for _ in ()).throw(ValueError("nonfinite JSON: " + v)))


def canonical_uuid(value):
    check(isinstance(value, str) and str(uuid.UUID(value)) == value, "noncanonical UUID")
    return value


def integer(value, signed=False):
    check(isinstance(value, str) and (SIGNED if signed else DECIMAL).fullmatch(value) is not None,
          "noncanonical integer")
    result=int(value)
    check(-(1<<63)<=result<(1<<63),"integer outside signed long")
    return result


def digest(value):
    check(isinstance(value, str) and HEX.fullmatch(value) is not None, "invalid digest")
    return value


def cells(value):
    check(isinstance(value, str), "invalid cells")
    result = []
    for row in value.split(";"):
        xyz = row.split(",")
        check(len(xyz) == 3, "cell coordinate count")
        x, y, z = map(lambda v: integer(v, True), xyz)
        check(-33554432 <= x <= 33554431 and -2048 <= y <= 2047 and -33554432 <= z <= 33554431,
              "unrepresentable cell")
        result.append((x, y, z))
    check(1 <= len(result) <= 4096 and result == sorted(set(result)), "noncanonical cell set")
    return tuple(result)


def resource_digest(points):
    return sha(("crop-ownership-resources-v1\n" +
                "".join(f"{x},{y},{z}\n" for x, y, z in points)).encode("ascii"))


def parse_journal(payload, expected_world=None, expected_context=None):
    """Replay persisted operations against independent occupancy/state invariants.

    Valid evidence digests are retained as references only. Acceptance additionally
    requires the corresponding physical/native witness files and stopped world.
    """
    check(isinstance(payload, bytes) and payload and len(payload) <= 32 * 1024 * 1024,
          "journal byte bound")
    check(payload.endswith(b"\n") and b"\r" not in payload and b"\x00" not in payload,
          "incomplete or noncanonical journal")
    text = payload.decode("ascii", errors="strict")
    lines = text.splitlines()
    check(1 <= len(lines) <= 2048 and all(len(line)+1<=262144 for line in lines), "journal line count/length")
    previous = ZERO
    claims, refusals, used, witnesses = {}, [], set(), []
    binding = None
    next_serial = 1

    def claim(serial, state=None):
        c = claims.get(integer(serial))
        check(c is not None, "unknown claim")
        if state is not None:
            check(c["state"] in state, "illegal claim transition")
        return c

    def fields(parts, count):
        check(len(parts) == count, "journal command field count")

    def owner(values):
        domain, principal, run, operation = values
        check(domain in ("WORKER", "EVENT"), "unknown owner domain")
        canonical_uuid(principal); canonical_uuid(run); canonical_uuid(operation)
        check(operation not in used, "operation replay")
        return dict(domain=domain, principal=principal, run=run, operation=operation)

    def occupied(points):
        return any(c["state"] in LIVE and set(c["resources"]) & set(points) for c in claims.values())

    for sequence, raw in enumerate(lines):
        parts = raw.split("\t")
        check(len(parts) >= 4 and integer(parts[0]) == sequence, "journal sequence")
        recorded = digest(parts.pop())
        canonical = "\t".join(parts)
        check(sha((previous + "\n" + canonical + "\n").encode("ascii")) == recorded,
              "journal chain mismatch")
        previous = recorded
        command, args = parts[1], parts[2:]
        if sequence == 0:
            fields(args, 6)
            check(command == "HEADER" and args[0] == "1", "ownership header")
            world, dimension, context, epoch, encoded = args[1:]
            canonical_uuid(world); canonical_uuid(epoch); digest(context)
            check(re.fullmatch(r"[a-z0-9_.-]+:[a-z0-9/._-]+", dimension) and len(dimension) <= 255,
                  "dimension")
            guard = cells(encoded)
            binding = dict(world=world, dimension=dimension, context=context, epoch=epoch,
                           guard=guard, guard_digest=resource_digest(guard))
            check(expected_world is None or world == expected_world, "journal world binding")
            check(expected_context is None or context == expected_context, "journal context binding")
            continue
        check(command != "HEADER", "duplicate header")
        if command in ("WORKER", "EVENT"):
            check(next_serial <= 128, "ownership history capacity")
            fields(args, 5 if command == "WORKER" else 7)
            own = owner(args[:4])
            check(own["domain"] == command, "owner/command domain mismatch")
            if command == "WORKER":
                points = cells(args[4])
                check(not occupied(points), "persisted conflicting worker grant")
            else:
                mode, due, now = args[4:]
                check(mode in ("TREATMENT", "SHAM") and integer(due) == integer(now),
                      "persisted no-event or off-time acquisition")
                points = binding["guard"]
                if occupied(points):
                    refusals.append(dict(serial=next_serial, owner=own, tick=int(due)))
                    used.add(own["operation"]); next_serial += 1
                    continue
            claims[next_serial] = dict(serial=next_serial, owner=own, resources=points,
                                      resources_digest=resource_digest(points), state="PREPARED",
                                      acquisition=None, settlement=None, release=None)
            used.add(own["operation"]); next_serial += 1
        elif command == "ACTIVATE":
            fields(args, 2); c = claim(args[0], {"PREPARED"})
            c.update(state="OWNED", acquisition=digest(args[1]))
        elif command == "BEGIN":
            fields(args, 1); claim(args[0], {"OWNED"})["state"] = "EXECUTING"
        elif command == "WITNESS":
            fields(args, 2); c = claim(args[0], {"EXECUTING"})
            witnesses.append(dict(sequence=sequence, serial=c["serial"], sha256=digest(args[1])))
        elif command == "PREPARE_RELEASE":
            fields(args, 6)
            serial, kind, physical, custody, settlement, clear = args
            c = claim(serial)
            check(clear == "true", "uncleared custody release")
            check(kind in ("EVENT_START_APPLIED", "WORK_SETTLED", "CANCELLED_UNSTARTED"),
                  "invalid settlement kind")
            if kind == "CANCELLED_UNSTARTED":
                check(c["state"] in ("PREPARED", "OWNED"), "cancel after execution")
            else:
                check(c["state"] == "EXECUTING" and c["owner"]["domain"] ==
                      ("EVENT" if kind == "EVENT_START_APPLIED" else "WORKER"), "settlement domain/state")
            c.update(state="RELEASE_PENDING", settlement=dict(kind=kind, physical=digest(physical),
                     custody=digest(custody), durable=digest(settlement), custody_clear=True))
        elif command == "RELEASE":
            fields(args, 2); c = claim(args[0], {"RELEASE_PENDING"})
            c.update(state="RELEASED", release=digest(args[1]))
        elif command == "QUARANTINE":
            fields(args, 1); c = claim(args[0], LIVE); c["state"] = "QUARANTINED"
        else:
            raise ValueError("unknown ownership command: " + command)
    return dict(binding=binding, claims=list(claims.values()), refusals=refusals,
                witnesses=witnesses, records=len(lines), tail=previous,
                journal_sha256=sha(payload), next_serial=next_serial)


def load(raw):
    return json.loads(raw, object_pairs_hook=strict_object,
                      parse_constant=lambda v: (_ for _ in ()).throw(ValueError("nonfinite JSON: "+v)))


class SavedNbt(NbtReader):
    """Preserve UUID int arrays and JSON byte arrays rather than trusting exports."""
    def value(self, kind, depth=0):
        if kind in (7,11):
            count=self.number("i");check(depth<=64 and 0<=count<=4_000_000,"saved array bound")
            raw=self.take(count*(1 if kind==7 else 4))
            return raw if kind==7 else list(struct.unpack(f">{count}i",raw))
        if kind==12:
            count=self.number("i");check(depth<=64 and 0<=count<=4_000_000,"saved long array bound")
            return struct.unpack(f">{count}Q",self.take(count*8))
        return super().value(kind,depth)


def block(section,x,y,z):
    palette=section["palette"];check(0<len(palette)<=4096,"saved block palette bound")
    index=0
    if len(palette)>1:
        width=max(4,(len(palette)-1).bit_length());per_long=64//width;packed=section["data"]
        check(len(packed)==(4096+per_long-1)//per_long,"saved packed block section")
        coordinate=(y%16)*256+(z%16)*16+x%16
        index=(packed[coordinate//per_long]>>((coordinate%per_long)*width))&((1<<width)-1)
    check(index<len(palette),"saved palette index")
    state=palette[index];properties=state.get("Properties",{})
    return state["Name"]+("["+",".join(k+"="+properties[k] for k in sorted(properties))+"]" if properties else "")


def nbt(path):
    return SavedNbt(gzip.decompress(Path(path).read_bytes())).root()


def nbt_uuid(parts):
    check(type(parts) is list and len(parts)==4,"saved UUID array")
    return str(uuid.UUID(bytes=b"".join((p&0xffffffff).to_bytes(4,"big") for p in parts)))


def item_counts(items):
    result={}
    for item in items:
        name,count=item["id"],item["Count"]
        check(type(count) is int and 0<count<=64,"saved stack count")
        result[name]=result.get(name,0)+count
    return result


def readonly_suffix(records):
    allowed={"VILLAGE_STARTED","LOCAL_OBSERVATION","WORK_DECISION","WORK_STARTED","WORK_SETTLED"}
    for row in records:
        check(row["type"] in allowed and row.get("kind") in (None,"","WAIT","OBSERVE"),"unsaved suffix is not read-only history")
        if row["type"] in ("WORK_STARTED","WORK_SETTLED"):
            check(("offer" if row["type"]=="WORK_STARTED" else "outcome") in row,"unsaved action metadata missing")
        for field in ("offer","outcome"):
            if field in row:
                check(row[field].get("kind") in ("WAIT","OBSERVE"),"unsaved nested material work")
        if row["type"]=="WORK_DECISION":
            selected=[offer for offer in row["offers"] if offer["id"]==row["selected"]]
            check(len(selected)==1 and selected[0]["kind"] in ("WAIT","OBSERVE"),"unsaved decision selected material work")


def model_agrees(model, parsed, restored=False):
    binding=parsed["binding"]
    canonical_uuid(model["epoch"])
    check((model["epoch"]!=binding["epoch"]) if restored else (model["epoch"]==binding["epoch"]),"native model epoch")
    check(model["schema"]==1 and model["binding"]["world"]==binding["world"]
          and model["binding"]["contextDigest"]==binding["context"]
          and model["binding"]["dimension"]==binding["dimension"],"native model binding")
    points=lambda rows:tuple(sorted((r["x"],r["y"],r["z"]) for r in rows))
    check(points(model["binding"]["fullGuard"])==binding["guard"] and
          model["nextSerial"]==parsed["next_serial"],"native model geometry/serial")
    check(len(model["claims"])==len(parsed["claims"]) and len(model.get("refusals",[]))==len(parsed["refusals"]),
          "native claim/refusal count differs from journal")
    def token_binding(token):
        check(token["binding"]==model["binding"] and token["epoch"]==binding["epoch"],"foreign/stale native token")
    for actual,expected in zip(model["claims"],parsed["claims"],strict=True):
        token=actual["token"]
        token_binding(token)
        state="QUARANTINED" if restored and expected["state"] in LIVE else expected["state"]
        check(token["serial"]==expected["serial"] and token["owner"]==expected["owner"]
              and token["resourcesDigest"]==expected["resources_digest"] and points(actual["resources"])==expected["resources"]
              and actual["state"]==state and actual.get("acquisitionEvidence")==expected["acquisition"]
              and actual.get("durableReleaseEvidence")==expected["release"],"native claim differs from independent replay")
        settlement=actual.get("settlement");e=expected["settlement"]
        check((settlement is None)==(e is None),"native settlement presence")
        if e:
            check(settlement["token"]==token,"native settlement token differs")
            check(settlement["kind"]==e["kind"] and settlement["physicalEvidence"]==e["physical"]
                  and settlement["custodyEvidence"]==e["custody"] and settlement["durableSettlementEvidence"]==e["durable"]
                  and settlement["custodyClear"] is True,"native settlement differs")
    for actual,expected in zip(model.get("refusals",[]),parsed["refusals"],strict=True):
        token_binding(actual)
        check(actual["serial"]==expected["serial"] and actual["owner"]==expected["owner"]
              and actual["dueTick"]==expected["tick"],"native refusal differs")


def manifest(directory,slot):
    value=read_json(directory/"manifest.json")
    check(value["case"]==slot,"saved manifest case")
    check(value.get("extraction_errors",[])==[],"saved artifact extraction incomplete")
    names=set()
    for row in value["copied"]:
        relative=Path(row["path"]);path=directory/relative
        check(not relative.is_absolute() and ".." not in relative.parts and row["path"] not in names,
              "unsafe or duplicate saved artifact")
        names.add(row["path"]);raw=path.read_bytes()
        check(len(raw)==row["bytes"] and sha(raw)==row["sha256"],"saved artifact digest changed")
    check(not names.intersection(value["missing"]),"artifact both present and missing")
    return value


def native_nodes(snapshot):
    """Gson crash arrays omit explicit JsonNull fields; material fields are mandatory."""
    result={}
    for original in snapshot["nodes"]:
        row=dict(age=None,moisture=None,items=None);row.update(original)
        point=(row["x"],row["y"],row["z"])
        check(all(type(v) is int for v in point) and point not in result and row["loaded"] is True
              and isinstance(row["block"],str),"invalid/unloaded/duplicate native node")
        for name,block_name in (("age","minecraft:wheat"),("moisture","minecraft:farmland")):
            if row["block"]==block_name:check(type(row[name]) is int and 0<=row[name]<=7,"missing/invalid material block property")
            else:check(row[name] is None,"unexpected property on nonmaterial block")
        if row["block"] in ("minecraft:chest","minecraft:furnace"):
            check(isinstance(row["items"],dict) and all(isinstance(k,str) and type(v) is int and v>0 for k,v in row["items"].items()),
                  "missing/invalid loaded native container inventory")
        else:check(row["items"] is None,"unexpected inventory on noncontainer")
        result[point]=row
    return result


def saved_state(directory,snapshot,world,readonly_prefix=False):
    """Read actual NBT/Anvil blocks, containers, actor cargo and worker history."""
    identity=nbt(directory/"data/hearthbound_world_identity_v1.dat")["data"]
    level=nbt(directory/"level.dat")["Data"]
    check(identity["worldUuid"]==world and level["WorldGenSettings"]["seed"]==SEED,"saved native identity/seed")
    chunks={};entities=[];containers={}
    for path in sorted((directory/"chunks").glob("*.anvil")):
        raw=path.read_bytes();check(raw and raw[0] in (1,2,3),"saved region codec")
        tree=SavedNbt({1:gzip.decompress,2:zlib.decompress,3:bytes}[raw[0]](raw[1:])).root()
        if path.name.startswith("region_"):
            key=(tree["xPos"],tree["zPos"]);check(key not in chunks,"duplicate saved chunk")
            chunks[key]={s["Y"]:s["block_states"] for s in tree["sections"] if "block_states" in s}
            for be in tree["block_entities"]:
                containers[(be["x"],be["y"],be["z"])]=be
        else:
            entities.extend(tree["Entities"])
    for row in native_nodes(snapshot).values():
        pos=(row["x"],row["y"],row["z"]);x,y,z=pos
        check(row["loaded"] is True and (x//16,z//16) in chunks,"unloaded or absent saved observed cell")
        actual=block(chunks[x//16,z//16][y//16],x,y,z)
        check(actual.split("[")[0]==row["block"],f"saved block differs {pos}")
        if row["age"] is not None:
            check(f"age={row['age']}" in actual,"saved crop age differs")
        if row.get("moisture") is not None:
            check(f"moisture={row['moisture']}" in actual,"saved farmland moisture differs")
        if row.get("items") is not None:
            check(pos in containers and item_counts(containers[pos].get("Items",[]))==row["items"],"saved stock differs")
    actors={nbt_uuid(e["UUID"]):e for e in entities if "UUID" in e}
    expected_guard={e["uuid"]:e for e in snapshot["guardEntities"]}
    for identity,observed in expected_guard.items():
        check(identity in actors and actors[identity]["id"]==observed["type"],"saved guard entity identity differs")
    if snapshot["slot"]=="ow-n09-foreign-entity":
        foreign=[e for e in entities if "cf_foreign" in e.get("Tags",[])]
        check(len(foreign)==1 and nbt_uuid(foreign[0]["UUID"]) in expected_guard
              and foreign[0]["id"]=="minecraft:villager" and foreign[0]["Pos"]==[2048.5,64.0,0.5],
              "saved native foreign guard occupant missing or moved")
    for actor in snapshot["actors"]:
        check(actor["uuid"] in actors and actor["alive"],"saved fixture citizen missing")
        memory=actors[actor["uuid"]]["ForgeData"]["hearthbound.village_economy.v0_23"]
        check(item_counts(memory.get("cargo",[]))==actor["cargo"],"saved owned cargo differs")
        # Restart may hold execution, but may not consume, return, or replace owned material.
        if actor.get("job") and not readonly_prefix:
            check(nbt_uuid(memory["optionId"])==actor["job"],"saved active operation identity differs")
    village=nbt(directory/"data/hearthbound_village_economy_v0_23.dat")["data"]
    records=load(village["records"])
    check((records==snapshot["records"][:len(records)] if readonly_prefix else records==snapshot["records"])
          and village["totals"]==snapshot["totals"],"saved worker history/totals differs")
    if readonly_prefix:
        readonly_suffix(snapshot["records"][len(records):])
    check({k:nbt_uuid(v) for k,v in village["leases"].items()}==snapshot["leases"],"saved local leases differ")
    return dict(observed_cells=len(snapshot["nodes"]),saved_entities=len(entities),worker_records=len(records))


def parse_scheduler(raw,world,run,start,mode,failed_start=False):
    severity="0000000000000000" if mode=="sham" else "3fe0000000000000"
    canonical="hearthbound:event-schedule:v2\n"+("" if mode=="no_event" else
        f"ownership-crop\tcrop_failure\t{start}\t40\t{severity}\n")
    schedule=sha(canonical.encode());previous="0"*64;receipts=[];pending=None
    check(raw.endswith(b"\n") and b"\r" not in raw,"scheduler canonical lines")
    for sequence,line in enumerate(raw.decode("ascii").splitlines()):
        parts=line.split("\t");check(len(parts)>=5 and parts[0]==str(sequence) and parts[1]==previous,"scheduler chain sequence")
        check(sha("\t".join(parts[:-1]).encode())==parts[-1],"scheduler checksum")
        previous=parts[-1];op,args=parts[2],parts[3:-1]
        if sequence==0:
            check(op=="BIND" and args==[world,run,schedule],"scheduler foreign binding")
        elif op=="PREPARE":
            check(mode!="no_event" and pending is None and args==[str(len(receipts)),str(start+40*len(receipts))]
                  and len(receipts)<2,"unexpected scheduler intent")
            pending=len(receipts)
        elif op=="ACK":
            failure=failed_start and pending==0
            check(pending is not None and args[:3]==[str(pending),"FAILED" if failure else "APPLIED","-" if failure else str(start+40*pending)] and len(args)==4,
                  "scheduler receipt chronology/outcome")
            receipts.append(dict(index=pending,tick=start+40*pending,evidence=digest(args[3])));pending=None
        else:
            raise ValueError("unexpected scheduler operation: "+op)
    return dict(digest=schedule,receipts=receipts,pending=pending)


def durable_mutations(frames,terminal,parsed,proofs):
    """Every observed native material action needs its own earlier durable witness."""
    claims={c["serial"]:c for c in parsed["claims"]};witnesses=parsed["witnesses"]
    def physical(proof):
        result={}
        for row in proof["physical"]:
            match=re.fullmatch(r"Block\{([a-z0-9_.:-]+)\}(\[.*\])?",row["state"])
            check(match is not None,"native physical state encoding")
            result[row["x"],row["y"],row["z"]]=match[1]+(match[2] or "")
        return result
    event=[w for w in witnesses if claims[w["serial"]]["owner"]["domain"]=="EVENT"]
    writes=[f["snapshot"] for f in frames if f["phase"]=="EVENT_WRITE"]
    check(len(event)==len(writes),"event physical writes lack distinct durable BEFORE witnesses")
    from crop_ownership_protocol import EVENT_CROPS
    for i,(witness,snapshot) in enumerate(zip(event,writes,strict=True)):
        proof=proofs[witness["sha256"]];before=physical(proof)
        check(proof["stage"]=="BEFORE_EVENT_WRITE" and proof["tick"]==snapshot["tick"]
              and witness["sequence"]<snapshot["bridge"]["journal_records"]
              and all(before[p]==("minecraft:air" if p in EVENT_CROPS[:i] else "minecraft:wheat[age=7]") for p in EVENT_CROPS),
              "event intent was not durable before exact native removal")
    worker=[(w,proofs[w["sha256"]]) for w in witnesses if claims[w["serial"]]["owner"]["domain"]=="WORKER"]
    used=set()
    def candidates(record,phase):
        result=[]
        for witness,proof in worker:
            claim=claims[witness["serial"]]
            if claim["owner"]["operation"]!=record.get("job") or proof["tick"]!=record["tick"]:continue
            actor,=[a for a in proof["actors"] if a["citizen"]==claim["owner"]["principal"]]
            if actor["phase"]==phase:
                check(proof["stage"]=="BEFORE_WORKER_WRITE" and len(proof["records"])<record["sequence"],"worker proof recorded after effect")
                result.append((witness,proof,actor))
        return result
    def take(candidate):
        check(candidate[0]["sha256"] not in used,"one before witness reused for different material effects")
        used.add(candidate[0]["sha256"])
    for record in terminal["records"]:
        kind=record["type"]
        if kind=="ITEM_PICKED_UP":
            before=candidates(record,"EXTRACTING")
            check(len(before)==1 and not before[0][2]["cargo"],"native pickup lacks unique empty-cargo intent")
            take(before[0])
        elif kind=="HARVEST_REPLANT_VERIFIED":
            before=candidates(record,"FARM_CROP");after=candidates(record,"HARVESTING")
            packed=record["crop"];x=packed>>38;y=packed&0xfff;z=(packed>>12)&0x3ffffff
            if z>=1<<25:z-=1<<26
            if y>=1<<11:y-=1<<12
            crop=(x,y,z)
            before_consume=dict(record["cargo"])
            before_consume["minecraft:wheat_seeds"]=before_consume.get("minecraft:wheat_seeds",0)+1
            check(len(before)==len(after)==1 and physical(before[0][1])[crop]=="minecraft:wheat[age=7]"
                  and before[0][2]["cargo"]=={"minecraft:wheat_seeds":1}
                  and physical(after[0][1])[crop]=="minecraft:air" and after[0][2]["cargo"]==before_consume
                  and before[0][0]["sequence"]<after[0][0]["sequence"],"native remove/replant lacks two ordered durable intents")
            take(before[0]);take(after[0])
        elif kind=="ITEMS_DELIVERED":
            before=candidates(record,"INSERTING")
            check(len(before)>=len(record["items"]) and before[0][2]["cargo"]==record["items"],"native delivery lacks per-stack durable intents")
            for candidate in before:take(candidate)
    check(len(used)==len(worker),"unexplained worker mutation intent")
    return len(event)+len(worker)


def saved_checkpoint(directory,parsed,schedule,snapshot):
    marker=nbt(directory/"data/hearthbound_crop_ownership_v1.dat")["data"]
    b=parsed["binding"]
    check(marker["schema"]==1 and [marker[k] for k in ("world","dimension","context","epoch")]
          ==[b[k] for k in ("world","dimension","context","epoch")]
          and marker["schedulerRun"]==snapshot["scheduler"]["run"] and marker["scheduleDigest"]==schedule["digest"]
          and marker["mode"]==snapshot["bridge"]["mode"] and marker["revision"]==snapshot["bridge"]["checkpoint"]
          and marker["revision"]>0,"saved native checkpoint binding/revision")
    raw=(directory/"crop-ownership-v1/crop-ownership-v1.log").read_bytes()
    tips={line.decode("ascii").split("\t")[-1] for line in raw.splitlines()}
    check(marker["tip"] in tips,"saved checkpoint is not a durable complete ownership prefix")
    return marker


def java_uuid(text):
    """Java nameUUIDFromBytes has raw MD5 input, with UUIDv3 version/variant bits."""
    return str(uuid.UUID(bytes=hashlib.md5(text.encode("utf-8")).digest(),version=3))


def native_owner_context(parsed,schedule,snapshot,slot,context):
    world=parsed["binding"]["world"]
    scheduler_run=java_uuid(world+":"+slot+":"+context+":scheduler")
    check(snapshot["scheduler"]["run"]==scheduler_run,"scheduler run differs from prospective world/slot/context")
    transition=world+":"+scheduler_run+":"+schedule["digest"]+":ownership-crop:start"
    event_owner=dict(domain="EVENT",principal=world,run=java_uuid(scheduler_run),
                     operation=java_uuid(world+"\n"+scheduler_run+"\n"+transition))
    start_rows=[r for r in snapshot["records"] if r["type"]=="WORK_STARTED"]
    starts={r["job"]:r for r in start_rows}
    check(len(starts)==len(start_rows),"duplicate native work operation")
    actor_ids={a["uuid"] for a in snapshot["actors"]}
    for row in parsed["claims"]+parsed["refusals"]:
        owner=row["owner"]
        if owner["domain"]=="EVENT":check(owner==event_owner,"event owner not bound to real due scheduler transition")
        else:
            started=starts.get(owner["operation"])
            check(started is not None and owner["principal"] in actor_ids and started["citizen"]==owner["principal"]
                  and started["session"]==owner["run"]==snapshot["session"] and started["offer"]["kind"]=="HARVEST_REPLANT"
                  and started["offer"]["citizen"]==owner["principal"],
                  "worker owner not bound to actual enrolled worker operation")
            packed=started["offer"]["auxiliary"];x=packed>>38;y=packed&0xfff;z=(packed>>12)&0x3ffffff
            if y>=1<<11:y-=1<<12
            if z>=1<<25:z-=1<<26
            g=geometry(slot);crop=(x,y,z)
            check(crop in map(tuple,g["worker_crops"]) and set(row["resources"])=={crop,(x,y-1,z),tuple(g["nodes"]["depot"])},
                  "worker grant differs from actual crop/support/depot footprint")


def case_oracle(slot,frames,terminal,parsed,schedule,start,proofs):
    """Case-specific observations: real blocks/cargo and real native ordering."""
    case=CASES[slot];g=geometry(slot);snapshots=[f["snapshot"] for f in frames]
    by_phase={}
    for frame in frames:by_phase.setdefault(frame["phase"],[]).append(frame["snapshot"])
    def phase(name):
        check(name in by_phase,"missing native boundary "+name);return by_phase[name][0]
    def nodes(s):return native_nodes(s)
    def owner_claims(s,domain):return [c for c in s["bridge"]["ownership"]["claims"] if c["token"]["owner"]["domain"]==domain]
    initial=phase("BIND");base=nodes(initial);last=nodes(terminal)
    crops={tuple(p) for p in g["worker_crops"]+g["event_crops"]};eventcrops=[tuple(p) for p in g["event_crops"]]
    depot=tuple(g["nodes"]["depot"])
    check(initial["actors"][0]["cargo"]=={} and initial["leases"]=={} and base[depot]["items"]=={"minecraft:wheat_seeds":4},"initial native custody differs")
    for p in crops:
        check(base[p]["block"]=="minecraft:wheat" and base[p]["age"]==7
              and base[p[0],p[1]-1,p[2]]["block"]=="minecraft:farmland","initial native crop/support differs")
    expectedwrites=case.expected_writes
    if expectedwrites is None:expectedwrites=0 if slot.endswith("orphan") else 2
    writes=terminal["eventWrites"]
    check(writes==[f"{x},{y},{z}=true" for x,y,z in eventcrops[:expectedwrites]],"event native write prefix differs")
    check(len(by_phase.get("EVENT_WRITE",[]))==expectedwrites,"native event write frames missing")
    for i,s in enumerate(by_phase.get("EVENT_WRITE",[]),1):
        observed=nodes(s)
        check(s["tick"]==start and all(observed[p]["block"]==("minecraft:air" if p in eventcrops[:i] else "minecraft:wheat") for p in eventcrops),
              "actual event crop after-state differs")
    for s in snapshots+[terminal]:
        observed=nodes(s)
        check(set(observed)==set(base),"native observed footprint changed")
        for pos,old in base.items():
            new=observed[pos]
            if pos not in crops:
                check((new["block"],new["age"],new.get("moisture"))==(old["block"],old["age"],old.get("moisture")),"event/worker changed support or guard")
            if pos!=depot:check(new.get("items")==old.get("items"),"undeclared inventory mutation")
        check(not any(e["type"]=="minecraft:item" for e in s["guardEntities"]),"native event spawned loose items")
    records=terminal["records"]
    check([r["sequence"] for r in records]==list(range(1,len(records)+1)),"worker history missing sequence")
    harvest=[r for r in records if r["type"]=="HARVEST_REPLANT_VERIFIED"]
    def packed(pos):
        x,y,z=pos;value=((x&0x3ffffff)<<38)|((z&0x3ffffff)<<12)|(y&0xfff)
        return value if value<1<<63 else value-(1<<64)
    allowed={packed(p):p for p in crops};generated=0
    for r in harvest:
        check(r["crop"] in allowed and r["before_age"]==7 and r["after_age"]==0 and r["seed_consumed"]==1
              and r["native_drops"].get("minecraft:wheat")==1
              and set(r["native_drops"])<={"minecraft:wheat","minecraft:wheat_seeds"},"ordinary native harvest proof differs")
        generated+=r["native_drops"].get("minecraft:wheat_seeds",0)
        check(last[allowed[r["crop"]]]["block"]=="minecraft:wheat" and last[allowed[r["crop"]]]["age"]==0,
              "worker harvest lacks actual surviving replant")
    counts=dict(last[depot]["items"])
    for name,n in terminal["actors"][0]["cargo"].items():counts[name]=counts.get(name,0)+n
    check(counts.get("minecraft:wheat",0)==len(harvest) and counts.get("minecraft:wheat_seeds",0)==4+generated-len(harvest)
          and set(counts)<={"minecraft:wheat","minecraft:wheat_seeds"},"native depot/cargo conservation failed")
    check(terminal["totals"].get("wheat_harvested",0)==len(harvest)
          and terminal["totals"].get("crops_replanted",0)==len(harvest),"physical harvest totals disagree")
    events=[c for c in parsed["claims"] if c["owner"]["domain"]=="EVENT"]
    workers=[c for c in parsed["claims"] if c["owner"]["domain"]=="WORKER"]
    conflict={"ow-n04-worker-before-pickup","ow-n05-worker-cargo","ow-n08-guard-alias","ow-n19-refusal-retry"}
    checks=["full_guard_unchanged_except_owned_crops","native_cargo_conservation","saved_world_readback"]
    observation_latency={}
    if slot in {"ow-n01-treatment","ow-n02-sham","ow-n03-noevent"}:
        actor_id=terminal["actors"][0]["uuid"]
        for crop in eventcrops:
            position=packed(crop)
            observed=[r for r in records if r["type"]=="LOCAL_OBSERVATION" and r["fact"]["position"]==position]
            before=[r for r in observed if r["tick"]<start]
            after=[r for r in observed if start<r["tick"]<=start+400]
            check(before and after,"ordinary worker lacks bounded before/after crop sensing")
            observation_latency[",".join(map(str,crop))]=after[0]["tick"]-start
            for row,expected in ((before[-1],True),(after[0],crop not in eventcrops[:expectedwrites])):
                fact=row["fact"]
                check(fact["mature"] is expected and fact["observer"]==actor_id and fact["tick"]==row["tick"]
                      and fact["items"]=={} and fact["water"] is False,"ordinary private observation differs from physical crop")
                matching=[s for s in by_phase.get("LIVING_AFTER",[]) if s["tick"]==row["tick"]]
                check(len(matching)==1,"ordinary observation lacks native LivingTick AFTER boundary")
                native=matching[0];known=native["actors"][0]["book"].get(str(position))
                check(known and known["fact"]==fact and known.get("packet") is None
                      and known["sender"]==actor_id and known["hops"]==0,"native private book did not retain actual direct observation")
                cell=nodes(native)[crop]
                check((cell["block"]=="minecraft:wheat" and cell["age"]==7)==expected,"private book disagrees with same-tick native block")
        checks+=["ordinary_livingtick_observation","private_book_matches_actual_crop"]
    if slot in conflict:
        before=phase("START_BEFORE");refused=phase("EVENT_REFUSED")
        check(before["tick"]==refused["tick"]==start and len(parsed["refusals"])==1 and not events,
              "incumbent worker did not prevent event acquisition")
        check(before["nodes"]==refused["nodes"] and before["actors"]==refused["actors"] and before["leases"]==refused["leases"],
              "refused event displaced worker resources/custody")
        incumbent=[c for c in owner_claims(before,"WORKER") if c["state"]=="EXECUTING"]
        check(len(incumbent)==1,"no live ordinary incumbent at scheduled conflict")
        if slot=="ow-n04-worker-before-pickup":
            check(not before["actors"][0]["cargo"] and nodes(before)[depot]["items"]=={"minecraft:wheat_seeds":4},"pickup pause not observed")
        elif slot=="ow-n05-worker-cargo":
            check(before["actors"][0]["cargo"]=={"minecraft:wheat_seeds":1} and nodes(before)[depot]["items"]=={"minecraft:wheat_seeds":3},"worker cargo pause not observed")
        elif slot=="ow-n08-guard-alias":
            footprint={(p["x"],p["y"],p["z"]) for p in incumbent[0]["resources"]}
            check(set(map(tuple,g["worker_crops"])).isdisjoint(EVENT_GUARD) and depot in footprint and depot in EVENT_GUARD,
                  "guard alias did not conflict through actual depot")
        else:
            retry=phase("SAME_TICK_RETRY_REFUSED")
            check(retry["tick"]==start and retry["retryChecked"] and any(c["state"]=="RELEASED" for c in owner_claims(retry,"WORKER")),
                  "same-tick worker release/retry refusal not observed")
        check(harvest and any(c["state"]=="RELEASED" for c in workers),"incumbent never completed ordinary native work")
        checks+= ["incumbent_preserved","ordinary_worker_completed"]
    elif slot in ("ow-n06-event-first","ow-n16-foreign-release"):
        held=phase("EVENT_HELD")
        check(len(events)==1 and events[0]["state"]==("QUARANTINED" if slot=="ow-n16-foreign-release" else "EXECUTING") and not workers and not harvest
              and held["tick"]==start and terminal["eventState"]==("QUARANTINED" if slot=="ow-n16-foreign-release" else "HELD"),"event-first conflict was not held")
        if slot=="ow-n16-foreign-release":
            check(phase("FOREIGN_STALE_RELEASE_REFUSED")["challengesChecked"] and phase("END_ONLY_RELEASE_REFUSED")["endReleaseChecked"]
                  and len(schedule["receipts"])==2,"foreign/stale/genuine END challenge missing")
        else:
            check(any(r["type"]=="WORK_SETTLED" and r.get("reason")=="RESOURCE_RESERVED" for r in records),
                  "ordinary worker did not attempt conflicting work")
            hidden={parsed["binding"]["context"],terminal["scheduler"]["run"],schedule["digest"],
                    events[0]["owner"]["operation"],events[0]["owner"]["run"],"ownership-crop","crop_failure"}
            actor_surfaces=json.dumps([s["actors"] for s in snapshots]+[records],sort_keys=True)
            check(all(token not in actor_surfaces for token in hidden),"event ownership metadata leaked into actor surfaces")
        checks+=["event_owner_preserved","worker_admission_refused"]
    elif slot=="ow-n03-noevent":
        check(not events and not workers and not parsed["refusals"] and not schedule["receipts"] and schedule["pending"] is None
              and len(parsed["witnesses"])==0 and terminal["eventState"]=="NO_EVENT","no-event control gained ownership/effects")
        phase("NO_EVENT");checks+=["empty_noevent_control"]
    elif slot in ("ow-n09-foreign-entity","ow-n11-cut-0","ow-n12-cut-1","ow-n12-cut-3","ow-n17-reentrant"):
        check(len(events)==1 and events[0]["state"]=="QUARANTINED" and not workers and not schedule["receipts"],"partial/unsafe event was released")
        if slot=="ow-n09-foreign-entity":check(phase("OCCUPIED_GUARD")["guardEntities"],"foreign entity guard condition absent")
        if slot=="ow-n17-reentrant":check(terminal["callbackFired"],"actual native neighbor callback absent")
        checks+=["quarantined_partial_prefix"]
    elif slot.startswith("ow-n13-"):
        state="PREPARED" if slot.endswith("prepared") else "OWNED"
        check(len(events)==1 and events[0]["state"]==state and not workers and not schedule["receipts"],"wrong interrupted acquisition boundary")
        checks+=["process_loss_at_"+state.lower()]
    elif slot=="ow-n14-crash-worker-cargo":
        check(not events and len(workers)==1 and workers[0]["state"]=="EXECUTING"
              and terminal["actors"][0]["cargo"]=={"minecraft:wheat_seeds":1},"wrong interrupted ordinary cargo boundary")
        checks+=["process_loss_with_actual_worker_cargo"]
    elif slot=="ow-n15-crash-release":
        check(len(events)==1 and events[0]["state"]=="RELEASE_PENDING" and len(schedule["receipts"])==1,"release-pending boundary not observed")
        checks+=["process_loss_after_start_before_release"]
    elif slot=="ow-n18-orphan":
        phase("DECLARED_ORPHAN_FAULT")
        check(not events and not workers and terminal["bridge"]["fenced"] and not harvest and not schedule["receipts"],"orphan native custody did not fence")
        checks+=["orphan_native_memory_fenced"]
    else:
        check(len(events)==1 and events[0]["state"]=="RELEASED" and len(schedule["receipts"])==2
              and terminal["eventState"]=="RELEASED","successful event START/END/release missing")
        phase("EVENT_RELEASED");checks+=["start_receipt_bound_release"]
        if slot=="ow-n07-disjoint":
            atstart=phase("EVENT_ACQUIRED")
            executing=[c for c in owner_claims(atstart,"EVENT") if c["state"]=="EXECUTING"]
            active=[c for c in owner_claims(atstart,"WORKER") if c["state"]=="EXECUTING"]
            check(executing and active and atstart["actors"][0]["cargo"]=={"minecraft:wheat_seeds":1}
                  and workers and harvest and all(set(c["resources"]).isdisjoint(EVENT_GUARD) for c in workers),"disjoint native worker did not coexist/productively finish")
            checks+=["disjoint_native_work_completed"]
        if slot=="ow-n10-start-release":
            grants=[proofs[c["acquisition"]] for c in workers if c["acquisition"]]
            check(grants and min(s["tick"] for s in grants)<start+40 and harvest,"START-released resources not reused before END")
            checks+=["worker_claim_before_end","eventual_native_harvest"]
    return dict(checks=checks,ordinary_observation_latency_ticks=observation_latency)


def replay(directory,source,slot):
    """Acceptance requires a declared, executed Forge world, not a model transcript."""
    from run_crop_ownership import plan,MEASUREMENTS,CRASH_SLOTS,RULES
    out=Path(directory);case=CASES[slot];p=read_json(out/"plan.json")
    check(p==plan(slot,source) and re.fullmatch(r"[0-9a-f]{40}",source or ""),"declared cohort/source changed")
    context=sha((out/"plan.json").read_bytes());result=read_json(out/"result.json")
    check(result["plan_sha256"]==context and result["source"]==source and result["slot"]==slot,"enrollment changed")
    resources=read_json(out/"resources.json");build=resources["build"]
    check(build["source"]==source and build["rules"]==RULES and build["trees"]["build/classes/java/main"] and build["trees"]["build/resources/main"],"native build provenance missing")
    check(resources["measurement"]==dict({name:sha(Path(__file__).with_name(name).read_bytes()) for name in MEASUREMENTS},protocol=p["protocol"]),
          "receiver code differs from measured source")
    check(resources["fixture"]==sha(json.dumps(geometry(slot),sort_keys=True,separators=(",",":")).encode())
          and resources["loot"]["wheat_loot"] and any("create-" in name.lower() for name,_ in build["jars"]),"native geometry/loot provenance missing")
    calls=[load(line) for line in (out/"commands.jsonl").read_bytes().splitlines()]
    check([c["sequence"] for c in calls]==list(range(1,len(calls)+1)),"raw command gap")
    replies=[]
    for call in calls:
        response=call.get("response")
        if call["command"].startswith(COMMAND+" ") and response is not None:
            check(response.strip().startswith(PREFIX),"missing raw native prefix")
            row=load(response.strip()[len(PREFIX):]);check(row["schema"]==SCHEMA and row["status"]=="OK","raw native refusal")
            replies.append((call["command"],row))
    bound=read_json(out/"bind.json");world=canonical_uuid(bound["world"])
    check(result["world"]==world and bound["context"]==context and (COMMAND+f" bind {slot} {context}",bound) in replies,"bind lacks raw provenance")
    start=1200+(20-(bound["bindActorTick"]+1200-bound["bindGameTick"])%20)%20 if slot=="ow-n19-refusal-retry" else 1200
    check(bound["startTick"]==start and bound["bindGameTick"]<1000,"onset retuned or late")
    for _,row in replies:
        check(row["world"]==world and row["context"]==context and row["slot"]==slot,"raw cross-world response")
    check(sum(cmd.startswith(COMMAND+" bind ") for cmd,_ in replies)==1 and sum(cmd==COMMAND+" arm" for cmd,_ in replies)==1,"repeated native enrollment")
    for rule,value in RULES.items():
        check(any(c["command"]==f"gamerule {rule} {value}" and value in (c["response"] or "").lower() for c in calls),"missing declared gamerule")
    # After arming, the executor may observe/control the ordinary worker and save;
    # it may not install blocks, cargo, claims, or invoke a farming implementation.
    arm_index=next(i for i,c in enumerate(calls) if c["command"]==COMMAND+" arm")
    cold_reads=[*cold_load_commands(slot),"execute if entity "+bound["snapshot"]["actors"][0]["uuid"]]
    for c in calls[arm_index+1:]:
        if c["command"] in cold_reads or c["command"] in cold_ticket_commands(slot) or c["command"]=="list":
            check(case.restart,"undeclared cold load query")
        else:
            check(c["command"].startswith((COMMAND+" ","hearthbound-village target ","hearthbound-village start","save-all flush","stop")),
                  "unregistered post-arm native command")
    crash=slot in CRASH_SLOTS
    if crash:
        marker=read_json(out/"crash-marker.json");frames=marker["records"];terminal=marker["snapshot"]
        killed=read_json(out/"process-loss.json")
        check(marker["schema"]=="ownership-native-crash-v1" and marker["world"]==world and marker["slot"]==slot
              and marker["pid"]==bound["pid"] and terminal["state"]=="CRASH_READY","invalid actual crash boundary")
        check(killed["method"]=="pidfd-SIGKILL" and killed["world"]==world and killed["slot"]==slot and killed["pid"]==marker["pid"]
              and killed["crash_marker_sha256"]==sha((out/"crash-marker.json").read_bytes())
              and type(killed["driver_exit_code"]) is int and killed["driver_exit_code"]!=0,"missing actual process-loss attestation")
        inspect_index=next(i for i,c in enumerate(calls) if c["command"].startswith(COMMAND+" inspect "))
        check(not any(c["command"]=="stop" for c in calls[arm_index:inspect_index]),"crash case used graceful stop")
    else:
        raw=read_json(out/"stages/terminal.json");terminal=raw["snapshot"]
        check((COMMAND+" snapshot",raw) in replies and terminal["state"]=="COMPLETE" and terminal["tick"]>=start+400,"no native horizon")
        pages=sorted((out/"records").glob("*.json"));frames=[]
        for i,path in enumerate(pages):
            row=read_json(path)
            check((COMMAND+f" records {i}",row) in replies and row["offset"]==i and row["next"]==i+1 and row["total"]==len(pages)
                  and len(row["records"])==1,"native raw frame pagination")
            frames.extend(row["records"])
    check(frames and [f["sequence"] for f in frames]==list(range(len(frames))),"native frame gap")
    snapshots=[f["snapshot"] for f in frames]+[terminal]
    check(all(s["world"]==world and s["context"]==context and s["startTick"]==start for s in snapshots),"foreign native frame")
    original=out/("before-reopen" if case.restart else "stopped");manifest(original,slot)
    ledger=(original/"crop-ownership-v1/crop-ownership-v1.log").read_bytes()
    parsed=parse_journal(ledger,world,context)
    check(all(line.decode("ascii").split("\t")[6]==case.mode.upper() for line in ledger.splitlines()
              if line.decode("ascii").split("\t")[1]=="EVENT"),"durable event mode differs from plan")
    check(parsed["binding"]["guard"]==EVENT_GUARD,"native ownership does not cover full guard")
    expected_marker="crop-ownership-world-v1\n"+"\n".join((world,"minecraft:overworld",context,parsed["binding"]["guard_digest"]))+"\n"
    check((original/"crop-ownership-v1/crop-ownership-v1.world").read_text()==expected_marker,"journal world sentinel differs")
    lines=ledger.splitlines(keepends=True);prefixes={}
    def prefix(count):
        check(type(count) is int and 1<=count<=len(lines),"witness journal prefix outside retained history")
        if count not in prefixes:prefixes[count]=parse_journal(b"".join(lines[:count]),world,context)
        return prefixes[count]
    for snap in snapshots:
        bridge=snap["bridge"];prior=prefix(bridge["journal_records"])
        check(bridge["journal_digest"]==prior["tail"],"raw frame journal tip differs")
        model_agrees(bridge["ownership"],prior)
    proofs={}
    for i,path in enumerate(sorted((original/"crop-ownership-v1/evidence").glob("*.json")),1):
        raw=path.read_bytes();proof=load(raw);proofs[sha(raw)]=proof
        check(proof["schema"]=="hearthbound.crop-ownership-native.v1" and proof["world"]==world
              and proof["dimension"]=="minecraft:overworld" and proof["evidence_sequence"]==i
              and proof["snapshot_complete"] is True and proof["snapshot_errors"]=={},"native proof identity/gap/incomplete capture")
        prior=prefix(proof["journal_records"]);check(proof["journal_digest"]==prior["tail"],"proof not bound to durable prefix")
        model_agrees(proof["ownership"],prior)
        points=[(p["x"],p["y"],p["z"]) for p in proof["physical"]]
        check(points==sorted(set(points)) and set(EVENT_GUARD)<=set(points),"incomplete full native guard capture")
    def proof_ref(digest_value,serial,stages):
        check(digest_value in proofs,"missing immutable physical proof")
        proof=proofs[digest_value]
        check(proof["stage"] in stages and proof.get("token",{}).get("serial")==serial,"foreign proof stage/token")
        return proof
    for claim in parsed["claims"]:
        serial=claim["serial"];domain=claim["owner"]["domain"]
        if claim["acquisition"]:proof_ref(claim["acquisition"],serial,{domain+"_ACQUIRED"})
        if claim["settlement"]:
            s=claim["settlement"]
            proof_ref(s["physical"],serial,{"EVENT_EFFECT_AFTER" if domain=="EVENT" else "WORKER_SETTLED"})
            custody=proof_ref(s["custody"],serial,{domain+"_SETTLED"})
            proof_ref(s["durable"],serial,{domain+"_SETTLEMENT_CHECKPOINT"})
            if domain=="WORKER":
                actor,=[a for a in custody["actors"] if a["citizen"]==claim["owner"]["principal"]]
                check(not actor["cargo"] and not actor["active"] and claim["owner"]["operation"] not in custody["leases"].values(),"release while native custody remains")
        if claim["release"]:proof_ref(claim["release"],serial,{domain+"_RELEASE_PENDING"})
    for witness in parsed["witnesses"]:
        proof=proof_ref(witness["sha256"],witness["serial"],{"BEFORE_WORKER_WRITE","BEFORE_EVENT_WRITE"})
        check(proof["journal_records"]==witness["sequence"],"write proof did not precede durable intent")
    schedule=parse_scheduler((original/"ownership-scheduler-v1.log").read_bytes(),world,terminal["scheduler"]["run"],start,case.mode,failed_start=slot=="ow-n16-foreign-release")
    native_owner_context(parsed,schedule,terminal,slot,context)
    for receipt in schedule["receipts"]:
        check(receipt["evidence"] in proofs and proofs[receipt["evidence"]]["tick"]==receipt["tick"]
              and proofs[receipt["evidence"]]["stage"]==(("EVENT_FAILED_NO_EFFECT" if slot=="ow-n16-foreign-release" else "EVENT_EFFECT_AFTER") if receipt["index"]==0 else "END_OBSERVED"),"scheduler receipt lacks physical proof")
    mutation_intents=durable_mutations(frames,terminal,parsed,proofs)
    marker_data=saved_checkpoint(original,parsed,schedule,terminal)
    case_checks=case_oracle(slot,frames,terminal,parsed,schedule,start,proofs)
    physical=saved_state(original,terminal,world,readonly_prefix=slot.startswith("ow-n13-"))
    if crash:
        check(sha(ledger)==marker["journalSha256"] and sha((original/"data/hearthbound_crop_ownership_v1.dat").read_bytes())==marker["checkpointSha256"],"stopped crash artifacts differ from parked boundary")
    if case.restart:
        stopped_manifest=manifest(out/"stopped",slot);reopened=read_json(out/"reopened.json");cold=reopened["snapshot"]
        challenge=read_json(out/"restart-challenge.json")
        check((COMMAND+f" inspect {slot} {context}",reopened) in replies and (COMMAND+" challenge-restart",challenge) in replies
              and reopened["pid"]!=bound["pid"] and reopened["state"]=="FENCED" and cold["bridge"]["fenced"] is True,
              "real cold JVM fence/challenge missing")
        ticketed=read_json(out/"cold-tickets.json")
        ready=read_json(out/"cold-process-ready.json");confirmed=read_json(out/"cold-process-confirmed.json")
        process=ready["process"];list_sequence=ready["list_sequence"]
        check(ready["schema"]=="ownership-cold-process-v1" and ready["world"]==confirmed["world"]==world
              and ready["context"]==confirmed["context"]==context and process==confirmed["process"]
              and process["pid"]==reopened["pid"]!=bound["pid"] and process["comm"]=="java"
              and type(process["start_ticks"]) is int and process["start_ticks"]>0
              and process["cwd"].startswith("/") and process["cwd"].endswith("/run")
              and type(list_sequence) is int and arm_index+1<list_sequence<=len(calls)
              and calls[list_sequence-1]["command"]=="list" and calls[list_sequence-1]["response"]==ready["list_response"]
              and "players online" in ready["list_response"].lower()
              and sum(c["command"]=="list" for c in calls[arm_index+1:])==1,"cold pre-ticket JVM readiness identity missing")
        if crash:check(process["cwd"]==killed["validated_java_cwd"],"cold JVM belongs to another fixture directory")
        ticket_calls=[(i,c) for i,c in enumerate(calls) if i>arm_index and c["command"] in cold_ticket_commands(slot)]
        inspect_index=next(i for i,c in enumerate(calls) if c["command"]==COMMAND+f" inspect {slot} {context}")
        check(ticketed["world"]==world and ticketed["context"]==context and len(ticket_calls)==2
              and [c["command"] for _,c in ticket_calls]==cold_ticket_commands(slot)
              and list_sequence-1<ticket_calls[0][0]<ticket_calls[-1][0]<inspect_index
              and ticketed["tickets"]==[dict(command=c["command"],response=c["response"]) for _,c in ticket_calls]
              and all("force load" in c["response"].lower() for _,c in ticket_calls),"cold geometry was not prospectively ticketed")
        check(all(list_sequence-1<i<inspect_index for i,c in enumerate(calls)
                  if i>arm_index and c["command"] in cold_reads),"cold chunk/entity reads outside verified new-JVM readiness interval")
        loaded=read_json(out/"cold-loaded.json")
        check(loaded["world"]==world and loaded["context"]==context and loaded["actor"]==bound["snapshot"]["actors"][0]["uuid"]
              and [r["command"] for r in loaded["observations"]]==cold_reads
              and all("test passed" in row["response"].lower() and any(c["command"]==row["command"] and c["response"]==row["response"]
                       for c in calls[ticket_calls[-1][0]+1:inspect_index]) for row in loaded["observations"]),"incomplete cold observed-chunk/enrolled-actor readiness")
        check(cold["actors"][0]["cargo"]==terminal["actors"][0]["cargo"] and native_nodes(cold)==native_nodes(terminal),"restart changed physical resources")
        finalledger=out/"stopped/crop-ownership-v1/crop-ownership-v1.log"
        if slot=="ow-n18-missing":check(not finalledger.exists(),"missing journal recreated")
        elif slot=="ow-n18-corrupt":check(finalledger.read_bytes()==ledger+b"CORRUPT\n","corrupt prefix rewritten")
        else:check(finalledger.read_bytes()==ledger,"restart appended/replaced ownership history")
        original_files={r["path"]:r for r in read_json(original/"manifest.json")["copied"]
                        if r["path"].startswith("crop-ownership-v1/") and not r["path"].endswith("crop-ownership-v1.log")}
        restored_files={r["path"]:r for r in stopped_manifest["copied"]
                        if r["path"].startswith("crop-ownership-v1/") and not r["path"].endswith("crop-ownership-v1.log")}
        check(restored_files==original_files,"reopen changed durable owner binding or immutable evidence")
        if not slot.endswith("rollback"):
            check((out/"stopped/data/hearthbound_crop_ownership_v1.dat").read_bytes()
                  ==(original/"data/hearthbound_crop_ownership_v1.dat").read_bytes(),"cold reopen rewrote checkpoint")
        if slot.startswith("ow-n18-"):
            fault=read_json(out/"file-fault/operation.json")
            check(fault["operation"]==case.fault and fault["before_sha256"]==sha((out/"file-fault"/("newer-marker.dat" if slot.endswith("rollback") else "original-ledger.log")).read_bytes()),"declared file fault lacks retained original")
            if slot.endswith("rollback"):
                old=(out/"initial-marker.dat").read_bytes()
                check((out/"stopped/data/hearthbound_crop_ownership_v1.dat").read_bytes()==old
                      and nbt(out/"initial-marker.dat")["data"]["revision"]<marker_data["revision"],"rollback did not preserve actual older checkpoint")
                model_agrees(cold["bridge"]["ownership"],parsed,restored=True)
        else:model_agrees(cold["bridge"]["ownership"],parsed,restored=True)
        saved_state(out/"stopped",cold,world)
    return dict(protocol=p["protocol"],source=source,slot=slot,case=case.case_id,world=world,
                native_frames=len(frames),physical_proofs=len(proofs),journal_records=parsed["records"],
                durable_mutation_intents=mutation_intents,
                event_writes=len(terminal["eventWrites"]),scheduler_receipts=len(schedule["receipts"]),
                actual_restart=case.restart,actual_process_loss=crash,**case_checks,**physical)

