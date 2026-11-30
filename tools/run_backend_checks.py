"""Run every backend regression suite in separate fixture scopes using this environment."""
import argparse
import json
from pathlib import Path
import os
import subprocess
import sys
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.validation_runtime import runtime_environment


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'.local/backend-checks')
    args=parser.parse_args()
    try:
        # Atomic directory reservation rejects old, empty, file and concurrent outputs.
        # Reserve before starting a child or writing any result file.
        args.output.mkdir(parents=True,exist_ok=False)
    except FileExistsError:
        parser.error('Output path already exists; choose a new directory to preserve earlier results')
    env={k:v for k,v in os.environ.items() if not k.startswith(('DUOLINK_','AWS_','VITE_')) and k not in {'PYTHONPATH','PYTHONHOME','GOOGLE_APPLICATION_CREDENTIALS'}}
    env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',AWS_EC2_METADATA_DISABLED='true')
    results=[]
    run=args.output.resolve()/'r'/uuid4().hex[:8]
    for name,command in [('scenarios',['-m','app.services.scenario_loader'])]+[(folder,['-m','pytest','-q','-p','no:cacheprovider',folder,'--junitxml='+str((args.output/(folder+'.xml')).resolve())]) for folder in ['tests_game','tests_media','tests_integration','tests_product']]:
        child_root=run/{'scenarios':'s','tests_game':'g','tests_media':'m','tests_integration':'i','tests_product':'p'}[name]
        child_env=runtime_environment(child_root,env)
        (child_root/'temp').mkdir(exist_ok=True)
        child_env['TEMP']=child_env['TMP']=str(child_root/'temp')
        if name != 'scenarios':
            command += ['--basetemp='+str(child_root/'t')]
        result=subprocess.run([sys.executable,*command],cwd=ROOT/'backend',env=child_env,capture_output=True,text=True,encoding='utf-8',errors='replace')
        (args.output/(name+'.txt')).write_text(result.stdout+result.stderr,encoding='utf-8')
        results.append({'suite':name,'exit_code':result.returncode,'runtime':str(child_root)})
        print(name+': '+str(result.returncode),flush=True)
    (args.output/'summary.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    return 1 if any(x['exit_code'] for x in results) else 0


if __name__=='__main__':raise SystemExit(main())