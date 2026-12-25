// Routes after a map change. node t15.js map.wcd pc|phone [part]
// part 1 a new path, my own route; 2 page closed, changes during the search, Live off; 3 symbols that stop a route; 4 Undo in Courses; 5 Undo in Routes
const T=require('./t.js');(async()=>{const phone=process.argv[3]==='phone',part=process.argv[4]||'1',p=await T.start({phone});const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300));
const W=ms=>p.waitForTimeout(ms),mode=m=>p.evaluate(m=>__mt.setMode(m),m),ed=()=>p.evaluate(()=>__wcdTest.ed());
const R=key=>p.evaluate(k=>__wcdTest.routes().filter(r=>!k||r.key===k).map(r=>({key:r.key,auto:r.auto,t:Math.round(r.time),bad:r.invalid,pts:JSON.stringify(r.pts.map(q=>[q[0],q[1]]))})),key);
const idle=()=>p.waitForFunction(()=>!__wcdTest.busy()&&!__wcdTest.ed().left,null,{timeout:60000}),toast=()=>p.evaluate(()=>document.querySelector('#toast')?document.querySelector('#toast').textContent:'');
const file=process.argv[2];await p.open(file);
const find=async i=>{await p.evaluate(i=>__wcdTest.auto(0,i),i);await p.waitForFunction(()=>!__wcdTest.busy(),null,{timeout:60000})};
await find(3);await find(9);const r0=await R(),leg=r0[0].key,far=r0[r0.length-1].key;
const ends=JSON.parse(r0[0].pts),A=ends[0],B=ends[ends.length-1],line=(s,a=A,b=B)=>[{id:1,s,t:2,p:[{n:[a,b].map(q=>({x:q[0],y:q[1]})),z:false}]}],best=L=>Math.min(...L.filter(r=>r.auto&&!r.bad).map(r=>r.t));
const draw=async o=>{await mode('m');await p.evaluate(o=>__mt.setFW(o),o);await mode('r')};
if(part==='1'){
  // a route of my own on the same leg
  ok('two legs with routes',leg!==far,[leg,far]);
  await draw(line('505'));const now=await R(leg);ok('times first, at once',now.some((r,i)=>r.t!==r0[i].t),now.map(r=>r.t));
  await W(300);console.log('     says:',await toast());await p.screenshot({path:'shots/stale-'+process.argv[3]+'.png'});
  await idle();const r1=await R();ok('a new fastest route on the new path',best(r1.filter(r=>r.key===leg))<best(now)-10,[best(r0.filter(r=>r.key===leg)),best(now),best(r1.filter(r=>r.key===leg))]);
  console.log('     says:',await toast());await p.screenshot({path:'shots/found-'+process.argv[3]+'.png'});
  ok('says that one leg changed',/1 leg got other/.test(await toast()));ok('a leg far away keeps its routes',JSON.stringify(r0.filter(r=>r.key===far))===JSON.stringify(r1.filter(r=>r.key===far)));
  await mode('m');await p.evaluate(()=>__mt.setFW([]));await mode('r');await idle();const r2=await R(leg);ok('path away again: the first routes are back',r2.map(r=>r.pts).sort().join()===r0.filter(r=>r.key===leg).map(r=>r.pts).sort().join(),r2.map(r=>r.t));
  // the drawing is mine: only its numbers follow
  const own=await p.evaluate(()=>{const s=__wcdTest.state();s.routes=s.routes.map((r,i)=>{if(!i){delete r.auto;r.use=true}return r});return JSON.stringify(s)});
  await p.setInputFiles('#file',{name:'own.routes.json',mimeType:'application/json',buffer:Buffer.from(own)}).catch(()=>{});await W(1200);await p.evaluate(()=>{const m=document.querySelector('#modal');m.classList.remove('on')});
  const o0=(await R(leg)).filter(r=>!r.auto);if(!o0.length)console.log('     (own route could not be loaded)');else{await draw(line('505'));await idle();const o1=(await R(leg)).filter(r=>!r.auto);ok('my own route keeps its line, with a new time',o1.length===o0.length&&o1[0].pts===o0[0].pts&&o1[0].t!==o0[0].t,[o0[0].t,o1[0].t]);ok('new automatic routes beside it',best(await R(leg))<o1[0].t-10)}
}
if(part==='2'){
  await mode('m');await p.evaluate(o=>__mt.setFW(o),line('505'));await p.evaluate(()=>__mt.flush());await W(300);const k=await p.evaluate(()=>Object.keys(localStorage).filter(k=>/refind/.test(k)));ok('remembered while still in Map',k.length===1,k.length);
  await p.reload();await W(600);if(!await p.evaluate(()=>!!__mt.MD))await p.open(file);await W(1200);await idle();const r1=await R(leg);ok('page closed in Map: searched after opening again',best(r1)<best(r0.filter(r=>r.key===leg))-10,[best(r0.filter(r=>r.key===leg)),best(r1)]);
  ok('nothing left over',await p.evaluate(()=>!Object.keys(localStorage).some(k=>/refind/.test(k))));
  // the map changes again while the search is still running
  await draw([]);await draw(line('505'));await draw([]);await idle();const r2=await R(leg);ok('changes during the search',Math.abs(best(r2)-best(r0.filter(r=>r.key===leg)))<=1,[best(r2),await ed()]);
  await p.evaluate(()=>{localStorage.setItem('wcdviewer.live','0');return __mt.flush()});await p.reload();await W(600);if(!await p.evaluate(()=>!!__mt.MD))await p.open(file);await W(1200);const r3=await R(leg);await draw(line('505'));await W(600);const r4=await R(leg);
  ok('Live off: only the numbers change',r3.map(r=>r.pts).join()===r4.map(r=>r.pts).join()&&r3.some((r,i)=>r.t!==r4[i].t)&&(await ed()).left===0,[r3.map(r=>r.t),r4.map(r=>r.t)]);console.log('     says:',await toast())}
