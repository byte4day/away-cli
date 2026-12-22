import assert from 'node:assert/strict'
import {command, pollChoice} from './filter.mjs'
const peer='123456789@s.whatsapp.net', seen=new Set(), now=Math.floor(Date.now()/1000)
const msg={key:{id:'1',remoteJid:peer,fromMe:false},messageTimestamp:now,message:{conversation:'/status'}}
const check=(self=false)=>command(msg,peer,null,self,now,seen)
assert.equal(check(true),undefined)
assert.equal(check(),'/status')
assert.equal(check(),undefined)
msg.key.id='2'
msg.key.remoteJid='other@s.whatsapp.net'
assert.equal(check(),undefined)
msg.key.remoteJid='123@g.us'
msg.key.remoteJidAlt=peer
assert.equal(check(),undefined)
msg.key.remoteJid=peer
msg.key.fromMe=true
msg.messageTimestamp=now-200
assert.equal(check(true),undefined)
msg.messageTimestamp=now
assert.equal(check(true),'/status')
msg.key.id='3'
msg.message={extendedTextMessage:{text:'yes',contextInfo:{stanzaId:'card'}}}
const quotes=new Map([['card','abc']])
assert.equal(check(true),"/approve")
msg.key.id='3b'
assert.equal(command(msg,peer,null,true,now,seen,quotes),'/approve abc')
msg.key.id='4'
msg.message.extendedTextMessage.text='No'
assert.equal(command(msg,peer,null,true,now,seen,quotes),'/deny abc')
msg.key={id:'5',remoteJid:'other@s.whatsapp.net',remoteJidAlt:peer,fromMe:false}
msg.message={conversation:'/prompt should be ignored'}
assert.equal(check(),undefined)
msg.key={id:'6',remoteJid:peer}
assert.equal(check(),undefined)
// Plain yes/no: uses the fallback, or asks for clarification with a bare command.
msg.key={id:'p1',remoteJid:peer,fromMe:true}
msg.message={conversation:'Yes'}
assert.equal(command(msg,peer,null,true,now,seen,new Map(),()=>'tok'),'/approve tok')
msg.key={id:'p2',remoteJid:peer,fromMe:true}
msg.message={conversation:'no.'}
assert.equal(command(msg,peer,null,true,now,seen,new Map(),()=>undefined),'/deny')
msg.key={id:'p3',remoteJid:peer,fromMe:true}
msg.message={conversation:'yes please'}
assert.equal(command(msg,peer,null,true,now,seen,new Map(),()=>'tok'),undefined)
msg.message={conversation:'/prompt should be ignored'}
msg.key={id:'7',remoteJid:'999@lid',remoteJidAlt:peer,fromMe:false}
assert.equal(command(msg,peer,'123@lid',false,now,seen),undefined)
msg.key={id:'8',remoteJid:'123@lid',remoteJidAlt:peer,fromMe:false}
assert.equal(command(msg,peer,'123@lid',false,now,seen),msg.message.conversation)
msg.key={id:'9',remoteJid:peer,remoteJidAlt:'999@lid',fromMe:false}
assert.equal(command(msg,peer,'123@lid',false,now,seen),undefined)

// Poll votes: trusted voter, exactly one option, no replays.
{
  const poll={message:{},verbs:['/approve t','/deny t','/always t']}
  const agg=picks=>()=>['a','b','c'].map((name,i)=>({name,voters:picks.includes(i)?['me']:[]}))
  const vote=(id,fromMe=true,remoteJid=peer)=>({pollUpdateMessageKey:{id,fromMe,remoteJid},senderTimestampMs:Date.now()})
  const s=new Set()
  assert.equal(pollChoice(vote('v1'),poll,peer,null,true,now,s,agg([1])),'/deny t')
  assert.equal(pollChoice(vote('v1'),poll,peer,null,true,now,s,agg([1])),undefined)
  assert.equal(pollChoice(vote('v2'),poll,peer,null,true,now,s,agg([])),undefined)
  assert.equal(pollChoice(vote('v3'),poll,peer,null,true,now,s,agg([0,2])),undefined)
  assert.equal(pollChoice(vote('v4',false),poll,peer,null,true,now,s,agg([0])),undefined)
  assert.equal(pollChoice(vote('v5',true,'x@s.whatsapp.net'),poll,peer,null,true,now,s,agg([0])),undefined)
  assert.equal(pollChoice(vote('v6'),undefined,peer,null,true,now,s,agg([0])),undefined)
  for (const senderTimestampMs of [undefined, null, 0, 'bad', Infinity]) {
    const invalid={...vote('invalid'),senderTimestampMs}
    assert.equal(pollChoice(invalid,poll,peer,null,true,now,new Set(),agg([0])),undefined)
  }
  const old=vote('v7'); old.senderTimestampMs=Date.now()-300000
  assert.equal(pollChoice(old,poll,peer,null,true,now,s,agg([0])),undefined)
  assert.equal(pollChoice(vote('v8'),poll,peer,null,true,now,s,agg([2])),'/always t')
}

// An explicit quote must never fall through to a different pending card.
for (const [answer, expected] of [['yes','/approve'],['no','/deny']]) {
  const reply={...msg,key:{id:'expired-'+answer,remoteJid:peer,fromMe:true},
    message:{extendedTextMessage:{text:answer,contextInfo:{stanzaId:'expired'}}}}
  assert.equal(command(reply,peer,null,true,now,seen,quotes,()=>'new-card'),expected)
}
