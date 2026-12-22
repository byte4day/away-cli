// The only sender Away accepts: the paired self-chat, or the owner's direct chat.
export function trusted(k, peer, lid, self, seen) {
  if (typeof k?.id!=='string' || !k.id || seen.has(k.id) || k.fromMe!==self) return false
  // An alternate ID cannot override a conflicting primary identity.
  const matches = jid => jid===peer || Boolean(lid && jid===lid)
  return matches(k.remoteJid) && !(k.remoteJidAlt && !matches(k.remoteJidAlt))
}

// fallback(ts) names the single approval a plain yes/no can safely mean, or nothing.
export function command(msg, peer, lid, self, since, seen, quotes=new Map(), fallback=()=>undefined) {
  const k = msg?.key
  if (!trusted(k, peer, lid, self, seen)) return
  const ts = Number(msg.messageTimestamp)
  if (!Number.isFinite(ts) || ts < since || Math.abs(Date.now()/1000-ts)>120) return
  let text=msg.message?.conversation || msg.message?.extendedTextMessage?.text
  if (typeof text!=='string') return
  if (!text.startsWith('/')) {
    const ref=msg.message?.extendedTextMessage?.contextInfo?.stanzaId
    const answer=text.trim().toLowerCase().replace(/[.!]+$/,'')
    if (!/^(yes|y|no|n)$/.test(answer)) return
    // A stale or unrelated quote is never an answer to another card.
    const token=ref == null ? fallback(ts) : quotes.get(ref)
    // Without a token the controller explains how to answer instead of guessing.
    text=(answer[0]==='y'?'/approve':'/deny')+(token?' '+token:'')
  }
  seen.add(k.id)
  return text
}

// A poll vote becomes the command of the single option picked, from a trusted voter only.
// aggregate is Baileys' getAggregateVotesInPollMessage.
export function pollChoice(update, poll, peer, lid, self, since, seen, aggregate) {
  const k = update?.pollUpdateMessageKey
  if (!poll || !trusted(k, peer, lid, self, seen)) return
  const ms = Number(update.senderTimestampMs)
  if (!Number.isFinite(ms) || ms <= 0 || ms/1000 < since || Math.abs(Date.now()-ms) > 120000) return
  const picked = aggregate({message: poll.message, pollUpdates: [update]})
    .slice(0, poll.verbs.length).flatMap((option, i) => option.voters.length ? [i] : [])
  if (picked.length !== 1) return   // a removed vote, or more than one option
  seen.add(k.id)
  return poll.verbs[picked[0]]
}
