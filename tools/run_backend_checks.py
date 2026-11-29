"""Run every backend regression suite in separate fixture scopes using this environment."""
import argparse
import json
from pathlib import Path
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'.local/backend-checks')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    env={k:v for k,v in os.environ.items() if not k.startswith(('DUOLINK_','AWS_','VITE_')) and k not in {'PYTHONPATH','PYTHONHOME','GOOGLE_APPLICATION_CREDENTIALS'}}
    env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',AWS_EC2_METADATA_DISABLED='true')
    results=[]
    for name,command in [('scenarios',['-m','app.services.scenario_loader'])]+[(folder,['-m','pytest','-q','-p','no:cacheprovider',folder,'--junitxml='+str((args.output/(folder+'.xml')).resolve())]) for folder in ['tests_game','tests_media','tests_integration','tests_product']]:
        result=subprocess.run([sys.executable,*command],cwd=ROOT/'backend',env=env,capture_output=True,text=True,encoding='utf-8',errors='replace')
        (args.output/(name+'.txt')).write_text(result.stdout+result.stderr,encoding='utf-8')
        results.append({'suite':name,'exit_code':result.returncode})
        print(name+': '+str(result.returncode),flush=True)
    (args.output/'summary.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    return 1 if any(x['exit_code'] for x in results) else 0


if __name__=='__main__':raise SystemExit(main())