if(part==='3'){
  const P=ends,L=[0];for(let i=1;i<P.length;i++)L.push(L[i-1]+Math.hypot(P[i][0]-P[i-1][0],P[i][1]-P[i-1][1]));const h=L[L.length-1]/2,i=L.findIndex(v=>v>h),f=(h-L[i-1])/(L[i]-L[i-1]),m=[0,1].map(j=>P[i-1][j]+(P[i][j]-P[i-1][j])*f);
  const sq=s=>[{id:1,s,t:3,p:[{n:[[-150,-150],[150,-150],[150,150],[-150,150]].map(d=>({x:Math.round(m[0]+d[0]),y:Math.round(m[1]+d[1])})),z:true}]}];
  for(const s of ['isom:520','isom:521']){await draw([]);await idle();await draw(sq(s));const mid=(await R(leg))[0].bad;await idle();const r=await R(leg);ok(s+' stops the old route, the new ones go round',mid&&r.length&&r.every(q=>!q.bad),[r0[0].t,r.map(q=>q.t)])}
  // water and marsh leave paths open (a bridge), so look at a straight line through the middle of the leg
  const S=[A,B],c=[(A[0]+B[0])/2,(A[1]+B[1])/2];m[0]=c[0];m[1]=c[1];await draw([]);await idle();const an=()=>p.evaluate(S=>__wcdTest.an(S),S),b0=await an();
  for(const s of ['isom:301','isom:301.1','isom:301.2','isom:307']){await draw(sq(s));await idle();const q=await an();ok(s+' cannot be crossed',q.inv&&q.bars.length>b0.bars.length,q.bars)}}
if(part==='4'){ // Undo in Courses goes back to routes from before the map change: they must be searched again
  await mode('c');const c=leg.split('>')[1];
  const at=async()=>p.evaluate(c=>{const q=__wcdTest.ctls()[c];return [q.x,q.y]},c),k0=await at();
  await p.evaluate(q=>__mt.view({x:q[0]-1500,y:__mt.flip()-q[1]-900,w:3000}),k0);await W(300);
  const s=await p.evaluate(q=>{const r=document.querySelector('#stage').getBoundingClientRect(),z=__mt.scr(q[0],q[1]);return {x:z.x,y:z.y}},k0);
  const box=await p.evaluate(()=>{const r=document.querySelector('#mapwrap svg').getBoundingClientRect();return [r.left,r.top]});
  const X=s.x+box[0],Y=s.y+box[1];await p.mouse.click(X,Y);await W(200);await p.mouse.move(X,Y);await p.mouse.down();await p.mouse.move(X+15,Y+10,{steps:4});await p.mouse.move(X+30,Y+20,{steps:4});await p.mouse.up();await W(300);await idle();
  const k1=await at();ok('control moved',k1[0]!==k0[0],[k0,k1]);
  await draw(line('505'));await idle();await mode('c');await p.click('#eUn');await W(300);await idle();const k2=await at();ok('undone',k2[0]===k0[0]);
  const r=await R(leg);ok('routes after Undo use the new path',best(r)<best(r0.filter(q=>q.key===leg))-10,[best(r0.filter(q=>q.key===leg)),best(r)])}
if(part==='5'){ // Undo in Routes does not bring the old routes back
  await draw(line('505'));await idle();const a=await R();await p.keyboard.press('Control+z');await W(500);const b=await R(leg);
  ok('Undo in Routes keeps the new routes',!b.length||best(b)===best(a.filter(r=>r.key===leg)),[b.map(r=>r.t),a.filter(r=>r.key===leg).map(r=>r.t)])}
if(part==='6'){ // an automatic route chosen for the course total stays the choice
  const own=await p.evaluate(()=>{const s=__wcdTest.state();s.routes[1].use=true;return JSON.stringify(s)});const use=()=>p.evaluate(k=>__wcdTest.state().routes.filter(r=>r.from+'>'+r.to===k&&r.use).map(r=>JSON.stringify(r.pts.map(q=>[q[0],q[1]]))),leg);
  await p.setInputFiles('#file',{name:'own.json',mimeType:'application/json',buffer:Buffer.from(own)});await W(1200);await p.evaluate(()=>document.querySelector('#modal').classList.remove('on'));const u0=await use();ok('chosen',u0.length===1&&u0[0]===r0[1].pts);
  await draw(line('505'));await idle();const u1=await use();ok('still one choice',u1.length===1,[u1.length,(await R(leg)).map(r=>r.t)])}
ok('no errors',!p.errs.length,p.errs);await p.done()})().catch(e=>{console.error(e);process.exit(1)});
