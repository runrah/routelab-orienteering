// computer: shortcuts in each tab, and Ctrl+Z / Ctrl+Y on the map, in the courses and in the routes. Needs a map with courses
const T=require('./t.js');(async()=>{const f=process.argv[2];const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300));
const start=async m=>{const p=await T.start({phone:0});await p.open(f);await p.evaluate(m=>__mt.setMode(m),m);await p.waitForTimeout(300);return p};
const mode=p=>p.evaluate(()=>__wcdTest.mode()),key=async(p,k,ms=250)=>{await p.keyboard.press(k);await p.waitForTimeout(ms)};
const on=(p,id)=>p.evaluate(id=>document.querySelector(id).classList.contains('on'),id);
await Promise.all([async()=>{const p=await start('m'),n=()=>p.evaluate(()=>__mt.FW.objs.length);
  await key(p,'r');ok('map R',await on(p,'#mRect'));await key(p,'o');ok('map O',await on(p,'#mCirc'));await key(p,'e');ok('map E',await on(p,'#mSel'));
  await p.evaluate(()=>__mt.choose('204'));await key(p,'d');await p.mouse.click(600,300);await p.waitForTimeout(200);const a=await n();
  await key(p,'Control+z');ok('map undo',a===1&&await n()===0);await key(p,'Control+y');ok('map redo',await n()===1);await key(p,'Control+Shift+Z');
  await p.click('#mFind');await p.keyboard.type('stone');await key(p,'Escape');await key(p,'Control+z');ok('undo after Esc in the search field',await n()===0);console.log(p.errs);await p.done()},
async()=>{const p=await start('c'),n=()=>p.evaluate(()=>Object.keys(__wcdTest.ctls()).length),h=()=>p.evaluate(()=>__wcdTest.ed().hist),n0=await n();
  const r=await on(p,'#rtc');await key(p,'r');ok('courses R',await on(p,'#rtc')!==r);await key(p,'s');ok('courses S',await p.evaluate(()=>document.querySelector('#syms').classList.contains('open')));await key(p,'Escape');
  await key(p,'a',800);ok('courses A',await on(p,'#tglA')&&await mode(p)==='c');await key(p,'l',800);ok('courses L',await on(p,'#legbar')&&await mode(p)==='c');await key(p,'ArrowDown',500);ok('courses, next course',await mode(p)==='c');await key(p,'l',400);
  await key(p,'n');await p.mouse.click(500,300);await p.waitForTimeout(400);ok('control added',await n()===n0+1);await key(p,'Control+z');ok('courses undo',await n()===n0);await key(p,'Control+y');ok('courses redo',await n()===n0+1);await key(p,'Control+z');
  // a cut and a moved, turned symbol
  await key(p,'Escape');if(await mode(p)!=='c')await key(p,'2');const h0=await h();const q=await p.evaluate(()=>{const s=__wcdTest.seqs().find(s=>s[1].length>2)[1];return __wcdTest.ctl(s[1])});
  const b=await p.evaluate(()=>{const r=document.querySelector('#stage').getBoundingClientRect();return [r.x,r.y]});await key(p,'x');for(let R=3;R<60&&await h()===h0;R+=2)await p.mouse.click(b[0]+q.x-R,b[1]+q.y);
  ok('cut made',await h()===h0+1);await key(p,'Control+z');ok('cut undone',await h()===h0);
  await key(p,'Escape');if(await mode(p)!=='c')await key(p,'2');const m=()=>p.evaluate(()=>JSON.stringify(__wcdTest.cond().marks)),m0=await m();await p.click('#eOw');await p.mouse.click(420,640);await p.waitForTimeout(200);const m1=await m();await p.mouse.move(420,640);await p.mouse.down();await p.mouse.move(450,600,{steps:4});await p.mouse.up();await p.waitForTimeout(200);const m2=await m();
  await key(p,'Control+z');const m3=await m();await key(p,'Control+z');ok('symbol placed, moved, both undone',m0!==m1&&m1!==m2&&m3===m1&&await m()===m0,[m0!==m1,m1!==m2,m3===m1]);console.log(p.errs);await p.done()},
async()=>{const p=await start('r'),R=()=>p.evaluate(()=>__wcdTest.routes().map(r=>r.pts.length).filter(n=>n>1));
  await key(p,'n',900);for(const [x,y] of [[400,300],[450,330],[500,300]]){await p.mouse.click(x,y);await p.waitForTimeout(450)}const a=(await R()).join();
  await key(p,'Control+z');const b=(await R()).join();await key(p,'Control+y');ok('routes undo, redo',a!==b&&(await R()).join()===a,[a,b]);
  await key(p,'Enter');await p.evaluate(()=>[...document.querySelectorAll('#tabs button')].find(b=>b.textContent==='Analysis').click());await p.click('#list [data-a=del]');await p.waitForTimeout(200);const c=(await R()).length;await key(p,'Control+z');ok('deleted route is back',c===0&&(await R()).join()===a);
  for(let i=0;i<6;i++)await key(p,'Control+z',80);ok('all undone',(await R()).length===0);console.log(p.errs);await p.done()}].map(j=>j()))})().catch(e=>{console.log(e);process.exit(1)})
