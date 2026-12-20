const {chromium}=require('playwright');const fs=require('fs');
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1920}});
await p.goto('file://'+process.cwd()+'/index.html');let out='';
for(const id of ['ch1','ch2','ch3']){await p.evaluate(id=>window.load(id),id);const all=new Set();
 for(const t of [0.5,3,6,9,12,15.5]){await p.evaluate(t=>window.draw(t),t);
  (await p.evaluate(()=>[...document.querySelectorAll('svg text')].map(e=>e.textContent.replace(/\s+/g,' ').trim()).filter(Boolean))).forEach(s=>all.add(s));}
 out+=`## ${id}\n`+[...all].join('\n')+'\n\n';}
fs.writeFileSync('onscreen_text.txt',out);await b.close();
const bad=out.match(/[\u2013\u2014\u201c\u201d\u2018\u2019]/g);console.log('lines',out.split('\n').length,'bad dashes/curly quotes:',bad);})();
