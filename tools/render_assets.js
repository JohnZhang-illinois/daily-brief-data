// 用法：node render_assets.js OUTDIR/public   生成 full.pdf、glance.pdf、glance.png；速览超过一页时报提示
const {chromium}=require('playwright');const path=require('path');
(async()=>{const dir=path.resolve(process.argv[2]);const u=f=>'file://'+path.join(dir,f);const b=await chromium.launch();
let p=await b.newPage();await p.goto(u('page.html'));await p.emulateMedia({media:'print'});
await p.evaluate(()=>document.querySelectorAll('details').forEach(d=>d.open=true));
await p.pdf({path:path.join(dir,'full.pdf'),format:'A4',margin:{top:'12mm',bottom:'12mm',left:'12mm',right:'12mm'},printBackground:true});
p=await b.newPage();await p.goto(u('glance.html'));await p.waitForTimeout(300);
const buf=await p.pdf({path:path.join(dir,'glance.pdf'),format:'A4',printBackground:true});
const pages=(buf.toString('latin1').match(/\/Type\s*\/Page[^s]/g)||[]).length;
if(pages>1)console.log('提示：一页速览排成了 '+pages+' 页，请精简要点或快讯');
p=await b.newPage({viewport:{width:390,height:800},deviceScaleFactor:2});await p.goto(u('glance.html'));await p.waitForTimeout(300);
await p.screenshot({path:path.join(dir,'glance.png'),fullPage:true});
await b.close();console.log('完成：full.pdf glance.pdf glance.png，速览 '+pages+' 页')})();
