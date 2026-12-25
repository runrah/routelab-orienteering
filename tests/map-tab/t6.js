const T=require('./t.js');(async()=>{const p=await T.start();const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,500));
const btn=(t,r='body')=>p.evaluate(([t,r])=>{const b=[...document.querySelectorAll(r+' button')].find(b=>b.textContent.startsWith(t)&&b.offsetParent);if(!b)return false;b.click();return true},[t,r]);const W=ms=>p.waitForTimeout(ms);
await p.open(process.argv[2]);await W(800);
await p.evaluate(()=>__wcdTest.auto(0,1));await p.waitForFunction(()=>!__wcdTest.busy()&&__wcdTest.routes().length,null,{timeout:30000});
const r0=await p.evaluate(()=>__wcdTest.routes());console.log('routes',r0.map(r=>[r.time,r.dist,r.invalid]));
// forbidden area drawn over the middle of the fastest route
await p.evaluate(()=>__mt.setMode('m'));await W(200);
const mid=await p.evaluate(()=>{const P=__wcdTest.routes()[0].pts;let L=0;const d=[0];for(let i=1;i<P.length;i++)d.push(L+=Math.hypot(P[i][0]-P[i-1][0],P[i][1]-P[i-1][1]));const k=d.findIndex(v=>v>L/2),f=(L/2-d[k-1])/(d[k]-d[k-1]),q=[0,1].map(j=>P[k-1][j]+(P[k][j]-P[k-1][j])*f);__mt.view({x:q[0]-600,y:__mt.flip()-q[1]-400,w:1300});return q});await W(200);
const keys=await p.evaluate(()=>[Object.keys(__mt.MD.by).filter(k=>/^(410|520|709|301|408)/.test(k)),document.querySelector('#mapwrap svg').getAttribute('viewBox')]);console.log(keys[0]);
const c=await p.evaluate(q=>__mt.scr(q[0],q[1]),mid);await p.evaluate(k=>__mt.choose(k),keys[0].find(k=>/^410/.test(k))||keys[0][0]);
for(const [a,b] of [[-45,-45],[45,-45],[45,45],[-45,45]])await p.mouse.click(c.x+a,c.y+b);await p.keyboard.press('Enter');await W(100);ok('area drawn',await p.evaluate(()=>__mt.FW.objs.length)===1);
await p.evaluate(()=>__mt.setMode('r'));await W(1500);const r1=await p.evaluate(()=>__wcdTest.routes());ok('route time follows the map',Math.abs(r1[0].time-r0[0].time)>.5,[r0[0].time,r1[0].time]);
// versions
await p.evaluate(()=>__mt.setMode('m'));await btn('File');await btn('Versions');await W(500);await p.screenshot({path:'shots/files1.png'});console.log(await p.evaluate(()=>[...document.querySelectorAll('button')].filter(b=>b.offsetParent&&b.closest('#modal,#mbox,.on')).map(b=>b.textContent).slice(0,30)),await p.evaluate(()=>__wcdTest.ver()));
await btn('Save version');await W(1800);const V=await p.evaluate(()=>__wcdTest.ver());ok('version kept',V.list.length===2,V.list.map(v=>[v.n,v.chg,v.note]));await p.screenshot({path:'shots/files3.png'});
console.log(await p.evaluate(()=>[...document.querySelectorAll('button')].filter(b=>b.offsetParent&&b.closest('#modal,#mbox,.on')).map(b=>b.textContent).slice(0,30)));
await p.evaluate(()=>{const m=document.querySelector('#modal');m.classList.remove('on')});
// picture laid on by matching places
await p.click('#mPap');await W(200);const q0=await p.evaluate(()=>{const o=[];for(let i=0;i<4;i++)o.push(__mt.scr(0,0));return o[0]});
const pic=await p.screenshot({path:'/tmp/match.png'});const v0=await p.evaluate(()=>[[300,200],[800,220],[780,700],[320,680]].map(q=>q));
const mp=await p.evaluate(()=>{const s=(x,y)=>{const a=__mt.scr(0,0),b=__mt.scr(1000,0),k=1000/(b.x-a.x);return [(x-a.x)*k,-(y-a.y)*k]};return [[300,200],[800,220],[780,700],[320,680]].map(q=>s(...q))});
const [fc]=await Promise.all([p.waitForEvent('filechooser'),btn('Load a scan')]);await fc.setFiles('/tmp/match.png');await p.waitForSelector('#lu_ok');await W(300);
for(const [i,q] of [[300,200],[800,220],[780,700]].entries()){await p.evaluate(()=>document.querySelector('#lu_w').scrollTo(0,0));const b=await (await p.$('#lu_c')).boundingBox();await p.mouse.click(b.x+q[0]/1440*b.width,b.y+q[1]/800*b.height);await W(200);if(!i)await p.screenshot({path:'shots/match1.png'});const s=await p.evaluate(m=>__mt.scr(m[0],m[1]),mp[i]);await p.mouse.click(s.x,s.y);await W(300)}
ok('three pairs',await p.evaluate(()=>__mt.pairs&&__mt.pairs.L.length)===3,await p.evaluate(()=>__mt.pairs&&__mt.pairs.L));await p.screenshot({path:'shots/match2.png'});const t0=Date.now();await p.click('#lu_ok');await p.waitForFunction(()=>__mt.scans.length,null,{timeout:20000}).catch(()=>{});console.log('laid on in ms',Date.now()-t0);await W(300);
const g=await p.evaluate(()=>{const s=__mt.scans[0];return s&&{m:s.m}});const e=mp[1][0]-mp[0][0];ok('lies right',g&&Math.abs(g.m[2]-1440*e/500)<1440*e/500*.03,[g,1440*e/500]);
await p.evaluate(()=>__mt.flush());await W(800);await p.reload();await W(1500);await p.screenshot({path:'shots/reload.png'});if(!await p.evaluate(()=>!!__mt.MD))await p.open(process.argv[2]);await W(1200);
ok('scan and fieldwork after reload',await p.evaluate(()=>__mt.scans.length===1&&__mt.FW.objs.length===1),await p.evaluate(()=>[__mt.scans.length,__mt.FW.objs.length]));
await btn('File');await btn('Versions');await W(500);await p.screenshot({path:'shots/files4.png'});
await p.evaluate(()=>{const b=[...document.querySelectorAll('#modal button')].filter(b=>b.textContent==='More…');b[b.length-1].click()});await W(400);const L=await p.evaluate(()=>[...document.querySelectorAll('#modal button')].map(b=>b.textContent));console.log(L.join('|'));
await p.click('#mbox [data-a="open"]');await W(2500);await p.screenshot({path:'shots/old.png'});ok('version 1 has the map unchanged',await p.evaluate(()=>__mt.FW.objs.length===0),await p.evaluate(()=>[__mt.FW.objs.length,__wcdTest.ver().at,__wcdTest.ver().list.map(v=>[v.n,v.note])]));
await btn('File');await btn('Versions');await W(400);await p.evaluate(()=>{const b=[...document.querySelectorAll('#modal button')].filter(b=>b.textContent==='More…');b[0].click()});await W(400);await p.click('#mbox [data-a="open"]');await W(2500);ok('version 2 has the drawn area',await p.evaluate(()=>__mt.FW.objs.length===1),await p.evaluate(()=>[__mt.FW.objs.length,__wcdTest.ver().at]));
console.log('errors',p.errs);await p.done()})().catch(e=>{console.error(e);process.exit(1)});
