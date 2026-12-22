"""Check the installed CLI transports without sending any AI prompts."""
import asyncio as a
from pathlib import Path
import sys

async def smoke(name):
    child=await a.create_subprocess_exec(sys.executable,str(Path(__file__).with_name('away.py')),name,'--local',
        stdout=a.subprocess.PIPE,stdin=a.subprocess.PIPE)
    try:
        async with a.timeout(70):
            while line:=await child.stdout.readline():
                if name=='check':
                    # The probe starts a turn immediately, so /status reports working.
                    if b'Approval required' in line:
                        child.stdin.write(b'/deny '+line.split()[-1]+b'\n')
                    if b'Command skipped' not in line:
                        continue
                if name=='check' or b'Ready.' in line:
                    child.stdin.write(b'/status\n/stop\n')
                    out=await child.stdout.read()
                    if b'ready' in out and await child.wait()==0:
                        print(name,'OK',flush=True)
                        return True
                    break
    except TimeoutError:
        pass
    finally:
        if child.returncode is None:
            child.send_signal(2)
            await child.wait()
    print(name,'FAILED',flush=True)
    return False

async def main():
    return all(await a.gather(*(smoke(n) for n in (sys.argv[1:] or ['claude','codex','cursor','antigravity','opencode']))))

sys.exit(0 if a.run(main()) else 1)
