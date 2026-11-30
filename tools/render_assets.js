// 用法：node render_assets.js OUTDIR/public   生成 full.pdf、glance.pdf、glance.png；速览超过一页时自动缩放（最小 0.72），仍超过才报提示
const {chromium}=require('playwright');const path=require('path');
(async()=>{const dir=path.resolve(process.argv[2]);const u=f=>'file://'+path.join(dir,f);const b=await chromium.launch();
let p=await b.newPage();await p.goto(u('page.html'));await p.emulateMedia({media:'print'});
await p.evaluate(()=>document.querySelectorAll('details').forEach(d=>d.open=true));
await p.pdf({path:path.join(dir,'full.pdf'),format:'A4',margin:{top:'12mm',bottom:'12mm',left:'12mm',right:'12mm'},printBackground:true});
p=await b.newPage();await p.goto(u('glance.html'));await p.waitForTimeout(300);
let pages=0,scale=1;
for(const sc of [1,0.92,0.85,0.78,0.72]){scale=sc;const buf=await p.pdf({path:path.join(dir,'glance.pdf'),format:'A4',printBackground:true,scale:sc});
pages=(buf.toString('latin1').match(/\/Type\s*\/Page[^s]/g)||[]).length;if(pages<=1)break;}
if(pages>1)console.log('提示：一页速览缩到 '+scale+' 仍有 '+pages+' 页，请精简要点或快讯');else if(scale<1)console.log('提示：一页速览按 '+scale+' 缩放后排进一页');
p=await b.newPage({viewport:{width:390,height:800},deviceScaleFactor:2});await p.goto(u('glance.html'));await p.waitForTimeout(300);
await p.screenshot({path:path.join(dir,'glance.png'),fullPage:true});
await b.close();console.log('完成：full.pdf glance.pdf glance.png，速览 '+pages+' 页')})();
