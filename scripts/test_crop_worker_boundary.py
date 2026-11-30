"""Conservative source guards for the standalone ordinary-worker prerequisite.

These tests freeze the production baseline apart from exact reviewed ownership
bridge hooks, and inspect the standalone worker
observer's same-class callback closure plus the runner's explicit command sites.
They are lexical/AST architecture regressions, not Java type/dataflow analysis,
native evidence, or proof that dependencies have no side effects. New APIs require
review rather than silently joining a permissive list. The protocol deliberately
does not arm a crop scheduler in an enrolled-worker world.
"""
import ast
import hashlib
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "src/main/java/dev/hearthbound/world"
BASELINE = "b98518175eba2aa2ac99d9f589b6e215ffb2ccf5"
# Git blob IDs independently read at BASELINE. Normalize only checkout newlines;
# changing even an unrelated part requires explicitly reviewing this freeze.
UNCHANGED = {
    "SableController": "87794186c5e5b4e2f2f73fd4940fc4ee4ef71f85",
    "VillageEconomyRuntime": "00400e78f2e21658c8497be9888be8d61f2149c0",
    "CropPreflight": "3754fd6ffef820156212baa82622a4931e0b4480",
    "CropTreatment": "132256195f9eaf8afaec3017405236d00967cacd",
}
# C00-03 native ownership protocol permits only these exact integration edits.
# Reverse them before comparing the complete production file to its old blob;
# any additional policy, sensing, learning, or motor edit still fails the freeze.
OWNERSHIP_HOOKS = {
    "SableController": [
        ("        if (CropOwnershipBridge.fenceForeignController(level, villager)) return;\n", ""),
    ],
    "VillageEconomyRuntime": [
        ("        CropOwnershipBridge.afterWorkerSettlement(d,level,v,job);\n", ""),
        ("        if(!CropOwnershipBridge.workerAllowed(level)||!CropOwnershipProbe.workerTickAllowed(level,v)){stopMotion(v);return true;}\n", ""),
        ("if(!CropOwnershipBridge.acquireWorker(d,level,v,chosen)){settle(d,level,v,false,\"\",\"RESOURCE_RESERVED\");return;}\n        locks.forEach", "locks.forEach"),
        ("return;}\n        locks.forEach(k->d.leases.put(k,id));d.setDirty();", "return;}locks.forEach(k->d.leases.put(k,id));d.setDirty();"),
        ("catch(RuntimeException invalid){CropOwnershipBridge.workerFailed(level,v);hold(d,level,v,", "catch(RuntimeException invalid){hold(d,level,v,"),
    ],
}


def reviewed_production_baseline(name, source):
    for replacement, original in OWNERSHIP_HOOKS.get(name, []):
        if source.count(replacement) != 1:
            raise ValueError("reviewed ownership hook changed: " + name + ": " + replacement)
        source = source.replace(replacement, original)
    return source

