#!/usr/bin/env python3
"""Run one coding agent per foreground Away session."""
import time, base64
import argparse, asyncio as aio, json, os, secrets, sys, tempfile, fcntl, signal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VOICES = {'check':'en-us','claude':'en-us', 'codex':'en-gb', 'cursor':'en-sc',
          'antigravity':'en-us', 'opencode':'en-gb'}
# Agents driven over the Agent Client Protocol (stdio JSON-RPC).
ACP = {'cursor','antigravity','opencode'}
COMMANDS = {
 'check':[sys.executable, str(ROOT/'probe.py')],
 'claude':['claude','-p','--verbose','--input-format','stream-json','--output-format','stream-json','--permission-prompt-tool','stdio'],
 'cursor':['agent','acp'],
 'antigravity':['agy','acp'],
 'opencode':['opencode','acp'],
 'codex':['codex','app-server'],
}
# Letters only: WhatsApp turns digit runs inside an ID into phone-number links.
TOKEN_LETTERS = 'abcdefghjkmnpqrstuvwxyz'
HELP = ('/prompt <task> • /status • /approve <id> • /deny <id> • /always <id> • /rules • /forget • '
        '/menu • /voice • /stop (ends session)')
MENU = [['📋 Status','/status'],['🔊 Voice note','/voice'],['📜 Always-rules','/rules'],['🛑 Stop session','/stop?']]

# ---- Approval cards -------------------------------------------------------
# Readable, but nothing in a request is hidden: known fields get labels, every
# other field is listed too. Only plumbing IDs that cannot change the action are dropped.
PLUMBING = {'threadId','turnId','itemId','callId','approvalId','sessionId','toolCallId','requestId'}
# Bidirectional and invisible characters can disguise a command, so they are shown escaped.
DISGUISE = set('\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200e\u200f\u061c')
FENCE = '`'*3

def clean(value):
    text = value if isinstance(value,str) else json.dumps(value,ensure_ascii=True,indent=1)
    text = ''.join(c if c in '\n\t' or (c.isprintable() and c not in DISGUISE)
                   else f'\\u{ord(c):04x}' for c in text)
    return text.replace(FENCE,"'"*3)

def action_fields(params):
    """Only the outer protocol envelope contains disposable request IDs."""
    return {k:v for k,v in params.items() if k not in PLUMBING}

def label(key):
    words = ''.join(' '+c.lower() if c.isupper() else c for c in str(key)).replace('_',' ').strip()
    return words[:1].upper()+words[1:]

def view(title, data, known=()):
    """Turn a request into (title, fields): known keys first, then everything else."""
    rest = data.copy() if isinstance(data,dict) else {'request':data}
    fields = [(name,rest.pop(key)) for name,key in known if key in rest]
    return title, fields+[(label(k),v) for k,v in rest.items()]

def tool_view(tool, inp):
    """A Claude Code tool request, from stream-json or the PermissionRequest hook."""
    known = {
        'Bash': ('Run a command',[('Command','command'),('Why','description')]),
        'Edit': ('Edit a file',[('File','file_path'),('Replace','old_string'),('With','new_string')]),
        'Write': ('Write a file',[('File','file_path'),('Content','content')]),
        'WebFetch': ('Fetch a web page',[('URL','url'),('Prompt','prompt')]),
        'WebSearch': ('Search the web',[('Search','query')]),
    }
    title, keys = known.get(tool,('Use a tool',[]))
    return view(f'{title} · {tool}',inp,keys)

# ---- Live progress --------------------------------------------------------
TOOL_VERBS = {'Bash':'Run','Read':'Read','Edit':'Edit','MultiEdit':'Edit','Write':'Write',
              'NotebookEdit':'Edit','Glob':'Find files','Grep':'Search','WebFetch':'Fetch',
              'WebSearch':'Search the web','Task':'Delegate','TodoWrite':'Update the plan'}
EDITING = {'Edit','MultiEdit','Write','NotebookEdit'}
PROGRESS_GAP, PROGRESS_TICK, PROGRESS_SHOWN = 3, 30, 6

def short(value, limit=70):
    """One line of a step: cleaned, newlines folded, cut to a phone-friendly width."""
    if value in (None,''):
        return ''
    text = ' '.join(clean(value).split())
    return text[:limit]+('…' if len(text)>limit else '')

def rel(path):
    try:
        out = os.path.relpath(str(path))
        return out if not out.startswith('..') else str(path)
    except ValueError:
        return str(path)

def duration(seconds):
    seconds = int(seconds)
    return f'{seconds//60}m {seconds%60:02d}s' if seconds >= 60 else f'{seconds}s'

