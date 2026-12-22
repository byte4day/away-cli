// Run via make_art.py. The transcript comes from the local controller.
const {createCanvas,loadImage}=require('@napi-rs/canvas')
const fs=require('node:fs')
const {spawn}=require('node:child_process')
const {once}=require('node:events')
const sessions=JSON.parse(fs.readFileSync(0,'utf8'))
const ink='#131416', cream='#fff5e2', orange='#ff713a', amber='#ffba59'
const mono='"DejaVu Sans Mono"', sans='"Liberation Sans"'
function type(c,str,x,y,size,color=cream,font=sans,weight=700){
  c.fillStyle=color
  c.font=weight+' '+size+'px '+font
  c.textBaseline='middle'
  c.fillText(str,x,y)
}
function box(c,x,y,w,h,r,color){
  c.beginPath()
  c.roundRect(x,y,w,h,r)
  c.fillStyle=color
  c.fill()
}
function line(c,points,color,w){
  c.beginPath()
  for(const [x,y] of points)c.lineTo(x,y)
  c.lineWidth=w
  c.strokeStyle=color
  c.lineCap='round'
  c.lineJoin='round'
  c.stroke()
}
function circle(c,x,y,r,col){
  c.beginPath()
  c.arc(x,y,r,0,Math.PI*2)
  c.fillStyle=col
  c.fill()
}
const clamp=v=>Math.max(0,Math.min(1,v))
const ease=v=>.5-.5*Math.cos(Math.PI*clamp(v))
let outside,desk,logo
function hero(c,t){
  // The photo is an unmoving backdrop. Only the route and notification move.
  c.drawImage(outside,500,0,940,482)
  c.fillStyle=ink
  c.beginPath()
  c.moveTo(0,0); c.lineTo(735,0); c.lineTo(554,480); c.lineTo(0,480)
  c.fill()
  c.drawImage(logo,43,52,137,137)
  type(c,'Away',187,117,115)
  box(c,508,91,93,56,12,'#362821')
  type(c,'CLI',522,119,35,orange,mono)
  type(c,'Approve agent actions',65,245,49)
  type(c,'from WhatsApp.',65,303,49,amber)
  // A terminal prompt, a phone, and a two-way signal.
  box(c,67,383,53,37,7,cream)
  box(c,70,386,47,31,5,ink)
  line(c,[[79,395],[85,401],[79,407]],cream,3)
  line(c,[[91,407],[100,407]],cream,3)
  box(c,469,376,31,50,7,cream)
  box(c,472,379,25,44,5,ink)
  line(c,[[481,418],[488,418]],cream,2)
  for(let x=144;x<456;x+=14)circle(c,x,401,2,'#63605a')
  const q=t/6
  const done=q>.53
  const pos=done?1-ease((q-.55)/.32):ease((q-.04)/.34)
  const x=144+294*pos
  const color=done?'#9ce5af':orange
  for(let i=1;i<=5;i++)circle(c,x+(done?1:-1)*i*5*Math.sin(pos*Math.PI),401,7-i,color)
  circle(c,x,401,7,color)
  const show=clamp((q-.28)*12)*clamp((.94-q)*12)
  if(show>0){
    c.save()
    c.globalAlpha=show
    const y=32+Math.round((1-show)*16)
    box(c,826,y,287,76,22,ink)
    circle(c,866,y+38,19,color)
    if(done)line(c,[[857,y+38],[864,y+45],[876,y+31]],ink,4)
    else type(c,'?',858,y+38,28,ink)
    type(c,done?'Approved':'Run pwd?',903,y+38,32)
    c.restore()
  }
}
function demo(c,t){
  const n=Math.floor(t/7)%2, sec=t%7, run=sessions[n]
  const result=sec>=4.75, accent=n?orange:'#99e2b6'
  c.drawImage(desk,-237,0,800,513)
  box(c,360,0,840,510,0,ink)
  c.drawImage(logo,390,18,72,72)
  type(c,'Away',468,55,34)
  type(c,'LOCAL CHECK',902,54,23,'#bdbdbb',mono)
  for(let i=0;i<2;i++)circle(c,1095+i*22,54,6,i===n?amber:'#504e4b')
  box(c,400,104,756,2,0,'#37383a')
  const initial='away check --local'
  const typed=(str,start,duration)=>str.slice(0,Math.ceil(str.length*clamp((sec-start)/duration)))
  const cursor=sec%0.7<.42?'_':''
  type(c,'$',408,158,32,orange,mono)
  type(c,typed(initial,0,.9)+(sec<1?cursor:''),448,158,32,cream,mono)
  if(sec>1){
    box(c,406,201,738,113,13,'#282829')
    box(c,406,201,6,113,3,result?accent:amber)
    type(c,run.card,435,234,29,amber,mono)
    type(c,run.command.replace(/[_`]/g,''),435,279,30,cream,mono)
  }
  if(sec>2){
    type(c,'>',408,363,32,orange,mono)
    type(c,typed(run.reply,2.25,1.65)+(sec<4.3?cursor:''),448,363,32,cream,mono)
  }
  if(sec>=4.3)type(c,run.confirmation,408,418,28,'#b3b6b9',mono,400)
  if(result)type(c,run.result,408,464,31,accent,mono)
  box(c,360,505,840*sec/7,5,0,accent)
}
function chat(c,t){
  const poll=sessions[2], green='#71e6ba'
  box(c,0,0,1080,510,0,'#101b1c')
  const selected=t>=3.5
  c.drawImage(logo,44,38,78,78)
  type(c,'WhatsApp',50,176,51)
  type(c,'approval',50,232,51,green)
  type(c,'SIMULATION',53,301,23,'#adb9b6',mono)
  const steps=['Read the card','Check the ID','Tap Approve','Decision sent']
  const index=t<1.5?0:t<2.5?1:t<3.7?2:3
  type(c,'0'+(index+1),52,421,26,green,mono)
  type(c,steps[index],110,421,30)
  for(let i=0;i<4;i++)box(c,52+i*79,463,70,5,2,index>=i?green:'#364342')
  box(c,406,30,631,120,24,'#233334')
  type(c,'Approval required',438,68,32,cream)
  type(c,poll.token,753,68,29,green,mono)
  type(c,'Run a command',438,115,28,'#c7d1ce')
  type(c,'pwd',681,115,28,cream,mono)
  const appear=ease((t-.65)/.45)
  if(!appear)return
  c.save()
  c.globalAlpha=appear
  c.translate(0,Math.round(22*(1-appear)))
  box(c,406,164,631,245,24,'#233334')
  type(c,poll.name,438,204,30)
  poll.options.forEach(([name],i)=>{
    const y=257+i*56, chosen=i===0 && selected
    circle(c,451,y,14,chosen?green:'#9aadaa')
    if(chosen)line(c,[[444,y],[449,y+5],[458,y-5]],ink,3)
    else circle(c,451,y,11,'#233334')
    type(c,name.slice(name.indexOf(' ')+1),488,y,29,chosen?green:cream)
    box(c,488,y+21,500,5,2,'#435454')
    if(chosen)box(c,488,y+21,500*ease((t-3.5)/.55),5,2,green)
  })
  if(t>2.35 && t<4.2){
    const p=ease((t-2.35)/1.1)
    c.globalAlpha=clamp((t-2.35)*5)*clamp((4.2-t)*2)
    const x=925-474*p,y=443-186*p
    circle(c,x,y,26+18*ease((t-3.5)/.5),'#ffffff40')
    circle(c,x,y,10,'white')
  }
  c.restore()
  if(t>4.15){
    c.globalAlpha=ease((t-4.15)/.35)
    box(c,503,425,534,61,18,'#175946')
    type(c,'Approval sent '+poll.token,534,456,28,cream,mono)
    c.globalAlpha=1
  }
}
async function render(name,w,h,seconds,still,draw){
  const canvas=createCanvas(w,h),c=canvas.getContext('2d')
  draw(c,still)
  fs.writeFileSync(name+'.png',canvas.toBuffer('image/png'))
  const ff=spawn('ffmpeg',['-v','error','-y','-f','rawvideo','-pixel_format','rgba','-video_size',w+'x'+h,
    '-framerate','12','-i','-','-filter_complex',
    '[0:v]split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle',
    '-loop','0',name+'.gif'],{stdio:['pipe','ignore','inherit']})
  const exit=once(ff,'close')
  for(let frame=0;frame<seconds*12;frame++){
    draw(c,frame/12)
    if(!ff.stdin.write(Buffer.from(canvas.data())))await once(ff.stdin,'drain')
  }
  ff.stdin.end()
  if((await exit)[0]!==0)throw Error('ffmpeg failed')
}
async function main(){
  ;[outside,desk,logo]=await Promise.all(['outside.jpg','desk.jpg','logo.svg'].map(f=>loadImage(f)))
  const icon=createCanvas(512,512)
  icon.getContext('2d').drawImage(logo,0,0,512,512)
  fs.writeFileSync('logo.png',icon.toBuffer('image/png'))
  await render('banner',1280,480,6,4,hero)
  await render('demo',1200,510,14,5.5,demo)
  await render("poll",1080,510,6,5,chat)
}
main().catch(e=>{console.error(e);process.exitCode=1})
