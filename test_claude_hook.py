import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

class ClaudeHook(unittest.TestCase):
    def test_install_and_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            env={**os.environ,'HOME':tmp}
            for f in ('install_claude.py','away.py','claude_hook.py'):
                shutil.copy(Path(__file__).with_name(f),root)
            cfg=root/'.claude/settings.json'
            cfg.parent.mkdir()
            original={'hooks':{'Stop':[]},'model':'test'}
            cfg.write_text(json.dumps(original))
            def install(*args):
                subprocess.run([sys.executable,root/'install_claude.py',*args],env=env,check=True)
            install()
            install()
            groups=json.loads(cfg.read_text())['hooks']['PermissionRequest']
            self.assertEqual(len(groups),1)
            cmd=groups[0]['hooks'][0]['command']
            auth=root/'.local/share/away/auth'
            auth.mkdir(parents=True)
            (auth/'creds.json').write_text('{}')
            (root/'node_modules/baileys').mkdir(parents=True)
            (root/'bridge.mjs').write_text("""
import {createInterface} from 'node:readline'
import {appendFileSync} from 'node:fs'
console.log(JSON.stringify({type:'ready'}))
createInterface({input:process.stdin}).on('line',line=>{
 const job=JSON.parse(line)
 if(job.type==='text' && !job.token)appendFileSync(process.env.HOME+'/sent',job.text+'\\n')
 if(job.type==='text' && job.token)
   console.log(JSON.stringify({type:'command',text:process.env.ACTION+' '+job.token}))
})
""")
            def run(action,tool='Bash'):
                event={'hook_event_name':'PermissionRequest','tool_name':tool,'tool_input':{'command':'pwd'}}
                return subprocess.run(cmd,shell=True,env={**env,'AWAY_CLAUDE':'1' if action else '0','ACTION':action},
                    input=json.dumps(event),capture_output=True,check=True,text=True,timeout=10).stdout
            self.assertEqual(run(''),'')
            self.assertEqual(run('/approve','AskUserQuestion'),'')
            if shutil.which('node') and shutil.which('espeak-ng'):
                for action,expected in [('/approve','allow'),('/deny','deny')]:
                    reply=json.loads(run(action))['hookSpecificOutput']
                    self.assertEqual(reply['decision']['behavior'],expected)
                sent=(root/'sent').read_text()
                self.assertIn('Approved. Claude Code will continue.',sent)
                self.assertIn('Denied. Claude Code will not run it.',sent)
            install('--remove')
            self.assertEqual(json.loads(cfg.read_text()),original)
