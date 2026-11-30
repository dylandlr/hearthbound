"""CF-20 source boundary regressions and private-plan challenge inputs.

These checks conservatively follow repository class-name references from the village
actor roots. They are a lexical architecture guard, not Java dataflow analysis or a
proof of native observation noninterference. Computed file paths, external libraries,
reflection not recognized here and JVM instrumentation remain outside this check.
"""
from dataclasses import replace
from pathlib import Path
import re
import unittest

from event_scenarios import Config, Scenario
from test_event_scheduler_crop_context import fixture, oracle, INPUTS, WORLD


ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "src/main/java"
ACTOR_ROOTS = ("VillageEconomyRuntime", "VillageWorkPolicy")
JAVA_LEXEME = re.compile(
    r'//[^\n]*|/\*.*?\*/|""".*?"""|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
    re.DOTALL,
)
IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
PRIVATE_MARKERS = (
    "HEARTHBOUND_TICK_SLOT", "HEARTHBOUND_CF07_MODE", "cf07-input", "cf07-context",
    "cf07-journal", "scenario-manifest", "crop-fixture-context", "crop-subset",
    "HEARTHBOUND_CROP_OWNERSHIP", "HEARTHBOUND_OWNERSHIP_", "crop-ownership-v1", "ownership-scheduler-v1",
)
# Reviewed C00-03 admission/write/settlement hooks. Only these complete call sites
# cross the private evaluator boundary. Boolean admission is an observable generic
# execution result; this exception does not assert full behavioral noninterference.
OWNERSHIP_SITES = {
    "VillageEconomyRuntime": (
        ('if(!CropOwnershipBridge.workerAllowed(level)||!CropOwnershipProbe.workerTickAllowed(level,v)){stopMotion(v);return true;}', '', 1),
        ('if(!CropOwnershipBridge.acquireWorker(d,level,v,chosen)){settle(d,level,v,false,"","RESOURCE_RESERVED");return;}', '', 1),
        ('CropOwnershipBridge.afterWorkerSettlement(d,level,v,job);', '', 1),
        ('catch(RuntimeException invalid){CropOwnershipBridge.workerFailed(level,v);hold(', 'catch(RuntimeException invalid){hold(', 1),
    ),
    "HaulClaims": (('if (!CropOwnershipBridge.allowNativeClaim(level, source, citizenId)) return false;', '', 1),),
    "MillReservations": (('if (!CropOwnershipBridge.allowNativeClaim(level, pos, citizen)) return false;', '', 1),),
    "VillageInventory": (
        ('CropOwnershipBridge.beforeWorkerMutation(level,actor,source);', '', 1),
        ('CropOwnershipBridge.beforeWorkerMutation(level,actor,destination);', '', 1),
    ),
    "VillageWorkActions": (
        ('if(!CropOwnershipProbe.allowWorkerMutation(level,v,"pickup"))return false;', '', 1),
        ('if(!CropOwnershipProbe.allowWorkerMutation(level,v,"deliver"))return false;', '', 1),
        ('if(!CropOwnershipProbe.allowWorkerMutation(level,v,"crop-remove"))return;', '', 1),
        ('CropOwnershipProbe.afterWorkerMutation(level,v,"pickup");', '', 1),
        ('CropOwnershipBridge.beforeWorkerMutation(level,v,crop,crop.below());', '', 2),
    ),
}


def private_plan_variants():
    """Eight valid, undispatched plans; the public fixture geometry never changes.

    Every onset is after tick 4000. These are operator challenge inputs, not a
    replacement for the enrolled physical intervention or an actor input schema.
    """
    base = fixture()
    seeds = (23001, 23002, 47011, 47013, 58001, 58003, 69001, 69007)
    modes = ("treatment", "sham", "no_event", "treatment", "sham", "no_event", "treatment", "sham")
    for index, (seed, mode) in enumerate(zip(seeds, modes)):
        rule = replace(base.rules[0], rule_id=f"private-canary-rule-{index}",
                       onset_min=4001 + 97 * index, onset_max=4001 + 97 * index,
                       duration_min=20 + index, duration_max=20 + index,
                       severity_min_ppm=125000 + 100000 * index,
                       severity_max_ppm=125000 + 100000 * index,
                       targets_per_event=8 - index % 4)
        yield Scenario(Config(base.scopes, (rule,)), seed, mode, f"private-canary-trial-{index}")


