const {chromium}=require('playwright');
(async()=>{const [,, id, t, out]=process.argv;const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1920}});
p.on('pageerror',e=>console.log('PAGEERR',e.message));p.on('console',m=>{if(m.type()==='error')console.log('CONSOLE',m.text())});
await p.goto('file://'+process.cwd()+'/index.html');await p.evaluate(id=>window.load(id),id);await p.evaluate(t=>window.draw(t),+t);
await p.screenshot({path:out});await b.close();})();
