
{
  const fold=(box,head,keep)=>{
    const body=document.createElement('div');body.className='ibody';
    [...box.children].forEach(c=>{if(c!==head&&!keep.includes(c))body.appendChild(c)});
    if(!body.children.length)return;
    box.appendChild(body);body.hidden=true;
    head.classList.add('itog');head.setAttribute('role','button');head.tabIndex=0;head.setAttribute('aria-expanded','false');
    const t=()=>{body.hidden=!body.hidden;head.setAttribute('aria-expanded',!body.hidden)};
    head.addEventListener('click',t);head.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();t()}});
    box._open=o=>{body.hidden=!o;head.setAttribute('aria-expanded',o)};
  };
  document.querySelectorAll('.it').forEach(it=>{const h=it.querySelector('h4');fold(it,h,[...it.querySelectorAll(':scope>.meta,:scope>.why')])});
  document.querySelectorAll('.th').forEach(th=>{const h=th.querySelector('h4');fold(th,h,[])});
}
{
  const ids=[...document.querySelectorAll('section.sec')].map(s=>s.id);
  const secs={};
  ids.forEach(id=>{
    const sec=document.getElementById(id);if(!sec)return;
    const h=sec.querySelector('h2');
    const body=document.createElement('div');body.className='secbody';body.id=id+'-body';
    while(h.nextSibling)body.appendChild(h.nextSibling);
    sec.appendChild(body);
    h.classList.add('tog');h.setAttribute('role','button');h.tabIndex=0;h.setAttribute('aria-controls',body.id);
    const ch=document.createElement('span');ch.className='chev';ch.textContent='›';h.appendChild(ch);
    const set=o=>{h.setAttribute('aria-expanded',o);body.hidden=!o;document.dispatchEvent(new Event('secchange'))};
    set(true);
    h.addEventListener('click',()=>set(body.hidden));
    h.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();set(body.hidden)}});
    secs[id]=set;
  });
  window.__secs=secs;
  // 要点里的 #N：展开所在板块，再定位到该条
  document.querySelectorAll('a[href^="#i"]').forEach(a=>a.addEventListener('click',e=>{
    const t=document.querySelector(a.getAttribute('href'));if(!t)return;
    e.preventDefault();
    const sec=t.closest('section');if(sec&&secs[sec.id])secs[sec.id](true);
    t.scrollIntoView({block:'start'});
  }));
}
{
  const D=window.__toc;
  const side=document.getElementById('side'),bg=document.getElementById('sidebg'),mb=document.getElementById('mbtn'),mcur=document.getElementById('mcur'),grid=document.querySelector('.grid');
  const secs=window.__secs||{};const wide=()=>matchMedia('(min-width:1000px)').matches;
  const visible=el=>el&&el.offsetParent!==null;
  const count=el=>{const h=el.querySelector('h2 small');const m=h&&h.textContent.match(/\d+\s*条/);return m?m[0]:''};
  let cur='lead',curItem='';
  const esc=t=>t.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const render=()=>{
    let h='<div class="hd"><b>本期目录</b><button class="fold" id="fold" aria-label="收起或展开目录">'+(grid.classList.contains('folded')?'目录 ›':'‹ 收起')+'</button><button class="x" id="sx">关闭</button></div><button class="all" id="xall">'+(window.__allOpen?'全部收起':'全部展开')+'</button><ol>';
    D.forEach(([id,name])=>{const el=document.getElementById(id);if(!visible(el))return;
      const body=document.getElementById(id+'-body');const open=body&&!body.hidden;
      h+='<li class="'+(id===cur?'cur ':'')+(open?'open':'')+'"><a href="#'+id+'" data-go="'+id+'"><span>'+esc(name)+'</span><small>'+esc(count(el))+'</small></a>';
      if(open&&id===cur){const its=[...body.querySelectorAll('.it')];if(its.length){h+='<div class="subs">'+its.map(it=>'<a href="#'+it.id+'" data-item="'+it.id+'" class="'+(it.id===curItem?'cur':'')+'">'+esc(it.querySelector('h4').textContent)+'</a>').join('')+'</div>'}}
      h+='</li>'});
    h+='</ol><div class="prog"><i id="pg"></i></div>';
    side.innerHTML=h;
    const cn=(D.find(d=>d[0]===cur)||D[0])[1];mcur.textContent='· '+cn;
    document.getElementById('fold').onclick=()=>{grid.classList.toggle('folded');try{localStorage.setItem('fold',grid.classList.contains('folded')?'1':'')}catch(e){}render()};
    document.getElementById('sx').onclick=close;
    document.getElementById('xall').onclick=()=>{const o=!window.__allOpen;window.__allOpen=o;Object.values(secs).forEach(f=>f(true));document.querySelectorAll('.it,.th').forEach(b=>b._open&&b._open(o));render()};
    progress();
  };
  const open=()=>{side.classList.add('on');bg.hidden=false;mb.setAttribute('aria-expanded','true')};
  const close=()=>{side.classList.remove('on');bg.hidden=true;mb.setAttribute('aria-expanded','false')};
  mb.onclick=()=>side.classList.contains('on')?close():open();bg.onclick=close;
  side.addEventListener('click',e=>{const a=e.target.closest('a');if(!a)return;e.preventDefault();
    const id=a.dataset.go,it=a.dataset.item;
    if(id){if(secs[id])secs[id](true);document.getElementById(id).scrollIntoView({block:'start'})}
    if(it){document.getElementById(it).scrollIntoView({block:'start'})}
    if(!wide())close();});
  const progress=()=>{const pg=document.getElementById('pg');if(!pg)return;const m=document.documentElement.scrollHeight-innerHeight;pg.style.width=(m>0?Math.min(100,scrollY/m*100):0)+'%'};
  const track=()=>{const y=innerHeight*0.3;let c='lead',ci='';
    D.forEach(([id])=>{const el=document.getElementById(id);if(!visible(el))return;if(id==='mkts'&&wide())return;if(el.getBoundingClientRect().top<y)c=id});
    document.querySelectorAll('.it').forEach(it=>{if(visible(it)&&it.getBoundingClientRect().top<y)ci=it.id});
    if(c!==cur||ci!==curItem){cur=c;curItem=ci;render()}else progress()};
  let raf=0;addEventListener('scroll',()=>{if(!raf)raf=requestAnimationFrame(()=>{raf=0;track()})},{passive:true});
  addEventListener('resize',()=>{if(wide())close();render()});
  document.addEventListener('secchange',render);
  try{if(localStorage.getItem('fold'))grid.classList.add('folded')}catch(e){}
  render();track();
}
{
  const secs=[...document.querySelectorAll('section.sec')].map(s=>s.id);
  const btns=document.querySelectorAll('.seg button[data-f]');
  const apply=f=>{
    document.querySelectorAll('[data-r]').forEach(e=>e.classList.toggle('fhide',f!=='all'&&e.dataset.r!==f));
    secs.forEach(id=>{const s=document.getElementById(id);if(!s)return;
      const tagged=[...s.querySelectorAll('[data-r]')];
      const any=!tagged.length||tagged.some(e=>!e.classList.contains('fhide'))||[...s.querySelectorAll('.secbody > *')].some(e=>!e.dataset.r&&!e.querySelector('[data-r]')&&e.tagName!=='P');
      s.classList.toggle('fhide',f!=='all'&&!tagged.some(e=>!e.classList.contains('fhide')));
    });
    btns.forEach(b=>b.setAttribute('aria-pressed',b.dataset.f===f));
    try{localStorage.setItem('f',f)}catch(e){}
    document.dispatchEvent(new Event('secchange'));
  };
  btns.forEach(b=>b.addEventListener('click',()=>apply(b.dataset.f)));
  let f='all';try{f=localStorage.getItem('f')||'all'}catch(e){}
  apply(f);
}
{
  const n=[...document.querySelectorAll('main.g-main, #lead')].map(e=>e.innerText).join('').replace(/\s/g,'').length;
  const el=document.getElementById('rt');if(el)el.textContent='默认展开约 '+Math.max(1,Math.round(n/400))+' 分钟读完';
}