JAVA_MASK = re.compile(r'//[^\n]*|/\*.*?\*/|""".*?"""|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S)
DECLARATION = re.compile(
    r"\b(?:public|private|protected)\s+(?:static\s+)?"
    r"[\w.<>?\[\],]+\s+(?P<name>\w+)\s*\((?P<args>[^()]*)\)\s*\{"
)
CALL = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(")
ASSIGN = re.compile(r"(?P<target>\b\w+(?:\s*\.\s*\w+)*)\s*(?:\+\+|--|[+*/%\-]?=(?!=))")
READ_CALLS = {
    "getEntity", "getGameTime", "getServer", "isSameThread", "level", "isAlive", "getUUID",
    "peek", "equals", "size", "contains", "controls", "getPersistentData", "getBoolean",
    "active", "at", "isEmpty", "containsKey", "memory", "getString", "getDouble", "getLong",
    "snapshot", "stream", "allMatch", "kind", "toString", "dimension", "location", "toJsonTree",
    "getOrDefault", "entrySet", "sorted", "comparingByKey", "forEach", "getKey", "getValue",
    "get", "observed", "of", "getX", "getY", "getZ", "distance", "getChunkSource", "getChunkNow",
    "crops", "getBlockState", "getBlock", "hasProperty", "is", "isMaxAge", "isNoAi", "isNoGravity",
    "cargoContents", "subList", "fact", "tick", "getBytes",
}
CONTROL = {"if", "for", "while", "switch", "catch", "synchronized"}
CONSTRUCTORS = {"JsonObject", "JsonArray", "IllegalStateException"}
OWN_FIELDS = {"openTick", "openActorTick", "state", "reason", "recordCursor"}


def java_code(source):
    decoded = re.sub(r"\\u+([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), source)
    return JAVA_MASK.sub(lambda m: " " * len(m[0]), decoded)


def methods(source):
    code = java_code(source)
    found = {}
    for match in DECLARATION.finditer(code):
        depth = 1
        end = match.end()
        while end < len(code) and depth:
            depth += (code[end] == "{") - (code[end] == "}")
            end += 1
        if depth:
            raise ValueError("unclosed method " + match["name"])
        if match["name"] in found:
            raise ValueError("overloaded method requires explicit review: " + match["name"])
        found[match["name"]] = (code[match.end():end - 1], match["args"])
    return found


def observer_errors(source):
    """Follow local helper names; reject unknown calls and non-observer writes.

    Receiver types are not inferred. Fresh JSON locals and the probe-owned frame
    list have narrow mutation exceptions, while production aliases cannot use
    those exceptions. Method references are refused in the observer closure.
    """
    entries = methods(source)
    roots = {name for name, (_, args) in entries.items() if "LivingTickEvent" in args}
    errors = []
    if roots != {"before", "after", "eligible"}:
        errors.append("unexpected LivingTick methods " + repr(sorted(roots)))
    for name, priority in (("before", "HIGHEST"), ("after", "LOWEST")):
        pattern = (r"@SubscribeEvent\s*\(\s*priority\s*=\s*EventPriority\." + priority
                   + r"\s*\)\s*public\s+static\s+void\s+" + name + r"\s*\(")
        if not re.search(pattern, java_code(source)):
            errors.append("missing ordered event annotation " + name)
    visited, pending = set(), ["before", "after"]
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        if name not in entries:
            errors.append("missing method " + name)
            continue
        body = entries[name][0]
        calls = set(CALL.findall(body))
        local = calls & entries.keys()
        pending.extend(local - visited)
        for call in sorted(calls - local - READ_CALLS - CONTROL - CONSTRUCTORS - {"add", "addProperty"}):
            errors.append(name + ": unreviewed call " + call)
        # tick() here is solely the fact-record accessor. In particular neither a
        # qualified runtime tick nor a captured/method-reference tick is accepted.
        without_fact_tick = re.sub(r"\.fact\s*\(\s*\)\s*\.tick\s*\(\s*\)", "", body)
        if re.search(r"\btick\s*\(", without_fact_tick):
            errors.append(name + ": production tick invocation")
        if "::" in body:
            errors.append(name + ": method reference requires review")
        fresh_declarations = re.findall(r"\b(?:var|JsonObject|JsonArray)\s+(\w+)\s*=\s*new\s+Json(?:Object|Array)\s*\(", body)
        fresh_declarations.extend(re.findall(r"\b(?:var|JsonObject)\s+(\w+)\s*=\s*position\s*\(", body))
        fresh_json = set(fresh_declarations)
        assignments = [re.sub(r"\s+", "", m["target"]) for m in ASSIGN.finditer(body)]
        for target in assignments:
            if "." in target and target not in {"trial." + field for field in OWN_FIELDS}:
                errors.append(name + ": non-probe field write " + target)
            elif target in {"actor", "data", "level", "world", "trial", "ticketX", "ticketZ"}:
                errors.append(name + ": protected reference write " + target)
        for variable in fresh_json:
            if assignments.count(variable) != fresh_declarations.count(variable):
                errors.append(name + ": JSON local rebound " + variable)
        matched_mutations = 0
        for match in re.finditer(r"(?P<receiver>\b\w+(?:\s*\.\s*\w+)*)\s*\.\s*(?P<call>add|addProperty)\s*\(", body):
            matched_mutations += 1
            receiver = re.sub(r"\s+", "", match["receiver"])
            if receiver not in fresh_json and not (receiver == "frames" and match["call"] == "add"):
                errors.append(name + ": mutation of non-owned receiver " + receiver)
        if matched_mutations != len(re.findall(r"\b(?:add|addProperty)\s*\(", body)):
            errors.append(name + ": compound mutation receiver requires review")
        # Reading native blocks via a level can load a chunk. Only the explicit
        # nonloading getChunkNow local is allowed as a block-read receiver.
        for match in re.finditer(r"(\w+)\s*\.\s*getBlockState\s*\(", body):
            if match[1] != "chunk" or not re.search(r"\bchunk\s*=\s*level\.getChunkSource\(\)\.getChunkNow\(", body):
                errors.append(name + ": block read without nonloading chunk local")
        if re.search(r"\bVillageEconomyRuntime\s*\.\s*(?:data|book|known)\s*\(", body):
            errors.append(name + ": allocating production accessor")
        if name == "position" and (re.findall(r"\breturn\s+([^;]+);", body) != ["row"] or "row" not in fresh_json):
            errors.append("position must return its fresh JSON object")
    return visited, errors


def probe_setup_errors(source):
    """Ticket writes stay in explicit setup helpers, never another event hook."""
    entries, code = methods(source), java_code(source)
    errors = []
    handlers = re.findall(r"@SubscribeEvent\s*(?:\([^)]*\))?\s*public\s+static\s+void\s+(\w+)\s*\(", code)
    if sorted(handlers) != ["after", "before", "stopped"] or code.count("@SubscribeEvent") != 3:
        errors.append("unreviewed event subscription")
    if "stopped" not in entries or re.sub(r"\s+", "", entries["stopped"][0]) != "trial=null;":
        errors.append("server stop must only clear probe reference")
    ticket_calls = 0
    for name, (body, _) in entries.items():
        calls = CALL.findall(body)
        if "forceChunk" in calls:
            ticket_calls += calls.count("forceChunk")
            if name not in {"reticket", "releaseTicket"}:
                errors.append("ticket mutation outside explicit setup helper: " + name)
        if {"reticket", "releaseTicket"} & set(calls) and name != "execute":
            errors.append("ticket setup callable outside command dispatcher: " + name)
    if ticket_calls != len(re.findall(r"\bforceChunk\s*\(", code)) or ticket_calls != 3:
        errors.append("unreviewed ticket mutation site")
    if re.search(r"\b(?:forceChunk|reticket|releaseTicket)\s*::|::\s*(?:forceChunk|reticket|releaseTicket)\b", code):
        errors.append("ticket method reference")
    # The only world-affecting operation implemented by this probe is its scoped
    # ticket command. Physical changes and enrollment belong to runner commands.
    prohibited = {"sense", "exchange", "menu", "choose", "learn", "setDirty", "setBlock", "setBlockAndUpdate",
                  "removeBlock", "destroyBlock", "getChunk", "setPos", "moveTo", "teleportTo", "setNoAi",
                  "setNoGravity", "putBoolean", "putString", "putLong", "putDouble", "putInt"}
    errors.extend("probe invokes production mutation: " + call for call in sorted(set(CALL.findall(code)) & prohibited))
    for match in ASSIGN.finditer(code):
        target = re.sub(r"\s+", "", match["target"])
        if re.match(r"(?:(?:this|trial)\.)?(?:data|actor|level)\.", target):
            errors.append("probe writes production field: " + target)
    return errors


def command_shape(node):
    """Render literal command parts; computed pieces remain visible holes."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return command_shape(node.left) + command_shape(node.right)
    if isinstance(node, ast.JoinedStr):
        return "".join(command_shape(value) if isinstance(value, ast.Constant) else "{?}" for value in node.values)
    return "{?}"


def runner_errors(source):
    tree = ast.parse(source)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}

    def containing_function(node):
        while node in parents:
            node = parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return node.name
        return None

    errors, commands = [], []
    allowed_native = {"gamerule", "time", "forceload", "fill", "setblock", "execute", "tag", "data", "attribute", "tp", "save-all", "stop"}
    worker_ops = {"bind", "snapshot", "status", "reticket", "frames", "stop"}
    village_ops = {"district", "target", "policy", "enroll", "start", "stop"}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        call = node.func
        if isinstance(call, ast.Name) and call.id in {"village", "probe", "native"}:
            if len(node.args) < 2:
                errors.append("missing explicit command")
                continue
            text = command_shape(node.args[1])
            op = text.split()[0] if text.split() else ""
            allowed = village_ops if call.id == "village" else worker_ops if call.id == "probe" else set()
            commands.append((call.id, text))
            if op not in allowed:
                errors.append(call.id + ": forbidden or dynamic command " + text)
            if call.id == "village" and op in {"target", "policy"} and text not in {"target 0", "policy authored"}:
                errors.append("worker selection contract changed: " + text)
        if isinstance(call, ast.Attribute) and call.attr in {"run", "require"}:
            if (call.attr == "run" and isinstance(call.value, ast.Call) and isinstance(call.value.func, ast.Name)
                    and call.value.func.id == "super" and containing_function(node) == "run"):
                continue  # Transparent RecordedRcon forwarding; callers are checked below.
            text = command_shape(node.args[0]) if node.args else ""
            commands.append(("rcon", text))
            op = text.split()[0] if text.split() else ""
            if op not in allowed_native | {"hb-crop-worker", "hearthbound-village"}:
                errors.append("forbidden or dynamic RCON head: " + text)
            if op in {"hb-crop-worker", "hearthbound-village"}:
                helper = "probe" if op == "hb-crop-worker" else "village"
                allowed = worker_ops if helper == "probe" else village_ops
                suffix = text[len(op):].strip()
                if suffix == "{?}" and containing_function(node) == helper:
                    pass  # Each call to this narrowly named wrapper is checked.
                elif not suffix.split() or suffix.split()[0] not in allowed:
                    errors.append("forbidden direct " + helper + " command: " + text)
                elif helper == "village" and suffix.split()[0] in {"target", "policy"} and suffix not in {"target 0", "policy authored"}:
                    errors.append("direct worker selection contract changed: " + text)
            # Command nesting must not hide a crop adapter dispatch. This also
            # catches split constant strings and formatted private command names.
            if re.search(r"\b(?:hb-crop(?:-actor)?|hb-cf07)\b", text) and not text.startswith("hb-crop-worker "):
                errors.append("crop experiment command: " + text)
        if isinstance(call, ast.Name) and call.id == "server":
            if len(node.args) < 3 or command_shape(node.args[2]) != "inspect":
                errors.append("server must use inspection mode without CF07 commands")
    required = {("village", "district 2043 64 -9"), ("village", "target 0"),
                ("village", "policy authored"), ("village", "start"), ("village", "stop")}
    for item in sorted(required - set(commands)):
        errors.append("missing ordinary production command " + repr(item))
    if not any(kind == "village" and text.startswith("enroll ") for kind, text in commands):
        errors.append("missing normal village enrollment")
    return errors


class CropWorkerBoundaryTests(unittest.TestCase):
    def test_production_tick_runtime_and_custody_stay_at_reviewed_baseline(self):
        for name, expected in UNCHANGED.items():
            with self.subTest(name=name):
                payload = reviewed_production_baseline(name, (JAVA / (name + ".java")).read_text(encoding="utf-8")).encode()
                oid = hashlib.sha1(b"blob " + str(len(payload)).encode() + b"\0" + payload).hexdigest()
                self.assertEqual(oid, expected, "production/custody delta requires a separately reviewed protocol: " + BASELINE)

    def test_callback_closure_is_observation_only(self):
        source = (JAVA / "CropWorkerProbe.java").read_text(encoding="utf-8")
        visited, errors = observer_errors(source)
        self.assertTrue({"before", "after", "eligible", "capture", "checkWorker", "snapshot", "position", "valid"} <= visited)
        self.assertTrue({"reticket", "releaseTicket", "execute", "register"}.isdisjoint(visited))
        self.assertEqual(errors, [], "\n".join(errors))

    def test_ticket_writes_are_only_explicit_setup_commands(self):
        source = (JAVA / "CropWorkerProbe.java").read_text(encoding="utf-8")
        self.assertEqual(probe_setup_errors(source), [])
        for changed in (
            source.replace("trial = null;", "trial.releaseTicket(); trial = null;"),
            source.replace("private void capture(String phase) {", "private void capture(String phase) { ForgeChunkManager.forceChunk(level, owner, id, 128, 0, true, true);"),
            source.replace("private void checkWorker() {", "@SubscribeEvent public static void hidden(LevelTickEvent event) { trial.reticket(); }\nprivate void checkWorker() {"),
            source.replace("trial.reticket();", "trial.data.enabled = false; trial.reticket();"),
            source.replace("trial.reticket();", "actor.setPos(0, 64, 0); trial.reticket();"),
        ):
            self.assertNotEqual(changed, source)
            self.assertTrue(probe_setup_errors(changed))

    def test_observer_rejects_direct_aliased_and_transitive_effects(self):
        source = (JAVA / "CropWorkerProbe.java").read_text(encoding="utf-8")
        injections = (
            "VillageEconomyRuntime.tick(level, actor);", "VillageEconomyRuntime.sense(data, level, actor);",
            "VillageEconomyRuntime.exchange(data, level, actor);", "VillageEconomyRuntime.menu(data, actor);",
            "data.policies.get(actor.getUUID()).choose(menu);", "policy.learn(outcome);",
            "actor.setPos(0, 64, 0);", "level.setBlock(pos, state, 3);", "level.getChunk(128, 0);",
            "data.records.clear();", "data.records.add(row);", "var alias=data.records; alias.add(row);",
            "data.enabled=false;", "actor.tickCount++;", "memory.putBoolean(\"active\", false);",
            "trial.reticket();", "trial.releaseTicket();", "OtherObserver.inspect(data);",
            "var op=VillageEconomyRuntime::sense;", "VillageEconomyRuntime.book(data, actor.getUUID());",
            r"VillageEconomyRuntime.s\u0065nse(data, level, actor);",
        )
        for injection in injections:
            with self.subTest(injection=injection):
                # Put the mutation directly in the transitive observation helper,
                # not only in a command path with an identically named call.
                changed = source.replace("private void capture(String phase) {", "private void capture(String phase) {\n" + injection)
                self.assertTrue(observer_errors(changed)[1])
        changed = source.replace("private void capture(String phase) {", "private void hidden() { data.records.clear(); }\nprivate void capture(String phase) { hidden();")
        visited, failures = observer_errors(changed)
        self.assertIn("hidden", visited)
        self.assertTrue(failures)

    def test_observer_rejects_aliasing_and_loading_block_reads(self):
        source = (JAVA / "CropWorkerProbe.java").read_text(encoding="utf-8")
        for old, new in (
            ("var row = new JsonObject();", "var row = data.records.get(0);"),
            ("var block = chunk.getBlockState(pos);", "var block = level.getBlockState(pos);"),
            ("EventPriority.HIGHEST", "EventPriority.NORMAL"),
            ("trial.capture(\"before\");", "trial.capture(\"before\"); trial.actor.tickCount = 0;"),
            ("return row;", "return data.records.get(0);"),
            ("frames.add(row);", "data.records.get(0).addProperty(\"changed\", true);"),
        ):
            with self.subTest(new=new):
                changed = source.replace(old, new)
                self.assertNotEqual(changed, source)
                self.assertTrue(observer_errors(changed)[1])

    def test_runner_uses_standard_worker_commands_without_crop_dispatch(self):
        source = (ROOT / "scripts/run_crop_worker_probe.py").read_text(encoding="utf-8")
        self.assertEqual(runner_errors(source), [])

    def test_runner_rejects_private_dispatch_and_policy_changes(self):
        source = (ROOT / "scripts/run_crop_worker_probe.py").read_text(encoding="utf-8")
        for statement in (
            'r.run("hb-crop arm slot")', 'r.run("hb-" + "crop publish slot")',
            'r.run("execute as @s run hb-crop-actor sense")', 'native(r,"publish", "ok")',
            'probe(r,"sense")', 'r.run(command)', 'village(r,"policy adaptive")',
            'village(r,"target 12")', 'server(out,"worker","run",password)',
            'client.run("hb-crop arm slot")', 'r.run("hb-crop-worker sense")',
            'r.run("hearthbound-village policy adaptive")', 'native(r,"identity", "ok")',
        ):
            with self.subTest(statement=statement):
                self.assertTrue(runner_errors(source + "\n" + statement + "\n"))
        self.assertTrue(runner_errors(source.replace('village(r,"enroll " + ACTOR)', 'pass')))
        self.assertTrue(runner_errors(source.replace('village(r,"start")', 'pass')))


if __name__ == "__main__":
    unittest.main()
