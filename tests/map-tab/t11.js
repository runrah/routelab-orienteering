// phone and computer: no course symbols in the Map tab, curves, straight and curved pieces in one line, undo, right angles, and a curve that is saved and opened again. Needs a .wcd or .ocd with ISOM 2017 symbols
const T=require('./t.js'),fs=require('fs'),os=require('os'),path=require('path');(async()=>{const file=process.argv[2];await Promise.all([1,0].map(async ph=>{const p=await T.start({phone:ph}),tag=ph?'phone':'computer',ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',tag,n,x===undefined?'':JSON.stringify(x).slice(0,300));
await p.open(file);await p.evaluate(()=>__mt.setMode('m'));await p.waitForTimeout(300);
await p.evaluate(()=>{const b=__mt.flat(__mt.MD.obj(4000)).bb,cx=(b[0]+b[2])/2,cy=__mt.flip()-(b[1]+b[3])/2;__mt.view({x:cx-800,y:cy-1500,w:1600})});
if(ph)for(const id of ['mCurve','mSq','mRect','mCirc'])ok(id+' is in the row',await p.evaluate(id=>{const b=document.getElementById(id),r=b.getBoundingClientRect(),e=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return b.contains(e)},id));
const X=ph?0:300,tap=async(x,y)=>{if(ph)await p.touchscreen.tap(x+X,y);else await p.mouse.click(x+X,y);await p.waitForTimeout(80)},c=id=>p.evaluate(i=>document.querySelector(i).click(),id),
  h=()=>p.evaluate(()=>{const o=__mt.FW.objs.at(-1);return o?o.p[0].n.map(a=>(a.i?'i':'')+(a.o?'o':'')).join():''}),btn=t=>p.evaluate(t=>[...document.querySelectorAll('#mbar button')].find(b=>b.textContent===t).click(),t);
const L=await p.evaluate(()=>{const f=k=>(__mt.MD.by[k]||__mt.MD.by[k+'.0']).key;return {l:f('505'),a:f('301')}});
const ovc=()=>p.evaluate(()=>document.querySelector('#ovc').childElementCount&&document.querySelector('#ovc').firstChild.childElementCount);ok('no courses or course symbols on the map',await ovc()===0&&await p.evaluate(()=>![...document.querySelectorAll('.msy')].some(b=>/^7\d\d/.test(b.dataset.k))),await ovc());
// snapping to lines nearby would move the points
if(await p.evaluate(()=>document.querySelector('#mSnap').classList.contains('on')))await c('#mSnap');
await c('#mCurve');await p.evaluate(k=>__mt.choose(k),L.l);for(const q of [[100,200],[150,130],[230,150],[260,220]])await tap(...q);await btn('Undo point');await tap(260,240);await btn('Finish');ok('curve',await h()==='o,io,io,i',await h());
const len=await p.evaluate(()=>__mt.flat(__mt.FW.objs.at(-1)).len);
await c('#mDraw');await tap(100,300);await tap(180,300);await c('#mCurve');await tap(250,340);await tap(320,300);await c('#mDraw');await tap(350,250);await btn('Finish');ok('straight, curved, straight',await h()===',o,io,i,',await h());
await p.evaluate(k=>__mt.choose(k),L.a);await c('#mCurve');for(const q of [[120,420],[220,390],[300,450],[210,500]])await tap(...q);await btn('Finish');ok('round area',await h()==='io,io,io,io',await h());
await c('#mSq');for(const q of [[120,560],[200,580],[210,640],[130,630]])await tap(...q);await btn('Finish');
const sq=await p.evaluate(()=>{const n=__mt.FW.objs.at(-1).p[0].n,N=n.length;return Math.max(...n.map((b,i)=>{const a=n[(i+N-1)%N],d=n[(i+1)%N],u=[b.x-a.x,b.y-a.y],v=[d.x-b.x,d.y-b.y];return Math.abs((u[0]*v[0]+u[1]*v[1])/Math.hypot(...u)/Math.hypot(...v))}))});ok('right angles',sq<.02,sq);
const out=Buffer.from(await p.evaluate(()=>Array.from(new Uint8Array(__mt.out())))),f=path.join(fs.mkdtempSync(path.join(os.tmpdir(),'rl')),'curve'+path.extname(file));fs.writeFileSync(f,out);await p.open(f);await p.waitForTimeout(500);
const best=await p.evaluate(len=>{let b=1e9;for(let i=0;i<__mt.MD.n;i++){const o=__mt.MD.obj(i);if(o&&o.p&&/^505/.test(o.s)&&o.p[0].n.length===4&&o.p[0].n.filter(a=>a.i&&a.o).length===2)b=Math.min(b,Math.abs(__mt.flat(o).len-len))}return b},len);ok('the curve is there after saving and opening',best<len*.01,[best,len]);
console.log(p.errs);await p.done()}))})().catch(e=>{console.log(e);process.exit(1)})
