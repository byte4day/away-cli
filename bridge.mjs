import makeWASocket, {useMultiFileAuthState, DisconnectReason, jidNormalizedUser, getAggregateVotesInPollMessage} from 'baileys'
import pino from 'pino'
import qr from 'qrcode-terminal'
import {homedir} from 'node:os'
import {mkdir} from 'node:fs/promises'
import {createInterface} from 'node:readline'
import {command, pollChoice} from './filter.mjs'

process.umask(0o077)
const [owner,wav,enabled,clip]=process.argv.slice(2)
const hold=Math.min(60,Number(clip)||10)*1000   // stay on the call until the alert has played
const self=owner==='self'
if (!self && !/^[1-9]\d{6,14}$/.test(owner)) throw Error('Use country code and digits only')
const voip=enabled==='True' ? await import('baileys-voip') : null
if (voip) await import('node-datachannel')
const auth=homedir()+'/.local/share/away/auth'
await mkdir(auth,{recursive:true,mode:0o700})
const {state,saveCreds}=await useMultiFileAuthState(auth)
const quotes=new Map(), pending=new Set()
const seen=new Set(), since=Math.floor(Date.now()/1000)
const recent=[]
// The live progress message: edited in place; WhatsApp allows edits for 15 minutes.
let progress=null          // {key: delivered message key, at}
const EDIT_WINDOW=13*60*1000
const polls=new Map()      // poll message id -> {token, verbs, message}
const cardSent=new Map()   // token -> unix seconds when its first card was delivered
// A plain yes/no applies only when exactly one approval is open and its card went out first.
const fallback=ts=>{
  if(pending.size!==1)return
  const [token]=pending
  const sent=cardSent.get(token)
  return sent!==undefined && ts>=sent ? token : undefined
}
// Send texts and voice notes one at a time so they arrive in order.
let outbox=Promise.resolve()
const send=(content,token)=>{
  const result=outbox.then(()=>{
    // An earlier send may have blocked until after the decision or timeout.
    if(token && !pending.has(token))return
    if(!socket || !connected)throw Error('Not connected')
    return typeof content==='function' ? content(socket) : socket.sendMessage(peer,content)
  })
  outbox=result.catch(()=>{})
  return result
}
setInterval(()=>{
  const oldest=Date.now()-250000
  while(recent.length && recent[0].time<oldest)seen.delete(recent.shift().id)
},60000).unref()
const emit=obj=>process.stdout.write(JSON.stringify(obj)+'\n')
const log=err=>console.error('WhatsApp:',err.message)
let socket,peer,lid,calls,active,connected=false,closing=false
let saving=Promise.resolve()
const queue=[], inflight=new Set()
async function connect(){
  // getMessage hands Baileys our own polls back, so it can decrypt votes on them.
  const s=makeWASocket({auth:state,logger:pino({level:'silent'}),markOnlineOnConnect:false,
    getMessage:async key=>polls.get(key.id)?.message})
  socket=s
  calls=voip?.createCallManager(s)
  s.ev.on('creds.update',()=>{saving=saving.then(()=>saveCreds()).catch(log)})
  s.ev.on('connection.update',async ({qr:code,connection,lastDisconnect})=>{
    if(s!==socket)return
    if(code)qr.generate(code,{small:true},str=>console.error(str))
    if(connection==='close'){
      if(closing)return
      socket=null
      connected=false
      cancel(active?.token)
      if(lastDisconnect?.error?.output?.statusCode===DisconnectReason.loggedOut)process.exit(1)
      console.error('Disconnected. Retrying…')
      setTimeout(connect,3000)
    }
    if(connection==='open'){
      const me=jidNormalizedUser(s.user.id)
      const target=self?me:owner+'@s.whatsapp.net'
      if(!self && target===me)throw Error('Use self for the paired number. Calls need another account.')
      let mapped=self ? s.user.lid : null
      if(!self){
        const [lookup]=await s.onWhatsApp(target)
        if(!lookup?.exists)throw Error('Owner number is unavailable')
        mapped=lookup.lid
      }
      mapped ||= await s.signalRepository?.lidMapping?.getLIDForPN?.(target)
      if(s!==socket)return
      peer=target
      lid=mapped ? jidNormalizedUser(mapped) : null
      if(!lid)console.error('No linked ID yet. Messages with unverified IDs will be ignored.')
      connected=true
      emit({type:'ready'})
      // Cards and their polls are re-sent by the controller after a reconnect.
      for(const job of queue.splice(0))if(!((job.type==='text' || job.type==='poll') && job.token))dispatch(job)
    }
  })
  s.ev.on('messages.update',updates=>{
    if(s!==socket || !connected)return
    for(const {key,update} of updates){
      const poll=key?.id && polls.get(key.id)
      for(const vote of (poll && update?.pollUpdates) || []){
        const text=pollChoice(vote,poll,peer,lid,self,since,seen,getAggregateVotesInPollMessage)
        if(text){
          recent.push({id:vote.pollUpdateMessageKey.id,time:Date.now()})
          emit({type:'command',text})
        }
      }
    }
  })
  s.ev.on('messages.upsert',({type,messages})=>{
    if(s!==socket || !connected || (type!=='notify' && !(self && type==='append')))return
    for(const msg of messages){
      const text=command(msg,peer,lid,self,since,seen,quotes,fallback)
      if(text){
        recent.push({id:msg.key.id,time:Date.now()})
        emit({type:'command',text})
      }
    }
  })
}
function cancel(token){
  if(active && active.token===token){
    const old=active
    active=null
    if(old.call)Promise.resolve(old.call.hangup()).catch(log)
  }
}
async function dial(job){
  if(active || !calls || self || !pending.has(job.token))return
  const current=active={token:job.token}
  const who='+'+peer.split('@')[0]
  try{
    console.error(`Call: ringing ${who}…`)
    const call=current.call=await calls.place(peer)
    if(active!==current)return await call.hangup()
    try{
      await voip.entersState(call,voip.CallStatus.Active,30000)
    }catch(err){
      console.error(`Call: ${who} did not answer within 30s (${err.message}).`)
      return
    }
    if(active!==current)return console.error('Call: request was answered in chat. Hanging up.')
    console.error(`Call: ${who} answered. Playing the alert.`)
    const player=voip.createAudioPlayer()
    call.subscribe(player)
    player.play(voip.createAudioResource(wav))
    await new Promise(resolve=>setTimeout(resolve,hold))
    console.error('Call: alert played. Hanging up.')
  }catch(err){
    console.error(`Call: could not call ${who}: ${err.message}`)
  }finally{cancel(job.token)}
}
async function dispatch(job){
  try{
    if(job.type==='cancel'){
      pending.delete(job.token)
      cardSent.delete(job.token)
      for(const [key,value] of quotes)if(value===job.token)quotes.delete(key)
      for(const [key,value] of polls)if(value.token===job.token)polls.delete(key)
      cancel(job.token)
      for(let i=queue.length-1;i>=0;i--)if(queue[i].token===job.token)queue.splice(i,1)
      return
    }
    if((job.type==='text' || job.type==='poll') && job.token)pending.add(job.token)
    if(!connected){
      // Only the newest progress state is worth sending after a reconnect.
      if(job.type==='progress')for(let i=queue.length-1;i>=0;i--){
        if(queue[i].type!=='progress')continue
        if(queue[i].final)break
        queue.splice(i,1)
      }
      queue.push(job)
      return
    }
    if(job.type==='call')return await dial(job)
    if(job.type==='progress'){
      // Resolve the edit target inside the same FIFO as cards and answers.
      await send(async s=>{
        const current=progress
        progress=null
        if(current && Date.now()-current.at<EDIT_WINDOW){
          try{
            await s.sendMessage(peer,{text:job.text,edit:current.key})
            if(!job.final)progress=current
            return
          }catch(err){
            log(err)
            if(s!==socket || !connected)return
          }
        }
        const sent=await s.sendMessage(peer,{text:job.text})
        if(!job.final && sent?.key)progress={at:Date.now(),key:sent.key}
      })
      return
    }
    if(job.type==='poll'){
      if(job.token && !pending.has(job.token))return
      const result=await send({poll:{name:job.name,values:job.options.map(o=>o[0]),selectableCount:1}},job.token)
      const id=result?.key?.id
      if(!id || !result.message)return
      if(job.token && !pending.has(job.token))return
      // Only the newest controls poll stays active.
      if(!job.token)for(const [key,value] of polls)if(!value.token)polls.delete(key)
      polls.set(id,{token:job.token||null,verbs:job.options.map(o=>o[1]),message:result.message})
      if(job.token)quotes.set(id,job.token)
      return
    }
    if(job.type==='audio'){
      if(job.token && !pending.has(job.token))return
      const audio=Buffer.from(job.audio,'base64')
      await send({audio,mimetype:'audio/ogg; codecs=opus',ptt:true},job.token)
    }else if(job.type==='text'){
      const result=await send({text:job.text},job.token)
      const id=result?.key?.id
      if(id && job.token && pending.has(job.token)){
        quotes.set(id,job.token)
        if(!cardSent.has(job.token))cardSent.set(job.token,Math.floor(Date.now()/1000))
      }
    }
  }catch(err){log(err)}
}
// On stdin close: deliver what is in flight, save credentials, then leave cleanly.
async function shutdown(){
  if(closing)return
  closing=true
  setTimeout(()=>process.exit(),8000).unref()
  cancel(active?.token)
  await Promise.allSettled([...inflight])
  await new Promise(resolve=>setTimeout(resolve,300))
  await saving
  try{socket?.end?.(undefined)}catch(err){log(err)}
  process.exit()
}
createInterface({input:process.stdin}).on('line',line=>{
  const job=JSON.parse(line)
  const task=dispatch(job)
  if(job.type!=='call'){inflight.add(task);task.finally(()=>inflight.delete(task))}
}).on('close',shutdown)
await connect()