def startup_hint(name, error):
    """A next step for the startup errors people hit most."""
    text=str(error)
    login={'antigravity':'agy login','cursor':'agent login','opencode':'opencode auth login'}.get(name,f'{name} login')
    if 'Authentication required' in text or 'auth' in text.lower() and 'required' in text.lower():
        return f'\nSign in first: run {login} in a terminal, then try again.'
    if 'Workspace Trust Required' in text:
        return (f'\nThis folder is not trusted by {name}. Run {COMMANDS[name][0]} here once interactively and '
                'trust it, then start Away again.')
    return ''

def tool_step(name, inp):
    """(step text, edited file or None) for a Claude tool call."""
    inp = inp if isinstance(inp,dict) else {}
    path = inp.get('file_path') or inp.get('notebook_path')
    if name in ('Read','Edit','MultiEdit','Write','NotebookEdit') and path:
        target = rel(path)
    else:
        target = next((inp[k] for k in ('command','pattern','url','query','description','prompt') if inp.get(k)),'')
        target = f'`{short(target)}`' if target else ''
    return f'{TOOL_VERBS.get(name,name)} {target}'.strip(), (path if name in EDITING else None)

def card(token, title, fields, timeout, chat):
    lines = [f'*Approval required* • {token}', f'*{clean(title)}*']
    for name,value in fields:
        name = clean(name)
        if value == '':
            value = '""'
        text = clean(value)
        if '\n' in text or '`' in text or len(text)>60:
            lines.append(f'_{name}:_\n{FENCE}{text}{FENCE}')
        else:
            lines.append(f'_{name}:_ `{text}`')
    expires = time.strftime('%H:%M',time.localtime(time.time()+timeout))
    lines.append(f'Expires at {expires} (then denied).')
    lines.append('Reply *yes* or *no*. If several are waiting, quote this card.' if chat
                 else f'Type /approve {token} or /deny {token}.')
    return '\n'.join(lines)

# ---- Human voice alerts -------------------------------------------------------
# A recording made by a person replaces text-to-speech for calls and approval voice notes.
STATE = Path.home()/'.local/share/away'
RECORDING_TYPES = ('m4a','mp3','ogg','opus','wav','aac','webm')

def recorded_alert(path=None):
    """The person's own alert recording: --alert-audio, else ~/.local/share/away/alert.<ext>."""
    if path:
        chosen = Path(path).expanduser()
        if not chosen.is_file():
            raise RuntimeError(f'Alert recording not found: {chosen}')
        return chosen.resolve()
    return next((STATE/f'alert.{ext}' for ext in RECORDING_TYPES if (STATE/f'alert.{ext}').is_file()),None)

async def clip_seconds(path):
    """Length of a recording, so a call stays connected until it has played."""
    proc = await aio.create_subprocess_exec('ffprobe','-v','error','-show_entries','format=duration',
        '-of','csv=p=0',str(path),stdout=aio.subprocess.PIPE)
    output,_ = await proc.communicate()
    try:
        seconds = float(output.strip())
    except ValueError:
        seconds = 0
    if proc.returncode or not 0 < seconds:
        raise RuntimeError(f'Cannot read the alert recording {path}. Try an m4a, mp3, ogg or wav file.')
    if seconds > 60:
        raise RuntimeError(f'The alert recording is {int(seconds)}s long. Keep it under 60 seconds.')
    return seconds

async def encode_recording(path):
    """A recording as a WhatsApp voice note (Ogg Opus, base64)."""
    audio=await convert(b'','ffmpeg','-loglevel','error','-i',str(path),'-vn','-ac','1','-c:a','libopus',
                        '-b:a','32k','-f','ogg','pipe:1')
    return base64.b64encode(audio).decode('ascii')

async def speak(name, path):
    proc = await aio.create_subprocess_exec('espeak-ng','-v',VOICES[name],'-s','150','-w',str(path),
        f'{name} needs your approval. Please review the action in your WhatsApp chat.')
    if await proc.wait():
        raise RuntimeError('Speech generation failed')

async def convert(data, *args):
    proc=await launch(*args)
    try:
        async with aio.timeout(30):
            output,_=await proc.communicate(data)
        if proc.returncode or not output:
            raise RuntimeError(f'{args[0]} conversion failed')
        return output
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.communicate()

async def encode_note(voice,text):
    wav=await convert(text.encode(),'espeak-ng','--stdout','-v',voice,'-s','155','--stdin')
    audio=await convert(wav,'ffmpeg','-loglevel','error','-i','pipe:0','-c:a','libopus',
                        '-b:a','24k','-f','ogg','pipe:1')
    return base64.b64encode(audio).decode('ascii')

