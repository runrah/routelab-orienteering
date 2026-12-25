// t22.js pc|phone: indoor maps (beta). A made-up building on three floors: stairs find each other, routes go through doors and over stairs, corners, narrow places,
// one-way passages, drawing by hand, the warnings, and saving. Needs no map of your own
const T=require('./t.js'),fs=require('fs');(async()=>{const phone=process.argv[2]==='phone',tag=phone?'phone':'pc',p=await T.start({phone,html:process.env.HTML});let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log(c?'ok  ':'FAIL',tag,n,x===undefined?'':JSON.stringify(x).slice(0,420))};
const shot=n=>p.screenshot({path:'shots/I_'+tag+'_'+n+'.png'}),K=100/.7; // map units per metre at 1:700
// ---- the building: 50 x 30 m, a corridor through the middle, rooms to both sides, stairs in the west and in the east ----
const floor=(X,Y,f)=>{const o=[],m=(x,y)=>({x:(X+x)*K,y:(Y+y)*K}),L=(s,...P)=>o.push({s:'isinom:'+s,t:2,p:[{z:false,n:P.map(q=>m(...q))}]}),A=(s,x,y,w,h)=>o.push({s:'isinom:'+s,t:3,p:[{z:true,n:[m(x,y),m(x+w,y),m(x+w,y+h),m(x,y+h)]}]});
  if(f===0){L('1102',[24,0],[0,0],[0,30],[50,30],[50,0],[26,0])}else L('1102',[0,0],[0,30],[50,30],[50,0],[0,0]);
  const wall=(y,D)=>{let a=0;for(const d of D){L('1103',[a,y],[d-.6,y]);a=d+.6}L('1103',[a,y],[50,y])};
  wall(13.5,f===2?[5,15,35]:[5,15,25,35,45]);wall(16.5,[5,15,25,35,45]);
  for(const x of [10,20,30,40]){L('1103',[x,0],[x,f===0&&x===20?5:13.5],);if(!(f===2&&(x===20||x===30)))L('1103',[x,16.5],[x,30])}
  if(f===0)L('1103',[20,6.2],[20,13.5]);
  // stairs: west at (2,20), east at (44,20)
  for(const x of [2,44]){if(f<2)A('1206',x,20,2,4);if(f>0)A('1207',x+2,20,2,4)}
  A('1401',22,20,4,2);A('1402',33,2,1,6);o.push({s:'isinom:1107',t:1,...m(15,24)});L('1104',[34.4,13.5],[35.6,13.5]);
  return o};
const F=[[-75,-15],[-10,-15],[-75,30]],all=F.flatMap(([x,y],i)=>floor(x,y,i)),at=(f,x,y)=>[(F[f][0]+x)*K,(F[f][1]+y)*K];
await p.evaluate(()=>__nw.open());await p.waitForSelector('#nw.on');await p.click('#nw [data-k="isinom"]');await shot('new');ok('New map says beta',/Beta/.test(await p.evaluate(()=>document.querySelector('#nwb').innerText)));
await p.fill('#nw_n','Made-up building');await p.click('#nw_ok');await p.waitForFunction(()=>__mt.MD&&__mt.MD.area&&!document.querySelector('#msg').classList.contains('on'));await p.waitForTimeout(500);
const put=async L=>{await p.evaluate(L=>__mt.setFW(L.map((o,i)=>({...o,id:i+1}))),L);await p.waitForTimeout(150)};
const links=()=>p.evaluate(()=>{const G=__in.G;return {n:G.links.length,own:G.links.filter(l=>l.own).length,loose:G.loose.length,d:G.links.map(l=>[Math.round((l.b.x-l.a.x)*G.k),Math.round((l.b.y-l.a.y)*G.k)]),bad:G.badLinks||0}});
await put(all);await p.evaluate(()=>document.querySelector('#zf').click());await p.waitForTimeout(300);await shot('map');
let S=await links();ok('four staircases, each to the right floor',S.n===4&&!S.loose&&S.d.filter(d=>d[0]===67&&d[1]===0).length===2&&S.d.filter(d=>d[0]===-63&&d[1]===45).length===2,S);
const go=(a,b)=>p.evaluate(async([a,b])=>{const t=performance.now(),R=await __in.routes({x:a[0],y:a[1]},{x:b[0],y:b[1]});return {ms:Math.round(performance.now()-t),r:R.map(r=>{const s=__in.look(r.pts);return {t:+s.time.toFixed(1),m:Math.round(s.dist),up:s.stairs.filter(q=>q.up).length,dn:s.stairs.filter(q=>!q.up).length,c:s.turns.length,bad:s.bars.length,pts:r.pts}})}},[a,b]);
const brief=R=>({ms:R.ms,r:R.r.map(({pts,...q})=>q)});
let R=await go(at(0,5,5),at(0,45,5));ok('same floor, through the corridor',R.r.length&&!R.r[0].bad&&R.r[0].up===0&&R.r[0].m>=50&&R.r[0].m<66,brief(R));
R=await go(at(0,25,5),at(2,25,25));ok('two floors up',R.r.length>=2&&R.r.every(r=>r.up-r.dn===2&&!r.bad),brief(R));
ok('west and east stairs are both offered',new Set(R.r.map(r=>r.pts.some(q=>q[0]>at(0,40,0)[0]&&q[0]<at(0,50,0)[0]&&q[1]<at(0,0,31)[1]))).size===2);
const two=R.r;R=await go(at(2,5,5),at(0,5,5));ok('down is quicker than up',R.r[0].dn===2&&R.r[0].t<(await go(at(0,5,5),at(2,5,5))).r[0].t,brief(R));
// a corner, a narrow place, stairs and a wall in the numbers
const N=await p.evaluate(([c,w,z])=>({straight:__in.look(c[0]).time,corner:__in.look(c[1]).time,hall:__in.look(w[0]),door:__in.look(w[1]),through:__in.look(z).bars.map(b=>b.why)}),
  [[[at(0,10,15),at(0,30,15)],[at(1,11,15),at(1,25,15),at(1,25,9)]],[[at(2,12,24),at(2,14,20)],[at(0,15,11),at(0,15,18)]],[at(0,5,5),at(0,15,5)]]);
ok('a corner costs time',Math.abs(N.corner-N.straight-.9)<.7&&N.corner>N.straight,[N.straight,N.corner]);ok('a door is narrow',Object.keys(N.door.by).some(c=>c==='inarr'||c==='itight')&&!N.door.bars.length,N.door.by);ok('a wall stops the runner',N.through.length===1&&/Wall/.test(N.through[0]),N.through);
// a blocked corridor, the runnable area drawn, one way, letters by hand
const L=(s,...P)=>({s:'isinom:'+s,t:2,p:[{z:false,n:P.map(([x,y])=>({x,y}))}]}),A=(s,...P)=>({s:'isinom:'+s,t:3,p:[{z:true,n:P.map(([x,y])=>({x,y}))}]});
const side=L('1103',at(0,20,5),at(0,20,6.2));await put(all.concat([L('1775',at(0,22,13.5),at(0,22,16.5)),side]));R=await go(at(0,5,5),at(0,45,5));ok('corridor closed: over the next floor',R.r.length&&R.r[0].up===1&&R.r[0].dn===1&&!R.r[0].bad,brief(R));
await put(all.concat([L('1771.2',at(0,20,15),at(0,24,15)),side]));const e=await go(at(0,5,5),at(0,45,5)),w=await go(at(0,45,5),at(0,5,5));ok('one way: along the arrows only',e.r[0].up===0&&w.r.every(r=>!r.bad)&&w.r.length&&(w.r[0].up===1||w.r[0].m>66),[brief(e),brief(w)]);
await put(all.filter(o=>!(o.s==='isinom:1207'&&o.p[0].n[0].x>at(1,40,0)[0]&&o.p[0].n[0].y<at(1,0,30)[1])));S=await links();ok('stairs without a partner are named',S.loose>=1,S);
await put(all.concat(F.map((f,i)=>A('1203',at(i,0,0),at(i,50,0),at(i,50,30),at(i,0,30)))));R=await go(at(0,25,5),at(2,25,25));S=await links();ok('with the runnable area drawn',S.n===4&&R.r.length&&R.r[0].up===2,brief(R));
// one staircase only, floors turned into another order: a line by hand decides
const few=all.filter(o=>!/120[67]/.test(o.s)).concat([A('1206',at(0,2,20),at(0,4,20),at(0,4,24),at(0,2,24)),A('1207',at(1,30.5,2),at(1,32.5,2),at(1,32.5,6),at(1,30.5,6)),A('1207',at(2,2,2),at(2,4,2),at(2,4,6),at(2,2,6))]);
await put(few);S=await links();ok('no guess when nothing tells the floors apart',S.n===0&&S.loose===3,S);await put(few.concat([L('1299',at(0,3,22),at(1,31.5,4))]));S=await links();ok('a line by hand links them',S.n===1&&S.own===1&&S.loose===1&&S.bad===0,S);
R=await go(at(0,5,5),at(1,35,25));ok('route over the line drawn by hand',R.r.length&&R.r[0].up===1&&!R.r[0].bad,brief(R));
await put(all.concat([L('1299',at(0,3,22),at(1,5,22))]));S=await links();ok('one line by hand, the rest by themselves',S.n===4&&S.own===1&&!S.loose,S);
// ---- a course, by hand on the screen ----
await put(all);await p.evaluate(()=>{__mt.setMode('c')});await p.waitForTimeout(400);if(phone&&await p.evaluate(()=>document.querySelector('#sheet').classList.contains('open')))await p.evaluate(()=>document.querySelector('#dpan').click());
await p.evaluate(()=>document.querySelector('#zf').click());await p.waitForTimeout(300);
const tap=async q=>{const s=await p.evaluate(q=>{const r=document.querySelector('#stage').getBoundingClientRect(),s=__mt.scr(...q);return [s.x+r.left,s.y+r.top]},q);phone?await p.touchscreen.tap(...s):await p.mouse.click(...s);await p.waitForTimeout(250)},tool=async o=>{await p.evaluate(o=>{const b=document.querySelector('#etools [data-o="'+o+'"]');if(!b.classList.contains('on'))b.click()},o);await p.waitForTimeout(100)};
await tool('s');await tap(at(0,25,5));await tool('f');await tap(at(0,45,25));await p.evaluate(()=>{[...document.querySelectorAll('#list button,#crow button')].find(b=>b.textContent==='+ New course').click();document.querySelector('#n_ok').click()});await p.waitForTimeout(300);
if(phone&&await p.evaluate(()=>document.querySelector('#sheet').classList.contains('open')))await p.evaluate(()=>document.querySelector('#dpan').click());await tool('c');await tap(at(2,25,25));await tap(at(1,15,5));
await p.waitForFunction(()=>__wcdTest.ed().left===0,null,{timeout:30000});await shot('course');const C=await p.evaluate(()=>[__wcdTest.seqs(),__in.R().map(r=>[r.key,r.st&&!r.st.invalid,r.st&&r.st.stairs.length]),document.querySelector('#list').innerText.slice(0,500)]);
ok('course with routes on every leg',C[0][0][1].length===4&&['S>31','31>32','32>F'].every(k=>C[1].some(r=>r[0]===k))&&C[1].every(r=>r[1]),C.slice(0,2));ok('warning in Courses',/Indoor \(beta\): do not trust/.test(C[2]));
await p.evaluate(()=>{__mt.setMode('r');__wcdTest.enter(0,0)});await p.waitForTimeout(500);await p.evaluate(()=>{if(!document.querySelector('#tglA').classList.contains('on'))document.querySelector('#tglA').click()});await p.waitForTimeout(400);
await p.evaluate(()=>{[...document.querySelectorAll('#tabs button')].find(b=>b.textContent==='Analysis').click()});if(phone)await p.evaluate(()=>{if(!document.querySelector('#sheet').classList.contains('open'))document.querySelector('#dpan').click()});await p.waitForTimeout(400);await shot('list');
const I=await p.evaluate(()=>({t:document.querySelector('#list').innerText,pill:document.querySelector('#rkp').textContent,dash:document.querySelectorAll('.injump').length}));const lb=await p.evaluate(()=>[...document.querySelectorAll('#ov tspan')].map(t=>t.textContent));ok('floor changes beside each route',lb.length>=2&&lb.every(t=>t==='2 floor changes'),lb);ok('dashed line between floors',I.dash>=2,I.dash);ok('warnings in Routes',/beta/.test(I.pill)&&/do not trust the routes/i.test(I.t)&&/not reliable/.test(I.t),I.pill);ok('stairs and corners in the list',/Stairs/.test(I.t)&&/Corners/.test(I.t)&&!/contour/i.test(I.t.replace(/Height model[^]*/,'')),I.t.slice(0,400));ok('no undefined or NaN',!/undefined|NaN/.test(I.t));
if(phone)await p.evaluate(()=>document.querySelector('#dpan').click());await p.waitForTimeout(3500);await shot('leg');
// drawing by hand: tap the stairs, then somewhere on the next floor
const V=await p.evaluate(([a,b])=>__in.via(a,b),[at(0,3,22),at(1,15,20)]);ok('the route goes on at the other end of the stairs',V&&Math.abs(V[0][0]-at(1,5,22)[0])<20&&Math.abs(V[0][1]-at(1,5,22)[1])<20,V);
const D=await p.evaluate(([a,b,c])=>[__in.len(a,b),__in.len(a,c)],[at(0,5,5),at(1,5,5),at(0,15,5)].map(([x,y])=>({x,y})));ok('leg length by the stairs',D[0]/K<45&&D[0]/K>30&&Math.abs(D[1]/K-10)<.1,D.map(d=>Math.round(d/K)));
// the PDF: the stairs link drawn by hand is help for the route finder and must not be printed
const pdf=async(L,n)=>{await put(L);const b=await p.evaluate(async()=>{const r=await __wcdTest.pdf({});return {note:r.note,d:await new Promise(k=>{const f=new FileReader();f.onload=()=>k(f.result.split(',')[1]);f.readAsDataURL(new Blob([r.d]))})}});const f='shots/I_'+tag+'_'+n+'.pdf';fs.writeFileSync(f,Buffer.from(b.d,'base64'));require('child_process').execFileSync('pdftoppm',['-r','60','-png','-singlefile',f,f.slice(0,-4)]);return [b.note,fs.readFileSync(f.slice(0,-4)+'.png').toString('base64')]};
const P1=await pdf(all,'plain'),P2=await pdf(all.concat([L('1299',at(0,3,22),at(1,5,22))]),'link'),P3=await pdf(all.concat([L('1775',at(0,3,22),at(1,5,22))]),'tape');ok('stairs link not printed',P1[1]===P2[1]&&P1[1]!==P3[1],[P1[0],P2[0]]);await put(all);
// a map that is saved and opened again, and the settings
await p.evaluate(()=>__mt.setMode('m'));const O=await p.evaluate(()=>{const o=__mt.out();return typeof o==='string'?o:new TextDecoder().decode(o)});fs.writeFileSync('shots/indoor_'+tag+'.omap',O);await p.evaluate(()=>__mt.flush());await p.open({name:'again.omap',mimeType:'application/xml',buffer:Buffer.from(O)});S=await links();ok('saved and opened again',S.n===4&&!S.loose&&await p.evaluate(()=>__mt.kind())==='isinom',S);
const oc=await p.evaluate(async()=>{const q=await __nw.ocd();let s='';for(const v of q.b)s+=String.fromCharCode(v);return btoa(s)});await p.open({name:'again.ocd',mimeType:'application/octet-stream',buffer:Buffer.from(oc,'base64')});S=await links();ok('the same as .ocd',S.n===4&&!S.loose&&await p.evaluate(()=>__mt.kind())==='isinom',S);
ok('no errors',!p.errs.length,p.errs);await p.done();process.exit(bad?1:0)})().catch(e=>{console.error(e);process.exit(1)});
