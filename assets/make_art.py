"""Capture both decisions from Away's local probe and render the README animations."""
import asyncio
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
async def simulated_poll():
    """Capture a real controller poll using in-memory streams, without a network."""
    import io
    from types import SimpleNamespace
    sys.path.insert(0, str(ROOT))
    from away import Session
    controller = Session(SimpleNamespace(agent='check', timeout=900, call_after=0, task=''))
    controller.agent = SimpleNamespace(stdin=io.BytesIO())
    controller.bridge = SimpleNamespace(stdin=io.BytesIO())
    controller.handle(dict(id='check', method='item/commandExecution/requestApproval',
                           params={'command':'pwd', 'reason':'Read the current directory for the Away connection test'}))
    jobs = [json.loads(line) for line in controller.bridge.stdin.getvalue().splitlines()]
    poll = next(job for job in jobs if job['type']=='poll')
    controller.command(poll['options'][0][1])
    assert json.loads(controller.agent.stdin.getvalue())['result']['decision']=='accept'
    return poll




def record(decision):
    # Only the built-in check agent runs, with no credentials or external connection.
    with tempfile.TemporaryDirectory() as folder:
        with subprocess.Popen([sys.executable, str(ROOT / 'away.py'), 'check', '--local'],
                              cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True) as process:
            try:
                transcript = []
                for line in process.stdout:
                    line = re.sub(r'^\[check · [^]]+\] ', '', line.rstrip())
                    transcript.append(line.replace(folder, '~/project'))
                    if '*Approval required*' in line:
                        token = line.split()[-1]
                        reply = f'/{decision} {token}'
                        print(reply, file=process.stdin, flush=True)
                    if line.startswith(('Ran pwd successfully', 'Denied. Command skipped.')):
                        print('/stop', file=process.stdin, flush=True)
                        break
                if process.wait(timeout=5):
                    raise RuntimeError('Local probe failed')
            finally:
                if process.poll() is None:
                    process.kill()
    def read(prefix):
        return next(line for line in transcript if line.startswith(prefix))
    return dict(card=read('*Approval required*').replace('*', ''), command=read('_Command:'),
                reply=reply, confirmation=read('Approval sent' if decision=='approve' else 'Denial sent'),
                result=read('Ran pwd successfully' if decision=='approve' else 'Denied. Command skipped.'))


if __name__ == '__main__':
    data = [record('approve'), record('deny'), asyncio.run(simulated_poll())]
    subprocess.run(['node', 'render.cjs'], cwd=ROOT / 'assets', input=json.dumps(data),
                   text=True, check=True)