def lexical_parts(source):
    # Java processes Unicode escapes before tokenization, including within comments.
    decoded = re.sub(r"\\u+([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), source)
    literals = []

    def mask(match):
        token = match[0]
        if token.startswith(('"', "'")):
            literals.append(token)
        return " " * len(token)

    return JAVA_LEXEME.sub(mask, decoded), literals


def actor_source(source, name):
    """Remove only existing, separately scoped instrumentation bridges."""
    for exact, replacement, maximum in OWNERSHIP_SITES.get(name, ()):
        # Extra, redirected, aliased or value-returning uses remain private reads.
        if source.count(exact) <= maximum:
            source = source.replace(exact, replacement)
    if name == "PrivateCommunicationTrial":
        # Records hook ordering only; no return value or actor data is passed.
        source = re.sub(r'\bCropTickWitness\s*\.\s*mark\s*\(\s*level\s*,\s*"communication"\s*\)\s*;',
                        "", source)
    if name == "PickupCrashBoundaryProbe":
        # Unrelated pre-existing disposable-world fault injection. Keep property
        # names pinned so this exception cannot be repurposed for a crop plan.
        for constant, value in (("ENABLED", "hearthbound.ci.disposablePickupWorld"),
                                ("PROPERTY", "hearthbound.ci.pickupCrashBoundary")):
            if not re.search(rf'\b{constant}\s*=\s*"{re.escape(value)}"\s*;', source):
                raise ValueError("pickup boundary property changed")
        source = re.sub(r'System\s*\.\s*getProperty\s*\(\s*ENABLED\s*,\s*"false"\s*\)', '"false"', source)
        source = re.sub(r'System\s*\.\s*getProperty\s*\(\s*PROPERTY\s*,\s*""\s*\)', '""', source)
    return source


def private_reads(source, private_names):
    code, literals = lexical_parts(source)
    identifiers = set(IDENTIFIER.findall(code))
    errors = ["private type " + name for name in sorted(identifiers & set(private_names))]
    if re.search(r"\bdev\s*\.\s*hearthbound\s*\.\s*experiment\b", code):
        errors.append("experiment package")
    for name in ("getenv", "getProperty", "getProperties", "forName", "loadClass", "getDeclaredField",
                 "getDeclaredFields", "getDeclaredMethod", "getDeclaredMethods"):
        if name in identifiers:
            errors.append("dynamic input " + name)
    for literal in literals:
        if any(marker in literal for marker in PRIVATE_MARKERS):
            errors.append("private literal " + literal)
    return errors


def actor_closure(sources, private_names):
    pending = list(ACTOR_ROOTS)
    visited, failures = set(), []
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        source = actor_source(sources[name], name)
        failures.extend(f"{name}: {error}" for error in private_reads(source, private_names))
        code, _ = lexical_parts(source)
        pending.extend((set(IDENTIFIER.findall(code)) & sources.keys()) - visited - set(private_names))
    return visited, failures


def adapter_actor_references(source, actor_names, allow_preflight=False):
    if allow_preflight:
        # Any other use, including a returned Data object or a method reference,
        # remains visible to the lexical test.
        source = re.sub(r'\bVillageEconomyRuntime\s*\.\s*inspectCropFixture\s*\(\s*level\s*,\s*guard\s*\)',
                        "ADMITTED", source)
    code, _ = lexical_parts(source)
    return sorted(set(IDENTIFIER.findall(code)) & set(actor_names))


def custody_bridge_body(source):
    code, _ = lexical_parts(source)
    declaration = re.search(r"\bstatic\s+String\s+inspectCropFixture\s*\([^)]*\)\s*\{", code)
    if declaration is None:
        raise ValueError("missing custody inspection bridge")
    start = declaration.end()
    depth = 1
    for index in range(start, len(code)):
        depth += (code[index] == "{") - (code[index] == "}")
        if depth == 0:
            return code[start:index]
    raise ValueError("unclosed custody inspection bridge")


def custody_mutations(code):
    # The exception may inspect ownership, but must not access actor knowledge,
    # policy state or communication records, or introduce ordinary mutation APIs.
    banned = {"books", "policies", "sent", "cooldowns", "records", "setDirty", "clear", "put",
              "putString", "putBoolean", "putInt", "putLong", "putDouble", "add", "addAll", "remove",
              "removeIf", "merge", "compute", "computeIfAbsent", "replace", "replaceAll", "set"}
    errors = sorted(set(IDENTIFIER.findall(code)) & banned)
    if re.search(r"\.[A-Za-z_$][A-Za-z0-9_$]*\s*(?:=(?!=)|[+*/%-]=|\+\+|--)", code):
        errors.append("field assignment")
    return errors


class CropActorBoundaryTests(unittest.TestCase):
    def test_ownership_exception_is_exact_and_scoped_to_reviewed_call_sites(self):
        private = {"CropOwnershipBridge", "CropOwnershipProbe"}
        for name, sites in OWNERSHIP_SITES.items():
            for exact, _, maximum in sites:
                with self.subTest(name=name, site=exact):
                    self.assertFalse(private_reads(actor_source(exact, name), private))
                    for injected in (exact.replace("level", "plan"), exact + exact * maximum,
                                     exact + " var secret = CropOwnershipBridge.current(level).snapshotJson();"):
                        self.assertTrue(private_reads(actor_source(injected, name), private))
                    self.assertTrue(private_reads(actor_source(exact, "VillageWorkPolicy"), private))

    def test_reachable_actor_sources_exclude_private_crop_inputs(self):
        paths = list(JAVA.rglob("*.java"))
        self.assertEqual(len(paths), len({path.stem for path in paths}), "ambiguous repository class name")
        sources = {path.stem: path.read_text(encoding="utf-8") for path in paths}
        private = {path.stem for path in paths if "experiment" in path.parts or path.stem.startswith("Crop")}
        visited, failures = actor_closure(sources, private)
        self.assertTrue({"VillageWorkActions", "VillageInventory", "VillageWorkPolicy",
                         "CitizenKnowledgeExchange", "PrivateCommunicationTrial"} <= visited)
        self.assertEqual(failures, [], "\n".join(failures))

    def test_private_read_detector_rejects_injected_paths(self):
        snippets = (
            "import dev.hearthbound.experiment.*;",
            "import static dev.hearthbound.experiment.EventScenarios.fromManifest;",
            "Object p = dev.hearthbound.world.CropTickWitness.class;",
            "var plan = CropPublicationProbe /* gap */ .inspectTickSlot(level, path, slot);",
            r"Object plan = Event\u0053cenarios.class;",
            'String slot = System.getenv("HEARTHBOUND_" + "TICK_SLOT");',
            'var plan = Class.forName("dev.hearthbound.experiment." + name);',
            'var bytes = Files.readAllBytes(root.resolve("cf07-input/manifest"));',
            'var bytes = Files.readAllBytes(root.resolve("crop-ownership-v1/crop-ownership-v1.log"));',
        )
        for source in snippets:
            with self.subTest(source=source):
                self.assertTrue(private_reads(source, {"EventScenarios", "CropTickWitness", "CropPublicationProbe"}))
        self.assertEqual(private_reads('/* EventScenarios */ String note="EventScenarios"; int CropBlock=0;',
                                       {"EventScenarios"}), [])

    def test_bridge_exception_cannot_return_or_redirect_private_data(self):
        benign = 'CropTickWitness.mark(level, "communication");'
        private = {"CropTickWitness", "CropPublicationProbe"}
        self.assertEqual(private_reads(actor_source(benign, "PrivateCommunicationTrial"), private), [])
        for changed in (benign.replace("mark", "snapshot"), benign.replace('"communication"', "plan"),
                        "Object value = CropTickWitness;", benign + " CropPublicationProbe.read();"):
            self.assertTrue(private_reads(actor_source(changed, "PrivateCommunicationTrial"), private))

    def test_transitive_dependency_injection_is_rejected(self):
        sources = {"VillageEconomyRuntime": "class VillageEconomyRuntime { Helper x; }",
                   "VillageWorkPolicy": "class VillageWorkPolicy {}",
                   "Helper": "class Helper { var value = EventScenarios.fromManifest(bytes); }"}
        visited, errors = actor_closure(sources, {"EventScenarios"})
        self.assertIn("Helper", visited)
        self.assertTrue(any(error.startswith("Helper: private type") for error in errors))

    def test_physical_adapter_has_no_actor_model_access(self):
        actor_names = {"VillageEconomyRuntime", "VillageWorkPolicy", "VillageWorkActions", "VillageInventory",
                       "CitizenKnowledgeExchange", "CitizenSourceKnowledge", "CitizenDecisionHistory",
                       "CitizenCommunicationRecords", "PrivateCommunicationPolicy", "PrivateCommunicationTrial"}
        for name in ("CropTreatment", "CropTickWitness", "CropGuardWitness", "CropWitnessStore", "CropPreflight"):
            source = (JAVA / "dev/hearthbound/world" / (name + ".java")).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertEqual(adapter_actor_references(source, actor_names, name == "CropPreflight"), [])
        for source in ("VillageEconomyRuntime.data(level).books.clear();",
                       "VillageEconomyRuntime.data(level).policies.clear();",
                       "VillageEconomyRuntime::inspectCropFixture", "new VillageWorkPolicy(id);",
                       "CitizenKnowledgeExchange.broadcast(message);"):
            with self.subTest(source=source):
                self.assertTrue(adapter_actor_references(source, actor_names, True))
        self.assertEqual(adapter_actor_references("return VillageEconomyRuntime.inspectCropFixture(level, guard);",
                                                 actor_names, True), [])

    def test_custody_bridge_does_not_modify_actor_state(self):
        source = (JAVA / "dev/hearthbound/world/VillageEconomyRuntime.java").read_text(encoding="utf-8")
        body = custody_bridge_body(source)
        self.assertEqual(custody_mutations(body), [])
        for injection in ("existing.books.clear();", "existing.policies.remove(id);",
                          "existing.enabled = false;", "existing.sent.put(id, messages);",
                          "existing.setDirty();"):
            with self.subTest(injection=injection):
                self.assertTrue(custody_mutations(body + injection))

    def test_challenge_plans_are_valid_future_and_nonvacuous(self):
        plans = list(private_plan_variants())
        self.assertEqual(len(plans), 8)
        self.assertEqual(len({plan.manifest for plan in plans}), 8)
        self.assertEqual({plan.mode for plan in plans}, {"treatment", "sham", "no_event"})
        public = fixture().scopes
        for plan in plans:
            with self.subTest(trial=plan.trial_id):
                self.assertEqual(Scenario.from_manifest(plan.manifest).manifest, plan.manifest)
                self.assertEqual(plan.config.scopes, public)
                self.assertGreater(plan.choices[0].onset, 4000)
                self.assertTrue(plan.trial_id.startswith("private-canary-"))
        for values in ([p.seed for p in plans], [p.choices[0].onset for p in plans],
                       [p.choices[0].duration for p in plans], [p.choices[0].intended_ppm for p in plans],
                       [p.choices[0].pair_id for p in plans], [p.journal_run_id for p in plans],
                       [p.choices[0].target_digest for p in plans], [p.choices[0].rule_id for p in plans]):
            self.assertGreater(len(set(values)), 1)
        subsets = [tuple(oracle(plan, WORLD, INPUTS)[1]) for plan in plans]
        self.assertGreater(len(set(subsets)), 1, "crop ranking/selection challenge was vacuous")


if __name__ == "__main__":
    unittest.main()
