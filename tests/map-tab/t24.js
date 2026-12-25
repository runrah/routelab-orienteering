// t24.js pc|phone: sprint routes (beta) on a made-up town: walls, hedges and buildings stop a route, underpasses and stairs lead through, corners cost time,
// grass, the older ISSOM numbers, the classes, drawing by hand and the notes. Needs no map of your own
const T=require('./t.js');(async()=>{const phone=process.argv[2]==='phone',tag=phone?'phone':'pc',p=await T.start({phone,html:process.env.HTML});let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log(c?'ok  ':'FAIL',tag,n,x===undefined?'':JSON.stringify(x).slice(0,420))};
const shot=n=>p.screenshot({path:'shots/S_'+tag+'_'+n+'.png'}),K=25; // map units per metre at 1:4000
const map=(rep=[])=>p.evaluate(rep=>{let t=__nw.omap({set:'issprom',scale:4000,w:300,h:300,at:null});for(const [a,b] of rep)t=t.split(a).join(b);return t},rep);
const open=async(name,xml)=>{await p.open({name:name+'.omap',mimeType:'application/xml',buffer:Buffer.from(xml)});await p.waitForTimeout(300)};
const L=(s,...P)=>({s:'issprom:'+s,t:2,p:[{z:false,n:P.map(([x,y])=>({x:x*K,y:y*K}))}]}),A=(s,x,y,w,h)=>({s:'issprom:'+s,t:3,p:[{z:true,n:[[x,y],[x+w,y],[x+w,y+h],[x,y+h]].map(([x,y])=>({x:x*K,y:y*K}))}]});
const put=async O=>{await p.evaluate(O=>__mt.setFW(O.map((o,i)=>({...o,id:i+1}))),O);await p.waitForTimeout(120)};
const len=P=>{let d=0;for(let i=1;i<P.length;i++)d+=Math.hypot(P[i][0]-P[i-1][0],P[i][1]-P[i-1][1]);return d/K};
const go=async(a,b)=>{const t=Date.now(),R=await p.evaluate(([a,b])=>__wcdTest.find({x:a[0],y:a[1]},{x:b[0],y:b[1]}),[[a[0]*K,a[1]*K],[b[0]*K,b[1]*K]]);return {ms:Date.now()-t,r:R.map(r=>({t:+r.time.toFixed(1),m:Math.round(len(r.pts)),pts:r.pts.map(q=>[+(q[0]/K).toFixed(1),+(q[1]/K).toFixed(1)])}))}};
const brief=R=>({ms:R.ms,r:R.r.map(r=>[r.t,r.m])}),an=P=>p.evaluate(P=>__wcdTest.an(P),P.map(q=>[q[0]*K,q[1]*K]));
await open('town',await map());ok('sprint map',await p.evaluate(()=>__mt.kind())==='issprom');
const ground=A('501.5',-100,-60,200,120),a=[-60,0],b=[60,0];
await put([ground]);let R=await go(a,b);ok('open square: straight across',R.r.length===1&&Math.abs(R.r[0].m-120)<=1,brief(R));const t0=R.r[0].t;ok('time of M21 on paving',Math.abs(t0-120*.217*1.07)<1.5,t0);
const wall=L('515',[0,-60],[0,40]);
await put([ground,wall]);R=await go(a,b);ok('round the end of a wall',R.r.length&&Math.abs(R.r[0].m-2*Math.hypot(60,40))<4,brief(R));const tw=R.r[0].t;
for(const [n,o] of [['fence',L('518',[0,-60],[0,40])],['hedge',L('411.1',[0,-60],[0,40])],['building',A('521',-2,-60,4,100)],['forbidden area',A('520',-2,-60,4,100)],['water',A('301',-2,-60,4,100)],['thin slanted hedge',{s:'issprom:411',t:3,p:[{z:true,n:[[-10,-60],[-9.7,-60],[10.3,40],[10,40]].map(([x,y])=>({x:x*K,y:y*K}))}]}]]){
  await put([ground,o]);const q=await go(a,b);ok(n+' cannot be crossed, one way round',q.r.length===1&&q.r.every(r=>r.m>=140),brief(q));const s=await an([a,b]);ok(n+' stops a drawn route',s.inv,s.bars)}
await put([ground,L('513.1',[0,-60],[0,40])]);R=await go(a,b);ok('a low wall costs time only',Math.abs(R.r[0].m-120)<=1&&R.r[0].t>t0+.8&&R.r[0].t<t0+3,brief(R));
await put([ground,wall,L('515',[0,40],[0,60])]);R=await go(a,b);ok('closed off: no route',R.r.length===0,brief(R));
await put([ground,A('521',-10,-60,20,120),L('512.2',[-12,10],[12,10])]);R=await go(a,b);ok('underpass leads through a building',R.r.length&&R.r[0].m<126,brief(R));
await put([ground,A('521',-10,-60,20,55),A('521',-10,-3,20,63)]);R=await go(a,b);ok('a 2 m gap between buildings',R.r.length&&R.r[0].m<124,brief(R));
const G2=[A('501.5',-100,-60,60,120),A('501.5',40,-60,60,120)];await put([...G2,A('401',-40,-60,80,120)]);R=await go(a,b);ok('grass is a little slower than paving',R.r[0].t>t0&&R.r[0].t<t0*1.05,brief(R));
await put([...G2,A('501.5',-40,-60,80,40),A('406',-40,-20,80,80)]);R=await go(a,b);ok('round slow green',Math.max(...R.r[0].pts.map(q=>-q[1]))>19,brief(R));
// two ways as long as each other: the one with fewer corners
await put([ground,A('521',-30,-30,60,60),A('521',-20,34,3,26),A('521',-10,30,3,26),A('521',0,34,3,26),A('521',10,30,3,26)]);R=await go([-60,0],[60,0]);ok('fewer corners win',R.r.length&&R.r[0].pts.some(q=>q[1]<-28),brief(R));
const z=await p.evaluate(K=>{const f=P=>__wcdTest.an(P.map(q=>[q[0]*K,q[1]*K]));return [f([[-60,-40],[0,-40]]),f([[-60,-40],[-30,-40],[-30,-60]])].map(s=>[s.t,s.inv])},K);
ok('a corner of 90 degrees is about 0.9 s',Math.abs(z[1][0]-z[0][0]*50/60-.93)<.15,z);
// slanted houses close together: every leg gets a route, and none is lost because a pulled line grazes a corner
{let sd=7;const rnd=()=>(sd=sd*16807%2147483647)/2147483647,H=[ground];for(let x=-45;x<=45;x+=15)for(let y=-45;y<=45;y+=15){const w=4+rnd()*3,h=3+rnd()*3,t=rnd()*3.14,c=Math.cos(t),s=Math.sin(t);H.push({s:'issprom:521',t:3,p:[{z:true,n:[[-w,-h],[w,-h],[w,h],[-w,h]].map(([u,v])=>({x:(x+u*c-v*s)*K,y:(y+u*s+v*c)*K}))}]})}
await put(H);const n=[];let ms=0;for(let i=0;i<10;i++){const q=await go([-60,-45+i*10],[60,45-i*10]);n.push(q.r.length);ms=Math.max(ms,q.ms)}ok('slanted houses: a route on every leg',n.every(x=>x>0),{n,ms})}
// a control hanging on a wall
await put([ground,wall]);R=await go([-.3,0],b);ok('control at a wall',R.r.length>0,brief(R));
// a course, the panel and the notes
await put([ground,A('521',-25,-20,50,40),L('515',[30,-60],[30,-10])]);
const click=s=>p.evaluate(s=>document.querySelector(s).click(),s);await p.evaluate(()=>{document.querySelector('#zf').click();__mt.setMode('c');document.querySelector('#modal').classList.remove('on')});await p.waitForTimeout(300);
const close=()=>p.evaluate(()=>{if(document.querySelector('#sheet').classList.contains('open'))document.querySelector('#dpan').click()});if(phone)await close();
const at=q=>p.evaluate(([x,y])=>{const r=document.querySelector('#mapwrap svg').getBoundingClientRect(),s=__mt.scr(x,y);return [s.x+r.left,s.y+r.top]},[q[0]*K,q[1]*K]);
const tap=async q=>{const [x,y]=await at(q);phone?await p.touchscreen.tap(x,y):await p.mouse.click(x,y);await p.waitForTimeout(250)},tool=async o=>{await p.evaluate(o=>{const b=document.querySelector('#etools [data-o="'+o+'"]');if(!b.classList.contains('on'))b.click()},o);await p.waitForTimeout(100)};
await tool('s');await tap([-50,0]);await tool('f');await tap([50,0]);await p.evaluate(()=>{[...document.querySelectorAll('#list button,#crow button')].find(b=>b.textContent==='+ New course').click();document.querySelector('#n_ok').click()});await p.waitForTimeout(300);if(phone)await close();
await p.waitForFunction(()=>__wcdTest.ed().left===0,null,{timeout:20000});await p.evaluate(()=>{__mt.setMode('r');__wcdTest.enter(0,0)});await p.waitForTimeout(300);await p.evaluate(()=>__wcdTest.auto(0,0));await p.waitForFunction(()=>!__wcdTest.busy());await p.waitForTimeout(400);
const Q=await p.evaluate(()=>__wcdTest.routes().map(r=>[Math.round(r.time*10)/10,r.invalid]));ok('two ways round the building',Q.length>=2&&Q.every(q=>!q[1]),Q);
ok('says beta after the search',/Sprint routes are a beta/.test(await p.evaluate(()=>document.querySelector('#toast').textContent)));
await p.waitForTimeout(phone?4500:0);await shot('leg');await p.evaluate(()=>{if(!document.querySelector('#tglA').classList.contains('on'))document.querySelector('#tglA').click();[...document.querySelectorAll('#tabs button')].find(b=>b.textContent==='Analysis').click()});
if(phone)await p.evaluate(()=>{if(!document.querySelector('#sheet').classList.contains('open'))document.querySelector('#dpan').click()});await p.waitForTimeout(400);const txt=await p.evaluate(()=>document.querySelector('#list').innerText);
ok('panel: corners, paved, note',/Corners/.test(txt)&&/Paved/.test(txt)&&/Sprint \(beta\)/.test(txt)&&!/not reliable/.test(txt));await shot('panel');
const w=await p.evaluate(K=>[[217,1],[341,1.4]].map(([pace,terrG])=>__wcdTest.an([[-60*K,-40*K],[20*K,-40*K]],{key:'x',pace,terrG,climbS:.5}).t),K);ok('a slower class takes longer',Math.abs(w[1]/w[0]-341/217)<.05,w);
// the older set: 526.1 building, 529 paving, 521.1 wall
await open('old',await map([['ISSprOM','ISSOM']]));ok('older set is sprint too',await p.evaluate(()=>__mt.kind())==='issprom');
await p.done();ok('no errors',!p.errs.length,p.errs);process.exit(bad?1:0)})().catch(e=>{console.error(e);process.exit(1)});
