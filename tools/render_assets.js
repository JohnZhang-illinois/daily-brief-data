// 用法：node render_assets.js OUTDIR/public   生成 full.pdf、glance.pdf、glance.png；速览超过一页时先缩放（最小 0.8）再逐条裁掉末尾的快讯/要闻，直到一页；裁了什么会打印提示
const {chromium}=require('playwright');const path=require('path');
(async()=>{const dir=path.resolve(process.argv[2]);const u=f=>'file://'+path.join(dir,f);const b=await chromium.launch();
let p=await b.newPage();await p.goto(u('page.html'));await p.emulateMedia({media:'print'});
await p.evaluate(()=>document.querySelectorAll('details').forEach(d=>d.open=true));
await p.pdf({path:path.join(dir,'full.pdf'),format:'A4',margin:{top:'12mm',bottom:'12mm',left:'12mm',right:'12mm'},printBackground:true});
p=await b.newPage();await p.goto(u('glance.html'));await p.waitForTimeout(300);
const count=async sc=>{const buf=await p.pdf({path:path.join(dir,'glance.pdf'),format:'A4',printBackground:true,scale:sc});return (buf.toString('latin1').match(/\/Type\s*\/Page[^s]/g)||[]).length;};
let pages=0,scale=1,trimmed=0;
for(const sc of [1,0.92,0.85,0.8]){scale=sc;pages=await count(sc);if(pages<=1)break;}
// 仍超一页：按 0.8 逐条裁掉最长栏目末尾的快讯，再裁要闻（每栏至少留 1 条要闻），直到一页或无可裁
while(pages>1&&trimmed<60){const ok=await p.evaluate(()=>{const uls=[...document.querySelectorAll('.gl h2+ul')];let best=null,n=0;
for(const u of uls){const c=u.querySelectorAll('li').length;if(c>n){n=c;best=u;}}if(!best||n<=1)return false;
const f=[...best.querySelectorAll('li.f')];const li=f.length?f[f.length-1]:[...best.querySelectorAll('li')].pop();if(!li||best.querySelectorAll('li').length<=1)return false;li.remove();return true;});
if(!ok)break;trimmed++;pages=await count(scale);}
if(pages>1)console.log('提示：一页速览缩到 '+scale+' 并裁掉 '+trimmed+' 条后仍有 '+pages+' 页');
else if(trimmed)console.log('提示：一页速览按 '+scale+' 缩放并裁掉 '+trimmed+' 条快讯/要闻后排进一页');
else if(scale<1)console.log('提示：一页速览按 '+scale+' 缩放后排进一页');
p=await b.newPage({viewport:{width:390,height:800},deviceScaleFactor:2});await p.goto(u('glance.html'));await p.waitForTimeout(300);
await p.screenshot({path:path.join(dir,'glance.png'),fullPage:true});
await b.close();console.log('完成：full.pdf glance.pdf glance.png，速览 '+pages+' 页')})();
