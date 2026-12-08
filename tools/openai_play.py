"""Foreground local play supervisor. Startup performs no paid API/model call."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / 'backend'))
from app.services.openai_provider import OpenAIProvider, OPENAI_ENV


def check_port(port):
    if not 1 <= port <= 65535:
        raise ValueError('Port outside 1..65535')
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', port))


def wait_ready(url, process):
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError('Server exited before readiness; inspect its runtime log')
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(.2)
    raise RuntimeError('Server readiness timeout; inspect its runtime log')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--node', type=Path, required=True)
    parser.add_argument('--dependencies', type=Path, required=True)
    parser.add_argument('--model', default='gpt-6.1-terra')
    parser.add_argument('--reasoning-effort', default='low')
    parser.add_argument('--backend-port', type=int, default=8000)
    parser.add_argument('--frontend-port', type=int, default=5173)
    parser.add_argument('--debug-turns', action='store_true')
    args = parser.parse_args()
    root = args.runtime.expanduser().resolve()
    if root == SOURCE or root.is_relative_to(SOURCE) or SOURCE.is_relative_to(root):
        parser.error('Runtime must be separate from product source')
    if args.backend_port == args.frontend_port:
        parser.error('Backend and Frontend need different ports')
    for port in (args.backend_port, args.frontend_port):
        check_port(port)
    OpenAIProvider(model=args.model, reasoning_effort=args.reasoning_effort)
    # Check installed dependencies without changing them or importing cloud clients.
    import fastapi, uvicorn, httpx, pydantic, boto3, firebase_admin  # noqa: F401
    assert sys.version_info[:3] == (3, 13, 2), 'Use the verified Python 3.13.2'
    version = subprocess.check_output([str(args.node), '-p', 'process.versions.node'], text=True).strip()
    if tuple(map(int, version.split('.')[:2])) < (24, 15) or not version.startswith('24.'):
        parser.error('Use existing Node 24.15.0 or compatible 24.x')
    dependencies = args.dependencies.resolve()
    if not (dependencies / 'vite/bin/vite.js').is_file() or not (dependencies / '@vitejs/plugin-react').is_dir():
        parser.error('Existing Frontend dependencies missing; no install was attempted')
    root.mkdir(parents=True, exist_ok=True)
    frontend = root / 'frontend'
    if not frontend.exists():
        frontend.mkdir()
        # A runtime copy avoids writing caches/builds into either developer's source.
        for path in (SOURCE / 'frontend').iterdir():
            if path.name.startswith('.') or path.name in {'node_modules', 'dist', 'coverage', 'test-results'}:
                continue
            destination = frontend / path.name
            if path.is_dir():
                shutil.copytree(path, destination, ignore=shutil.ignore_patterns('__pycache__'))
            else:
                shutil.copy2(path, destination)
        def quoted(path):
            return "'" + str(path).replace("'", "''") + "'"
        subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                        'New-Item -ItemType Junction -Path ' + quoted(frontend / 'node_modules') +
                        ' -Target ' + quoted(dependencies) + ' | Out-Null'], check=True)
    # Static imports in the existing UI also reach ../contracts/fixtures.
    contracts = root / 'contracts'
    if not contracts.exists():
        shutil.copytree(SOURCE / 'contracts', contracts)
    # Refuse stale runtime UI after a source update. DB remains available untouched.
    for path in (SOURCE / 'frontend/src').rglob('*'):
        if path.is_file():
            copy = frontend / path.relative_to(SOURCE / 'frontend')
            if not copy.is_file() or hashlib.sha256(copy.read_bytes()).digest() != hashlib.sha256(path.read_bytes()).digest():
                parser.error('Runtime Frontend differs from product; choose a new runtime')
    config = frontend / 'openai-vite.config.mjs'
    config.write_text("import {defineConfig} from 'vite';import react from '@vitejs/plugin-react';"
                      "export default defineConfig({plugins:[react()],cacheDir:'../vite-cache',"
                      "server:{host:'127.0.0.1',strictPort:true,port:" + str(args.frontend_port) +
                      ",proxy:{'/api':{target:'http://127.0.0.1:" + str(args.backend_port) +
                      "',changeOrigin:false}}},build:{outDir:'../build'}});\n", encoding='utf-8')
    from app.validation_runtime import runtime_environment
    common = runtime_environment(root / 'runtime')
    for key in list(common):
        if key.startswith(('OPENAI_', 'ANTHROPIC_')):
            common.pop(key)
    (root / 'temp').mkdir(exist_ok=True)
    common.update(TEMP=str(root / 'temp'), TMP=str(root / 'temp'))
    common['VITE_GAME_API_MODE'] = 'backend'
    common['VITE_STORY_NARRATION'] = '1'
    backend_env = dict(common)
    backend_env.update({key: os.environ[key] for key in OPENAI_ENV if key in os.environ})
    backend_env.update(DUOLINK_STORY_PROVIDER='openai', DUOLINK_OPENAI_MODEL=args.model,
                       DUOLINK_OPENAI_REASONING_EFFORT=args.reasoning_effort)
    children, logs = [], []
    stop = root / 'stop.request'
    if stop.exists():
        parser.error('Previous stop.request exists; rename it before resuming this runtime')
    try:
        for name, command, cwd, env, ready in [
            ('backend', [sys.executable, '-B', str(SOURCE / 'tools/serve_final_story.py'), '--runtime', str(root / 'runtime'), '--story-provider', 'openai', '--port', str(args.backend_port)]+(['--debug-turns'] if args.debug_turns else []), SOURCE, backend_env,
             f'http://127.0.0.1:{args.backend_port}/openapi.json'),
            ('frontend', [str(args.node), str(dependencies / 'vite/bin/vite.js'), '--config', str(config), '--configLoader', 'native'], frontend, common,
             f'http://127.0.0.1:{args.frontend_port}/'),
        ]:
            log = (root / (name + '.log')).open('a', encoding='utf-8')
            logs.append(log)
            child = subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            children.append(child)
            wait_ready(ready, child)
        print(f'OpenAI Backend ready on http://127.0.0.1:{args.backend_port}', flush=True)
        print(f'Play http://127.0.0.1:{args.frontend_port}/', flush=True)
        print(f'Runtime {root}\nCtrl+C stops only these two owned server processes. No API call has been made by startup.', flush=True)
        print('Alternatively create stop.request in this runtime to stop both servers.', flush=True)
        while all(child.poll() is None for child in children):
            if stop.exists():
                return 0
            time.sleep(.5)
        raise RuntimeError('A server exited; inspect runtime logs')
    except KeyboardInterrupt:
        return 0
    finally:
        for child in reversed(children):
            if child.poll() is None:
                if os.name == 'nt':
                    # Windows venv python.exe starts its real interpreter as a
                    # descendant. Stop this owned tree, never all Python/Node.
                    subprocess.run(['taskkill', '/PID', str(child.pid), '/T', '/F'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        for log in logs:
            log.close()


if __name__ == '__main__':
    raise SystemExit(main())
