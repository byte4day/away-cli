"""Claude Code PermissionRequest hook. Empty output defers to the local prompt."""
import asyncio
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent

async def resolve(event):
    from away import Session, write
    class Approval(Session):
        def notify(self,text,token=None):
            write(self.bridge,dict(type='text',text=self.prefix+text,token=token))

        def decide(self,token,allow,reason=''):
            import time
            self.allowed=allow and time.monotonic()<self.deadlines[token]
            if allow and not self.allowed:
                reason='Expired. '
            self.retire(token)
            # The bridge delivers this before it exits (stdin close drains pending sends).
            self.notify(reason+('Approved. Claude Code will continue. ' if self.allowed else
                                'Denied. Claude Code will not run it. ')+token)
            self.end.set()

        async def run_agent(self):
            self.ready=True
            self.started.set()
            from away import tool_view
            title,fields=tool_view(event['tool_name'],event['tool_input'])
            self.ask('hook',dict(project=event.get('cwd'),tool=event['tool_name'],
                                 input=event['tool_input']),True,False,
                     (title,[('Project',event.get('cwd'))]+fields))
            await self.end.wait()

        def command(self,msg):
            if msg.strip().split(' ',1)[0].lower()=='/prompt':
                self.notify('This session handles approvals only. Use away claude for remote prompts.')
            else:
                super().command(msg)

    args=SimpleNamespace(agent='claude',owner='self',local=False,timeout=900,call_after=0,task='')
    session=Approval(args)
    session.allowed=None
    with tempfile.TemporaryDirectory() as folder:
        await session.run(folder)
    return session.allowed

def main():
    if os.environ.get('AWAY_CLAUDE')!='1':
        return
    event=json.load(sys.stdin)
    if (event.get('hook_event_name')!='PermissionRequest' or
        event.get('tool_name') in (None,'AskUserQuestion','ExitPlanMode') or
        not isinstance(event.get('tool_input'),dict)):
        return
    state=Path.home()/'.local/share/away'
    if not (state/'auth/creds.json').is_file() or not (ROOT/'node_modules/baileys').is_dir():
        print('Away needs pairing first. Using the local prompt.',file=sys.stderr)
        return
    os.umask(0o077)
    with (state/'session.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print('WhatsApp is in use. Using the local prompt.',file=sys.stderr)
            return
        sys.path.insert(0,str(ROOT))
        try:
            choice=asyncio.run(resolve(event))
        except (OSError,RuntimeError,asyncio.CancelledError):
            print('WhatsApp unavailable. Using the local prompt.',file=sys.stderr)
            return
    if choice is not None:
        decision={'behavior':'allow' if choice else 'deny'}
        if not choice:
            decision['message']='Denied or expired in Away.'
        print(json.dumps({'hookSpecificOutput':{'hookEventName':'PermissionRequest','decision':decision}}))

if __name__=='__main__':
    main()
