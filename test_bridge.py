"""Exercise the actual bridge and controller in an isolated copy with fake WhatsApp modules."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

SOCKET = """
import { EventEmitter } from 'node:events'
import { appendFileSync } from 'node:fs'
export const useMultiFileAuthState=async()=>({state:{},saveCreds(){}})
export const DisconnectReason={loggedOut:401}
export const jidNormalizedUser=x=>x
// Votes carry the picked option index in this fake; the real one decrypts SHA-256 hashes.
export const getAggregateVotesInPollMessage=({message,pollUpdates})=>message.options.map((name,i)=>
  ({name,voters:pollUpdates.some(u=>u.vote.pick===i)?['owner']:[]}))
export default function socket(){
  const ev=new EventEmitter()
  const peer='15551234567@s.whatsapp.net'
  const input=(id,text,reply)=>ev.emit('messages.upsert',{type:'notify',messages:[{
    key:{remoteJid:peer,id,fromMe:false},messageTimestamp:Math.floor(Date.now()/1000),
    message:{extendedTextMessage:{text,contextInfo:{stanzaId:reply}}}
  }]})
  setImmediate(()=>ev.emit('connection.update',{connection:'open'}))
  return {
    ev,user:{id:'15550000000@s.whatsapp.net'},
    onWhatsApp:async()=>[{exists:true,lid:'88@lid'}],
    async sendMessage(jid,msg){
      if(jid!==peer)throw Error('wrong destination')
      if(msg.text?.includes('Approval required')){
        setTimeout(()=>input('one','/voice'),20)
        return {key:{id:'card'}}
      }
      if(msg.poll?.name.startsWith('Your decision')){
        appendFileSync('trace','poll:'+msg.poll.values.length+' ')
        // Once the voice note and call are done, tap the Approve option.
        const wait=setInterval(()=>{
          if(globalThis.audio && globalThis.played){
            clearInterval(wait)
            ev.emit('messages.update',[{key:{id:'decision'},update:{pollUpdates:[{
              pollUpdateMessageKey:{id:'vote1',remoteJid:peer,fromMe:false},
              senderTimestampMs:Date.now(),vote:{pick:0}}]}}])
          }
        },25)
        return {key:{id:'decision'},message:{options:msg.poll.values}}
      }
      if(msg.poll)return {key:{id:'menu'},message:{options:msg.poll.values}}
      if(msg.audio){appendFileSync('trace',msg.audio.subarray(0,4).toString()+' ');globalThis.audio=true}
      if(msg.text?.includes('*Done*'))appendFileSync('trace',(msg.edit?'done:edited':'done:new')+' ')
      if(msg.text?.includes('Ran pwd successfully'))setTimeout(()=>input('stop','/stop'),10)
      return {key:{id:'other'}}
    }
  }
}
"""
CALL = """
import { appendFileSync,readFileSync } from 'node:fs'
const mark=x=>appendFileSync('trace',x+' ')
export const createCallManager=()=>({place:async jid=>{
  mark(jid)
  return {subscribe(){},hangup(){mark('hung-up')}}
}})
export const CallStatus={Active:1}, entersState=async()=>{}
export const createAudioPlayer=()=>({play(file){mark(readFileSync(file).subarray(0,4).toString());globalThis.played=true}})
export const createAudioResource=x=>x
"""

@unittest.skipUnless(all(shutil.which(x) for x in ('node','ffmpeg','espeak-ng')), 'Media tools unavailable')
class BridgeTest(unittest.IsolatedAsyncioTestCase):
    async def test_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ('away.py','probe.py','bridge.mjs','filter.mjs'):
                shutil.copy(Path(__file__).with_name(name),root)
            for name,src in {'baileys':SOCKET,'baileys-voip':CALL,'node-datachannel':'',
                             'pino':'export default ()=>({})','qrcode-terminal':'export default {}'}.items():
                pkg=root/'node_modules'/name
                pkg.mkdir(parents=True)
                (pkg/'package.json').write_text(json.dumps({'type':'module','main':'index.js'}))
                (pkg/'index.js').write_text(src)
            proc=await asyncio.create_subprocess_exec(sys.executable,'away.py','check','--owner','15551234567',
                '--call-after','1','--timeout','6',cwd=root,env={**os.environ,'HOME':folder},
                stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
            try:
                out,err=await asyncio.wait_for(proc.communicate(),12)
            finally:
                if proc.returncode is None:
                    proc.terminate()
                    await proc.wait()
            self.assertEqual(proc.returncode,0,err)
            noise=[l for l in err.decode().splitlines() if not l.startswith('Call: ')]
            self.assertFalse(noise,err)
            self.assertIn(b'answered. Playing the alert.',err)
            self.assertIn(b'Ran pwd successfully',out)
            self.assertCountEqual((root/'trace').read_text().split(),['OggS','15551234567@s.whatsapp.net','RIFF','hung-up','poll:3','done:edited'])

@unittest.skipUnless(shutil.which('node'), 'Node unavailable')
class OutboxTest(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_messages_and_progress_order(self):
        """Block the first send while the controller queues and retires a card."""
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ('bridge.mjs','filter.mjs'):
                shutil.copy(Path(__file__).with_name(name),root)
            slow=SOCKET.split('    async sendMessage')[0]+"""
    async sendMessage(jid,msg){
      if(msg.text==='start')await new Promise(r=>setTimeout(r,100))
      appendFileSync('trace',(msg.edit?'edit ':'')+(msg.text||'poll')+'\\n')
      return {key:{id:msg.text},message:{}}
    }
  }
}
"""
            for name,src in {'baileys':slow,'pino':'export default ()=>({})',
                             'qrcode-terminal':'export default {}'}.items():
                pkg=root/'node_modules'/name
                pkg.mkdir(parents=True)
                (pkg/'package.json').write_text(json.dumps({'type':'module','main':'index.js'}))
                (pkg/'index.js').write_text(src)
            proc=await asyncio.create_subprocess_exec('node','bridge.mjs','15551234567',
                cwd=root,env={**os.environ,'HOME':folder},stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
            try:
                ready=await asyncio.wait_for(proc.stdout.readline(),5)
                self.assertEqual(json.loads(ready)['type'],'ready')
                jobs=[
                    dict(type='progress',text='start'),
                    dict(type='text',token='old',text='stale'),
                    dict(type='poll',token='old',name='decision',options=[['yes','/approve old']]),
                    dict(type='cancel',token='old'),
                    dict(type='progress',text='done',final=True),
                    dict(type='text',text='answer'),
                    dict(type='progress',text='next'),
                ]
                data=''.join(json.dumps(job)+'\n' for job in jobs).encode()
                _,err=await asyncio.wait_for(proc.communicate(data),5)
                self.assertEqual(proc.returncode,0,err)
                self.assertEqual((root/'trace').read_text().splitlines(),
                                 ['start','edit done','answer','next'])
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
