// usage: node multi.js ch outprefix t1,t2,...  (one browser, many frames)
const {chromium}=require('playwright');
(async()=>{const [,, id, pre, ts]=process.argv;const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1920}});
p.on('pageerror',e=>console.log('PAGEERR',e.message));
await p.goto('file://'+process.cwd()+'/index.html');await p.evaluate(id=>window.load(id),id);
for(const t of ts.split(',')){await p.evaluate(t=>window.draw(t),+t);await p.screenshot({path:`${pre}_${t}.png`});}
await b.close();})();
