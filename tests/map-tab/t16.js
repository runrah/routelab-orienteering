// Impassable things. node t16.js map.wcd isom|issprom|ismtbom|isskiom|map  every impassable symbol of that set (map: of the opened file) is drawn across a line and must stop it
//                    node t16.js map.wcd routes  barriers beside a path, slits, old routes, a warning on my own route
const T=require('./t.js');(async()=>{const set=process.argv[3]||'isom',p=await T.start(),file=process.argv[2];const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300));const W=ms=>p.waitForTimeout(ms);
const put=async o=>{await p.evaluate(o=>{__mt.setMode('m');__mt.setFW(o);__mt.setMode('r')},o)};
await p.open(file);
if(set!=='routes'){
  // a quiet place: a line of 60 m that crosses nothing, away from paths
  const S=await p.evaluate(async()=>{await __wcdTest.auto(0,1);const k=__wcdTest.grid().k,C=Object.values(__wcdTest.ctls());const L=30/k;
    for(const c of C)for(let a=0;a<40;a++){const x=c.x+(a%8-4)*50/k,y=c.y+(Math.floor(a/8)-2)*50/k,q=[[x-L,y],[x+L,y]];if(__wcdTest.an(q).inv)continue;let near=false;for(let i=-6;i<=6;i++)for(let j=-6;j<=6;j++){const s=__wcdTest.sym([x+i*5/k,y+j*5/k]);if(!['forest','open','rough','slow','walk'].includes(s.cls))near=true}if(!near)return q}});
  if(!S){console.log('FAIL no quiet place');process.exit(1)}
  const L=await p.evaluate(set=>Object.entries(__mt.MD.by).filter(([k,s])=>(set==='map'?!/:/.test(k):k.startsWith(set+':'))&&(s.t===2||s.t===3)&&/impassab|uncrossab|opasserb|upasserb|not be entered|not to be crossed|building/i.test(s.name)&&!/tag|faldstreg|kontur|begræns|outline|bounding|border li|bank line|boundary line|edge|passage|marsh, border/i.test(s.name.replace(/, with .*/i,''))).filter(([k])=>!/(^|:)520\.[13]$/.test(k)).map(([k,s])=>[k,s.t,s.name]),set);
  const c=[(S[0][0]+S[1][0])/2,S[0][1]],d=(S[1][0]-S[0][0])/6;
  for(const [k,t,name] of L){await put([{id:1,s:k,t,p:[{n:(t===2?[[0,-2*d],[0,2*d]]:[[-d,-d],[d,-d],[d,d],[-d,d]]).map(q=>({x:Math.round(c[0]+q[0]),y:Math.round(c[1]+q[1])})),z:t===3}]}]);
    const r=await p.evaluate(S=>__wcdTest.an(S),S);ok(k+' '+name,r.inv,r.bars)}
  console.log(L.length+' symbols')}
else{
  const idle=()=>p.waitForFunction(()=>!__wcdTest.busy()&&!__wcdTest.ed().left,null,{timeout:60000}),R=()=>p.evaluate(()=>__wcdTest.routes().map(r=>({key:r.key,auto:r.auto,bad:r.invalid,t:Math.round(r.time),pts:r.pts.map(q=>[q[0],q[1]])})));
  await p.evaluate(()=>__wcdTest.auto(0,3));await idle();const r0=await R(),P=r0[0].pts,A=P[0],B=P[P.length-1],k=await p.evaluate(()=>__wcdTest.grid().k),D=Math.hypot(B[0]-A[0],B[1]-A[1]),u=[(B[0]-A[0])/D,(B[1]-A[1])/D],n=[-u[1],u[0]],at=(f,m)=>({x:Math.round(A[0]+u[0]*D*f+n[0]*m/k),y:Math.round(A[1]+u[1]*D*f+n[1]*m/k)});
  const line=(id,s,L)=>({id,s,t:2,p:[{n:L,z:false}]}),cut=(r,L)=>{const a=L[0],b=L[1];return r.pts.some((q,i)=>{const w=r.pts[i+1];if(!w)return false;const f=(p,q,r)=>(q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0]),c=[a.x,a.y],d=[b.x,b.y];return f(q,w,c)*f(q,w,d)<0&&f(c,d,q)*f(c,d,w)<0})};
  let F=0;for(const f of [.5,.45,.55,.4,.6,.35,.65,.3,.7,.25,.75]){const c=await p.evaluate(L=>L.some(q=>/^(track|vtrack|path|small|faint|ride)/.test(__wcdTest.sym(q).cls)),Array.from({length:181},(_,i)=>{const q=at(f,i-90);return [q.x,q.y]}));if(!c){F=f;break}}
  ok('a place without paths',F>0,F);
  // a fence across the leg with a slit of 1.5 m, and a path that runs 2 m beside the fence without crossing it
  const F1=[at(F,-90),at(F,-.75)],F2=[at(F,.75),at(F,90)],off=2/k,beside=[at(F,-90),at(F,90)].map(q=>({x:q.x-u[0]*off,y:q.y-u[1]*off})),whole=[at(F,-90),at(F,90)];
  await put([line(1,'isom:518',F1),line(2,'isom:518',F2),line(3,'isom:505',beside)]);await idle();const r1=(await R()).filter(r=>r.auto);
  ok('no way through a slit, or because a path runs beside the fence',r1.length&&r1.every(r=>!r.bad&&!cut(r,whole)),r1.map(r=>r.t));
  await put([line(1,'isom:518',whole),line(3,'isom:505',[at(F,-20),at(F,20)].map((q,i)=>({x:q.x+u[0]*(i?8:-8)/k,y:q.y+u[1]*(i?8:-8)/k})))]);await idle();ok('a path that crosses the fence opens it',(await R()).some(r=>!r.bad&&cut(r,whole)));
  // routes found before: one that crosses, marked as found; and the same line as my own
  await put([line(1,'isom:518',whole)]);await idle();await p.evaluate(()=>__mt.flush());
  const load=async auto=>{const s=await p.evaluate(()=>__wcdTest.state());s.routes=[{pts:[A,B],net:0,from:r0[0].key.split('>')[0],to:r0[0].key.split('>')[1],use:false,...(auto?{auto:true}:{})}];await p.evaluate(s=>{const k=Object.keys(localStorage).find(k=>/^wcdviewer\\.routes\\./.test(k));window.__k=k;localStorage.setItem('t15',s)},JSON.stringify(s));
    await p.addInitScript(()=>{const s=localStorage.getItem('t15'),k=Object.keys(localStorage).find(k=>/^wcdviewer\.routes\./.test(k));if(s&&k){localStorage.setItem(k,s);localStorage.removeItem('t15')}});await p.reload();await W(500);if(!await p.evaluate(()=>!!__mt.MD))await p.open(file);await W(300)};
  await load(true);await idle();const r2=await R();ok('a found route that crosses is replaced when the map is opened',r2.length&&r2.every(r=>r.auto&&!r.bad),r2.map(r=>r.t));
  await load(false);await idle();const r3=await R();ok('my own route stays, and is marked as not passable',r3.length===1&&!r3[0].auto&&r3[0].bad&&r3[0].pts.length===2,r3.map(r=>r.bad))}
ok('no errors',!p.errs.length,p.errs);await p.done()})().catch(e=>{console.error(e);process.exit(1)});