async def launch(*args):
    return await aio.create_subprocess_exec(*args,stdin=aio.subprocess.PIPE,stdout=aio.subprocess.PIPE,
        limit=16*1024*1024,start_new_session=True)

def write(proc, obj):
    proc.stdin.write((json.dumps(obj)+'\n').encode())

async def events(proc):
    while line := await proc.stdout.readline():
        try:
            event=json.loads(line)
            if isinstance(event,dict):
                yield event
        except ValueError:
            continue
    raise RuntimeError('Child process exited')

class Session:
    def __init__(self, args):
        self.args, self.name = args, args.agent
        self.pending, self.requests, self.cards = {}, {}, {}
        self.seq = 0
        self.retries = 0
        self.retry_handle = None
        self.started = aio.Event()
        self.note_task = None
        self.ready = self.busy = False
        self.sid = None
        self.last_answer = ''
        self.answer = ''
        self.deadlines = {}
        self.offers, self.titles = {}, {}   # token -> always-rule key (or None), card title
        self.always = {}                    # always-rule key -> title, for this session only
        self.turn_t0 = None                 # monotonic start of the running task
        self.steps, self.files, self.failed = {}, set(), 0
        self.pushed, self.push_handle, self.step_seq = 0.0, None, 0
        self.end = aio.Event()
        self.prefix = f'[{self.name} · {Path.cwd().name}] '
        self.bridge = None
        self.alert = None                   # the person's recording, if any

    def notify(self, text, token=None):
        msg = self.prefix + text[:3600]
        print(msg, flush=True)
        if self.bridge:
            write(self.bridge,dict(type='text',text=msg,token=token))

    def media(self, kind, token=''):
        if self.bridge:
            write(self.bridge,dict(type=kind,token=token))

    def rpc(self, method, **params):
        self.seq += 1
        self.requests[self.seq] = method
        write(self.agent,dict(jsonrpc='2.0',id=self.seq,method=method,params=params))

    def connected(self):
        self.started.set()
        self.ready = True
        self.notify('Ready. '+HELP)
        self.menu()
        if self.args.task:
            self.command('/prompt '+self.args.task)

    def menu(self):
        if self.bridge:
            write(self.bridge,dict(type='poll',token='',name='Away controls',options=MENU))

    def show_card(self, token):
        """Send a pending card, then its answer poll."""
        self.notify(self.cards[token],token)
        if self.bridge:
            options=[['✅ Approve','/approve '+token],['❌ Deny','/deny '+token]]
            if self.offers.get(token):
                options.append(['♾️ Always allow this','/always '+token])
            write(self.bridge,dict(type='poll',token=token,name=f'Your decision · {token}',options=options))

    # A task gets one WhatsApp message that is edited as steps happen, then becomes a summary.
    def start_progress(self, task):
        self.turn_t0 = time.monotonic()
        self.steps, self.files, self.failed = {}, set(), 0
        self.task_title = short(task,60)
        print(self.prefix+'Task started: '+self.task_title, flush=True)
        self.push_progress()

    def step(self, sid, text, path=None):
        if self.turn_t0 is None:
            return
        if sid is None:
            self.step_seq += 1
            sid = f'step-{self.step_seq}'
        self.steps[sid] = ['⏳',text]
        if path:
            self.files.add(rel(path))
        print(self.prefix+'▶ '+text, flush=True)
        self.schedule_progress()

    def step_done(self, sid, ok=True, text=None):
        if self.turn_t0 is None or sid not in self.steps:
            return
        self.steps[sid][0] = '✓' if ok else '✗'
        if text:
            self.steps[sid][1] = text
        if not ok:
            self.failed += 1
        self.schedule_progress()

    def render_progress(self, head=None):
        elapsed = duration(time.monotonic()-self.turn_t0)
        lines = [head or f'🔄 *Working…* {elapsed}', f'_Task:_ {self.task_title}']
        items = list(self.steps.values())
        if len(items) > PROGRESS_SHOWN:
            lines.append(f'… {len(items)-PROGRESS_SHOWN} earlier steps')
        lines += [f'{icon} {text}' for icon,text in items[-PROGRESS_SHOWN:]]
        if head and self.files:
            names = sorted(self.files)
            lines.append('_Files changed:_ '+', '.join(names[:8])+(f' +{len(names)-8} more' if len(names)>8 else ''))
        return self.prefix+'\n'.join(lines)

    def schedule_progress(self, delay=None):
        if not self.bridge or self.turn_t0 is None or self.push_handle:
            return
        if delay is None:
            delay = max(0,self.pushed+PROGRESS_GAP-time.monotonic())
        self.push_handle = aio.get_running_loop().call_later(delay,self.push_progress)

    def push_progress(self, head=None):
        if self.push_handle:
            self.push_handle.cancel()
            self.push_handle = None
        if not self.bridge or self.turn_t0 is None or self.end.is_set():
            return
        self.pushed = time.monotonic()
        write(self.bridge,dict(type='progress',text=self.render_progress(head)[:3600],final=bool(head)))
        if not head:
            self.schedule_progress(PROGRESS_TICK)   # keeps the clock moving during long steps

    def end_progress(self, ok):
        if self.turn_t0 is None:
            return
        n = len(self.steps)
        head = (('✅ *Done*' if ok else '⚠️ *Ended with a problem*')
                + f' in {duration(time.monotonic()-self.turn_t0)} · {n} step{"s"*(n!=1)}'
                + (f' · {self.failed} failed' if self.failed else ''))
        print(self.prefix+head.replace('*',''), flush=True)
        self.push_progress(head)
        self.turn_t0 = None

    def command(self, msg):
        if self.end.is_set():
            return
        cmd, _, arg = msg.strip().partition(' ')
        cmd, arg = cmd.lower(), arg.strip()
        if cmd == '/stop':
            self.end.set()
        elif cmd == '/status':
            state = 'working' if self.busy else 'ready' if self.ready else 'starting'
            self.notify(state+' • pending: '+(', '.join(self.pending) or 'none'))
            for token in list(self.cards):
                self.show_card(token)
        elif cmd == '/stop?':
            if self.busy or self.pending:
                self.notify('Work is in progress. Send /stop to end the session anyway.')
            else:
                self.end.set()
        elif cmd == '/menu':
            self.menu()
        elif cmd == '/rules':
            self.notify('Always-rules this session:\n'+('\n'.join('• '+t for t in self.always.values())
                        or 'none')+('\nSend /forget to clear them.' if self.always else ''))
        elif cmd == '/forget':
            self.always.clear()
            self.notify('Always-rules cleared. Every request will ask again.')
        elif cmd == '/always':
            if arg not in self.pending:
                self.notify('Unknown or expired ID.')
            elif not self.offers.get(arg):
                self.notify('Always is not available for this request. Answer yes or no.')
            else:
                if time.monotonic() < self.deadlines[arg]:
                    self.always[self.offers[arg]] = self.titles[arg]
                self.decide(arg,True,'Saved as an always-rule for this session. ')
        elif cmd in ('/approve','/deny') and not arg:
            if not self.pending:
                self.notify('Nothing is waiting for approval.')
            else:
                self.notify('Not sure which request you mean. Reply yes or no to the card itself, '
                            'or send /approve <id>. Pending: '+', '.join(self.pending))
        elif cmd in ('/approve','/deny'):
            if arg in self.pending:
                self.decide(arg,cmd=='/approve')
            else:
                self.notify('Unknown or expired ID.')
        elif cmd == '/voice':
            if not self.bridge:
                return self.notify('Voice notes require a WhatsApp connection.')
            if self.note_task and not self.note_task.done():
                return self.notify('A voice note is already being prepared.')
            token=next(iter(self.pending),None)
            text=(f'{self.name} needs your approval. Please review the action in your WhatsApp chat.'
                  if token else self.last_answer[:600])
            if not text:
                return self.notify('No recent answer or pending approval.')
            self.note_task=aio.create_task(self.send_note(text,token,self.alert if token else None))
        elif cmd == '/prompt' and arg:
            if not self.ready or self.busy or self.pending:
                return self.notify('Unavailable. Check /status before retrying.')
            self.busy = True
            if self.name=='claude':
                write(self.agent,dict(type='user',message=dict(role='user',content=arg)))
            elif self.name in ('codex','check'):
                self.rpc('turn/start',threadId=self.sid,input=[dict(type='text',text=arg)])
            else:
                self.rpc('session/prompt',sessionId=self.sid,prompt=[dict(type='text',text=arg)])
            self.start_progress(arg)
        else:
            self.notify(HELP)

    async def send_note(self,text,token,recording=None):
        try:
            audio=await (encode_recording(recording) if recording else encode_note(VOICES[self.name],text))
        except (OSError,RuntimeError):
            self.notify('Voice generation failed. Check espeak-ng and FFmpeg with libopus.')
            return
        if not self.end.is_set() and (not token or token in self.pending):
            write(self.bridge,dict(type='audio',audio=audio,token=token))
            await self.bridge.stdin.drain()

    def ask(self, key, details, yes, no, shown=None, always=False):
        """Hold an agent request for a decision. shown=(title, fields) gives the readable card."""
        if self.end.is_set() or any(req[0]==key for req in self.pending.values()):
            return
        token = ''.join(secrets.choice(TOKEN_LETTERS) for _ in range(12))
        self.deadlines[token] = time.monotonic() + self.args.timeout
        timer = aio.create_task(self.escalate(token))
        self.pending[token] = (key,yes,no,timer)
        title, fields = shown or view('Approve this action',details)
        text = card(token,title,fields,self.args.timeout,bool(self.bridge))
        rule = json.dumps(details,sort_keys=True,ensure_ascii=True) if always and yes else None
        self.offers[token], self.titles[token] = rule, clean(title)
        if len(json.dumps(details,ensure_ascii=True))>3000 or len(self.prefix+text)>3600 or not yes:
            return self.decide(token,False,'Cannot safely display or approve this action. ')
        if rule in self.always:
            return self.decide(token,True,f'Auto-approved by always-rule: {self.titles[token]}. ')
        self.cards[token] = text
        self.step('approval:'+token,'Waiting for your approval: '+self.titles[token])
        self.show_card(token)

    async def escalate(self, token):
        deadline = self.deadlines[token]
        if self.args.call_after:
            call_at = deadline - self.args.timeout + self.args.call_after
            await aio.sleep(max(0, call_at - time.monotonic()))
            if token in self.pending and time.monotonic() < deadline and not self.end.is_set():
                self.media('call',token)
        await aio.sleep(max(0, deadline - time.monotonic()))
        if token in self.pending:
            self.decide(token,False,'Expired. ')

    def retire(self, token):
        *_,timer = self.pending.pop(token)
        self.deadlines.pop(token)
        if timer is not aio.current_task():
            timer.cancel()
        self.cards.pop(token,None)
        self.offers.pop(token,None)
        self.titles.pop(token,None)
        self.media('cancel',token)

    def decide(self, token, allow, reason=''):
        if time.monotonic() >= self.deadlines[token]:
            allow, reason = False, 'Expired. '
        key,yes,no,_ = self.pending[token]
        title = self.titles.get(token,'')
        self.retire(token)
        result = yes if allow else no
        if self.name=='claude':
            response=dict(type='control_response',response=dict(subtype='success',request_id=key,response=result))
        else:
            response=dict(jsonrpc='2.0',id=key,result=result)
        write(self.agent,response)
        self.step_done('approval:'+token,allow,('Approved: ' if allow else 'Denied: ')+title)
        self.notify(reason+('Approval sent ' if allow else 'Denial sent ')+token)

    def finish(self, text, ok=True):
        for token in list(self.pending):
            self.retire(token)
        self.end_progress(ok)
        self.answer=''
        self.busy=False
        self.last_answer = text or ''
        self.notify(text or 'Turn ended.')

    def handle(self, e):
        key,m,p = e.get('id'),e.get('method'),e.get('params') or {}
        if self.end.is_set():
            return
        if self.name=='claude':
            if e.get('type')=='control_response' and e.get('response',{}).get('request_id')=='init' and not self.ready:
                if e['response'].get('subtype')!='success':
                    raise RuntimeError('Claude initialization failed')
                self.connected()
            elif e.get('type')=='control_request':
                r=e['request']
                if r['subtype']=='can_use_tool':
                    self.ask(e['request_id'],[r['tool_name'],r['input']],
                        dict(behavior='allow',updatedInput=r['input']),dict(behavior='deny',message='Denied by Away'),
                        tool_view(r['tool_name'],r['input']),always=bool(r['input']))
                else:
                    write(self.agent,dict(type='control_response',response=dict(subtype='error',request_id=e['request_id'],error='Unsupported')))
            elif e.get('type')=='control_cancel_request':
                self.cancel(e['request_id'])
            elif e.get('type') in ('assistant','user'):
                for block in (e.get('message') or {}).get('content') or []:
                    if not isinstance(block,dict):
                        continue
                    if block.get('type')=='tool_use':
                        self.step(block.get('id'),*tool_step(block.get('name'),block.get('input')))
                    elif block.get('type')=='tool_result':
                        self.step_done(block.get('tool_use_id'),not block.get('is_error'))
            elif e.get('type')=='result':
                self.finish(e.get('result') or 'Turn ended. Check terminal for errors.',
                            not e.get('is_error') and e.get('subtype','success')=='success')
            return
        scope = 'sessionId' if self.name in ACP else 'threadId'
        if self.sid and scope in p and p[scope]!=self.sid:
            if m and key is not None:
                write(self.agent,dict(jsonrpc='2.0',id=key,error=dict(code=-32602,message='Wrong session')))
            return
        if m and key is not None:
            if m in ('item/commandExecution/requestApproval','item/fileChange/requestApproval'):
                action = action_fields(p)
                shown = (view('Run a command',action,[('Command','command'),('Folder','cwd'),('Why','reason')])
                         if 'commandExecution' in m else
                         view('Change files',action,[('Why','reason'),('Root access (always denied)','grantRoot')]))
                self.ask(key,[m,action],None if p.get('grantRoot') else dict(decision='accept'),dict(decision='decline'),shown,
                         always=('commandExecution' in m and isinstance(p.get('command'),str)
                                 and bool(p['command'].strip())))
            elif m=='item/permissions/requestApproval':
                self.ask(key,[m,'Scope: current turn',p],dict(permissions=p['permissions'],scope='turn'),dict(permissions={},scope='turn'),
                         view('Grant extra permissions for this turn only',action_fields(p),[('Permissions','permissions'),('Why','reason')]))
            elif m=='session/request_permission':
                def option(kind):
                    for opt in p['options']:
                        if opt['kind']==kind:
                            return dict(outcome=dict(outcome='selected',optionId=opt['optionId']))
                call=action_fields(p['toolCall'])
                title=' · '.join(str(x) for x in (call.get('title'),call.get('kind')) if x) or 'Use a tool'
                name,fields=view(title,{k:v for k,v in call.items() if k not in ('title','kind')},
                                 [('Input','rawInput'),('Files','locations')])
                self.ask(key,call,option('allow_once'),option('reject_once') or dict(outcome=dict(outcome='cancelled')),(name,fields),
                         always=bool(call.get('rawInput')))
            else:
                write(self.agent,dict(jsonrpc='2.0',id=key,error=dict(code=-32601,message='Unsupported request')))
            return
        if m=='serverRequest/resolved':
            self.cancel(p.get('requestId'))
        elif m=='session/update':
            u=p.get('update') or {}
            kind=u.get('sessionUpdate')
            if kind=='agent_message_chunk':
                text=(u.get('content') or {}).get('text')
                self.answer+=text if isinstance(text,str) else ''
            elif kind=='tool_call':
                paths=[loc.get('path') for loc in u.get('locations') or [] if isinstance(loc,dict)]
                self.step(u.get('toolCallId'),short(u.get('title') or u.get('kind') or 'Tool call'),
                          paths[0] if u.get('kind')=='edit' and paths else None)
                if u.get('status') in ('completed','failed'):
                    self.step_done(u.get('toolCallId'),u.get('status')=='completed')
            elif kind=='tool_call_update' and u.get('status') in ('completed','failed'):
                self.step_done(u.get('toolCallId'),u.get('status')=='completed')
        elif m in ('item/started','item/completed'):
            item=p.get('item') or {}
            if item.get('type')=='agentMessage' and m=='item/completed' and isinstance(item.get('text'),str):
                self.answer=item['text']
            else:
                self.codex_item(item,m=='item/completed')
        elif m=='turn/completed':
            t=p.get('turn') or {}
            status=str(t.get('status') or 'completed')
            detail=t.get('error')
            if isinstance(detail,dict):
                detail=detail.get('message')
            self.finish('\n'.join(filter(None,[status,str(detail or ''),self.answer])),status=='completed')
        elif key in self.requests:
            method=self.requests.pop(key)
            if 'error' in e:
                if (self.name in ACP and method=='session/new' and not self.ready
                        and 'Failed to initialize session services' in str(e['error'])):
                    if self.retries >= 2:
                        raise RuntimeError(f'{self.name} session startup failed after 3 attempts. '
                                           'Check DNS, network access and agent status. No prompt sent.')
                    delay = 2 ** (self.retries+1)
                    self.retries += 1
                    self.notify(f'{self.name} services unavailable. Retrying in {delay}s.')
                    self.retry_handle = aio.get_running_loop().call_later(delay,self.new_cursor_session)
                    return
                if not self.ready:
                    raise RuntimeError(f'{self.name} startup failed: {e["error"]}'+startup_hint(self.name,e['error']))
                return self.finish(str(e['error']),False)
            r=e.get('result')
            if not isinstance(r,dict):
                if not self.ready:
                    raise RuntimeError(f'{self.name} returned an invalid {method} response.')
                return self.finish(f'Invalid {method} response. Check the agent before retrying.',False)
            if method=='initialize':
                if self.name in ACP:
                    self.new_cursor_session()
                else:
                    write(self.agent,dict(jsonrpc='2.0',method='initialized'))
                    self.rpc('thread/start',cwd=os.getcwd(),approvalPolicy='on-request',sandbox='workspace-write')
            elif method in ('thread/start','session/new'):
                session=r if self.name in ACP else r.get('thread')
                sid=session.get('sessionId' if self.name in ACP else 'id') if isinstance(session,dict) else None
                if not isinstance(sid,str) or not sid.strip():
                    raise RuntimeError(f'{self.name} returned no session ID. No prompt sent.')
                self.sid=sid
                self.connected()
            elif method=='session/prompt':
                reason=r.get('stopReason')
                if reason=='end_turn':
                    self.finish(self.answer or reason)
                else:
                    self.finish(f'Prompt stopped ({reason or "unknown reason"}).\n'+self.answer,False)

    def receive_event(self, e):
        """Handle one agent message. A malformed one is reported and refused, never fatal."""
        try:
            self.handle(e)
        except (KeyError,TypeError,AttributeError,IndexError,ValueError) as exc:
            self.malformed(e,exc)

    def malformed(self, e, exc):
        self.notify(f'Ignored a malformed {self.name} message ({type(exc).__name__}: {exc}). '
                    'Check the agent version if this repeats.')
        if self.name=='claude':
            rid=e.get('request_id')
            if e.get('type')=='control_request' and isinstance(rid,str) and not self.is_pending(rid):
                write(self.agent,dict(type='control_response',response=dict(
                    subtype='error',request_id=rid,error='Malformed request refused by Away')))
        elif e.get('method') and e.get('id') is not None and not self.is_pending(e['id']):
            write(self.agent,dict(jsonrpc='2.0',id=e['id'],error=dict(code=-32602,message='Malformed request refused by Away')))

    def is_pending(self, key):
        return any(req[0]==key for req in self.pending.values())

    def codex_item(self, item, done):
        kind, iid, path = item.get('type'), item.get('id'), None
        if kind=='commandExecution':
            text=f"Run `{short(item.get('command'))}`"
            ok=item.get('status')!='failed' and item.get('exitCode') in (0,None)
        elif kind=='fileChange':
            paths=[c.get('path') for c in item.get('changes') or [] if isinstance(c,dict) and c.get('path')]
            text='Edit '+(', '.join(rel(x) for x in paths[:3]) or 'files')+(f' +{len(paths)-3}' if len(paths)>3 else '')
            ok=item.get('status')!='failed'
            for x in paths[1:]:
                self.files.add(rel(x))
            path=paths[0] if paths else None
        elif kind=='mcpToolCall':
            text=f"Tool {short(item.get('server'),25)}/{short(item.get('tool'),30)}"
            ok=item.get('status')!='failed'
        elif kind=='webSearch':
            text=f"Search the web `{short(item.get('query'))}`"
            ok=True
        else:
            return
        if iid is None or iid not in self.steps:
            self.step(iid,text,path)
            iid = iid if iid is not None else f'step-{self.step_seq}'
        if done:
            self.step_done(iid,ok)

    def cancel(self, key):
        for token,req in list(self.pending.items()):
            if req[0]==key:
                self.step_done('approval:'+token,False,'Approval cancelled: '+self.titles[token])
                self.retire(token)

    def new_cursor_session(self):
        if not self.ready and not self.end.is_set():
            self.rpc('session/new',cwd=os.getcwd(),mcpServers=[])

    async def startup_watch(self):
        try:
            await aio.wait_for(self.started.wait(), 60)
        except TimeoutError:
            raise RuntimeError(f'{self.name} startup timed out. Check login and network access.') from None
        await self.end.wait()

    async def run_agent(self):
        self.answer=''
        self.agent=await launch(*COMMANDS[self.name])
        if self.name=='claude':
            write(self.agent,dict(type='control_request',request_id='init',request=dict(subtype='initialize')))
        elif self.name in ('codex','check'):
            self.rpc('initialize',clientInfo=dict(name='away',version='0.1.0'))
        else:
            self.rpc('initialize',protocolVersion=1,clientCapabilities={})
        async for event in events(self.agent):
            self.receive_event(event)

    async def receive(self):
        if self.bridge:
            async for e in events(self.bridge):
                if e.get('type')=='command':
                    self.command(e['text'])
                elif e.get('type')=='ready':
                    self.notify('WhatsApp connected. '+HELP)
                    for token in list(self.cards):
                        self.show_card(token)
        else:
            reader=aio.StreamReader()
            await aio.get_running_loop().connect_read_pipe(lambda:aio.StreamReaderProtocol(reader),sys.stdin)
            while line:=await reader.readline():
                self.command(line.decode())
            self.end.set()

    async def run(self, folder):
        tasks=[]
        loop = aio.get_running_loop()
        loop.add_signal_handler(signal.SIGTERM, aio.current_task().cancel)
        try:
            if not self.args.local:
                self.alert=recorded_alert(getattr(self.args,'alert_audio',None))
                audio,hold='',10
                if self.alert and self.args.call_after:
                    seconds=await clip_seconds(self.alert)
                    audio,hold=self.alert,min(60,int(seconds)+2)
                    print(f'Calls use your recording: {self.alert} ({seconds:.0f}s).',flush=True)
                elif self.alert:
                    print(f'Approval voice notes use your recording: {self.alert}.',flush=True)
                elif self.args.call_after:
                    audio=Path(folder)/'alert.wav'
                    await speak(self.name,audio)
                    print(f'No alert recording found. Calls use text-to-speech. For a human voice, '
                          f'save a recording as {STATE}/alert.m4a or pass --alert-audio.',flush=True)
                self.bridge=await launch('node',str(ROOT/'bridge.mjs'),self.args.owner,str(audio),
                                         str(bool(self.args.call_after)),str(hold))
                try:
                    async with aio.timeout(180):
                        async for e in events(self.bridge):
                            if e.get('type')=='ready':
                                break
                except TimeoutError:
                    raise RuntimeError('WhatsApp connection timed out. Check network and QR pairing.') from None
            tasks=[aio.create_task(f()) for f in (self.run_agent,self.receive,self.startup_watch,self.end.wait)]
            done,_=await aio.wait(tasks,return_when=aio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            if self.retry_handle:
                self.retry_handle.cancel()
            if self.push_handle:
                self.push_handle.cancel()
            if self.note_task:
                tasks.append(self.note_task)
            for task in tasks:
                task.cancel()
            await aio.gather(*tasks,return_exceptions=True)
            for token in list(self.pending):
                self.pending[token][-1].cancel()
            for proc in (getattr(self,'agent',None),self.bridge):
                if proc and proc.returncode is None:
                    await stop_process(proc,graceful=proc is self.bridge)

async def stop_process(proc, graceful=False):
    """Stop a child's process group. A graceful stop closes stdin first, so the
    bridge can deliver queued messages and save WhatsApp credentials."""
    try:
        if graceful:
            try:
                proc.stdin.close()
                await aio.wait_for(proc.wait(),10)
                return
            except (TimeoutError,OSError):
                pass
        os.killpg(proc.pid,signal.SIGTERM)
        try:
            await aio.wait_for(proc.wait(),3)
        except TimeoutError:
            os.killpg(proc.pid,signal.SIGKILL)
            await proc.wait()
    except ProcessLookupError:
        pass

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('agent',choices=COMMANDS,help='use check for a fixed pwd approval test')
    parser.add_argument('task',nargs='?',default='',help='initial prompt after startup')
    parser.add_argument('--owner',default='self',help='self or the owner number in international digits')
    parser.add_argument('--local',action='store_true',help='read commands from the terminal without WhatsApp')
    parser.add_argument('--call-after',type=int,default=0,help='seconds before calling the owner (0 disables calls)')
    parser.add_argument('--timeout',type=int,default=900,help='seconds to wait before denying a request (default 900)')
    parser.add_argument('--alert-audio',metavar='FILE',
                        help='a recording to play on calls and approval voice notes (default: ~/.local/share/away/alert.*)')
    a=parser.parse_intermixed_args()
    if a.agent=='check':
        a.task='connection test'
    if a.timeout<=0:
        parser.error('--timeout must be a positive number of seconds.')
    try:
        time.localtime(time.time()+a.timeout)
    except (OverflowError,OSError,ValueError):
        parser.error('--timeout is too large to display an expiry time.')
    if not 0<=a.call_after<a.timeout or (a.call_after and (a.owner=='self' or a.local)):
        parser.error('Calls need a separate --owner number and a delay below --timeout.')
    if not a.local:
        if a.owner!='self' and not (a.owner.isascii() and a.owner.isdigit() and
                                    7<=len(a.owner)<=15 and not a.owner.startswith('0')):
            parser.error('Use --owner self or 7–15 international digits without +.')
        packages=['baileys','qrcode-terminal','pino']
        if a.call_after:
            packages.extend(['baileys-voip','node-datachannel'])
        missing=[pkg for pkg in packages if not (ROOT/'node_modules'/pkg/'package.json').is_file()]
        if missing:
            parser.error(f'Missing {", ".join(missing)}. Run sh "{ROOT}/install.sh" with network access.')
    os.umask(0o077)
    if not a.local:
        folder = Path.home()/".local/share/away"
        folder.mkdir(parents=True,exist_ok=True)
        lock = (folder/"session.lock").open("a")
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Another Away session is using this WhatsApp account.")
    with tempfile.TemporaryDirectory() as folder:
        try:
            aio.run(Session(a).run(folder))
        except (RuntimeError,FileNotFoundError) as exc:
            sys.exit(str(exc))
        except (KeyboardInterrupt,aio.CancelledError):
            pass
