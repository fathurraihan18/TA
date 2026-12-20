// usage: node render.js ch1 [fps=30] [dur=16]
const {chromium}=require('playwright');const fs=require('fs');
(async()=>{const [,, id, fpsA, durA]=process.argv;const fps=+fpsA||30, dur=+durA||16, N=fps*dur;
const dir=`frames/${id}`;fs.mkdirSync(dir,{recursive:true});
const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1920},deviceScaleFactor:1});
p.on('pageerror',e=>console.log('PAGEERR',e.message));
await p.goto('file://'+process.cwd()+'/index.html');await p.evaluate(id=>window.load(id),id);
const ev=await p.evaluate(id=>window.getEvents(id),id);fs.writeFileSync(`events_${id}.json`,JSON.stringify(ev));
const t0=Date.now();
for(let i=0;i<N;i++){const t=i/fps;await p.evaluate(t=>window.draw(t),t);await p.screenshot({path:`${dir}/${String(i).padStart(4,'0')}.png`});
 if(i%60==0)console.log(id,i,N,((Date.now()-t0)/1000).toFixed(0)+'s');}
await b.close();console.log(id,'done');})();
