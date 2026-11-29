import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile
from tempfile import TemporaryDirectory
if len(sys.argv) != 3:
    raise SystemExit("usage: python challenges.py SOURCE_CHECKOUT SIX_WORLD_ZIP")
sys.path.insert(0,str((Path(sys.argv[1])/'scripts').resolve()))
from run_crop_harvest import replay_world
from crop_treatment_evidence import verify
from event_scenarios import Scenario

def rejected(label, action):
    try:action()
    except (ValueError,AssertionError,RuntimeError) as err:
        return dict(case=label,error=str(err))
    raise AssertionError('mutation passed: '+label)

def run(archive,source):
    with TemporaryDirectory() as td,ZipFile(archive) as z:
        z.extractall(td)
        out=Path(td)/'harvest-evidence'/'physical-23001-harvest-treatment'
        slot=out.name
        sc=Scenario.from_manifest((out/'manifests'/slot).read_bytes())
        world,*_,context=(out/'binding').read_text().splitlines()
        raw=json.loads((out/'receiver/11.json').read_bytes())
        def change(label,update):
            edited=json.loads(json.dumps(raw));update(edited)
            return rejected(label,lambda:verify(json.dumps(edited).encode(),11,raw['previous'],slot,sc,world,context))
        def add_wheat(frame):
            k=next(i for i,e in enumerate(frame['guard']['entities']) if e['item']=='minecraft:wheat')
            frame['guard']['entities'][k]['count']+=1
            fields=frame['items'][k].split(',');fields[2]=str(int(fields[2])+1);frame['items'][k]=','.join(fields)
        checks=[change('add one wheat to both material observations',add_wheat),
                change('foreign world identity',lambda f:f.update(world='00000000-0000-4000-8000-000000000009')),
                change('move an item through the enclosure',lambda f:f['guard']['entities'][0].update(x=7.25))]
        file=out/'observe-runtime/resources.json'
        original=file.read_bytes()
        runtime=json.loads(original)
        for jar in runtime['build']['jars']:
            if jar[0].startswith('forge-') and '_mapped_' in jar[0]:jar[1]='0'*64
        file.write_text(json.dumps(runtime))
        checks.append(rejected('replace observation JVM mapped JAR digest',lambda:replay_world(out,slot,source)))
        file.write_bytes(original)
        replay_world(out,slot,source)
        print(json.dumps(checks,indent=2))

if __name__=='__main__':
    archive=Path(sys.argv[2])
    if hashlib.sha256(archive.read_bytes()).hexdigest() != '2a3cd232115af8ec37be0202583ec1f4246bb17a59e8e8ebe8eef6a5d25be82a':
        raise ValueError('wrong source artifact')
    run(archive,'9fa541ddebece6d0659e0baee062a00dd9dc419e')
