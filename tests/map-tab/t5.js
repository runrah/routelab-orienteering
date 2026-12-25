// phone: touch
const T=require('./t.js');(async()=>{const p=await T.start({phone:true});const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300));const shot=n=>p.screenshot({path:'shots/ph_'+n+'.png'});
await p.open(process.argv[2]);await p.evaluate(()=>__mt.setMode('m'));await p.waitForTimeout(400);await shot('1');
const cdp=await p.context().newCDPSession(p);const tch=(type,pts)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:pts.map(([x,y],id)=>({x,y,id}))});const tap=async(x,y)=>{await tch('touchStart',[[x,y]]);await tch('touchEnd',[]);await p.waitForTimeout(60)};
const vis=await p.evaluate(()=>['mSel','mDraw','mSym','mUndo','mCurve','mSq','mSnap','mPap','mSave'].map(i=>{const b=document.getElementById(i);if(!b)return [i,0];const r=b.getBoundingClientRect(),e=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return [i,Math.round(r.x),Math.round(r.y),e===b||b.contains(e)]}));console.log(JSON.stringify(vis));
const btn=(t,r='body')=>p.evaluate(([t,r])=>{const b=[...document.querySelectorAll(r+' button')].find(b=>b.textContent.startsWith(t)&&b.offsetParent);if(!b)return false;b.click();return true},[t,r]);
await p.evaluate(()=>{const b=__mt.flat(__mt.MD.obj(4000)).bb;const cx=(b[0]+b[2])/2,cy=__mt.flip()-(b[1]+b[3])/2;__mt.view({x:cx-800,y:cy-1500,w:1600})});
await p.tap('#mDraw');await p.waitForTimeout(500);await shot('2');
await p.evaluate(()=>__mt.choose((__mt.MD.by['505']||__mt.MD.by['505.0']).key));await p.waitForTimeout(400);await shot('3');
const st=()=>p.evaluate(()=>({n:__mt.FW.objs.length,d:__mt.draft&&(__mt.draft.n||__mt.draft.p||[]).length,l:__mt.FW.objs.at(-1)}));
await tap(200,250);await tap(250,300);await tap(320,260);console.log(JSON.stringify(await st()));await shot('4');
const v0=await p.evaluate(()=>{const q=__mt.scr(0,0);return [q.x,q.y]});await tch('touchStart',[[200,400],[300,400]]);for(let i=1;i<=5;i++)await tch('touchMove',[[200+i*8,400+i*8],[300+i*8,400+i*8]]);await tch('touchEnd',[]);await p.waitForTimeout(100);const v1=await p.evaluate(()=>{const q=__mt.scr(0,0);return [q.x,q.y]});ok('two fingers move the map',Math.hypot(v1[0]-v0[0]-40,v1[1]-v0[1]-40)<4,[v0,v1]);
const s1=await st();ok('draft kept while moving',s1.n===0&&!!s1.d,s1);ok('Done',await btn('Done','#mbar')||await btn('Finish','#mbar'));let s=await st();ok('line drawn',s.n===1&&s.l.p[0].n.length===3,s);await shot('5');
await p.keyboard.press('q');await p.evaluate(()=>__mt.choose((__mt.MD.by['505']||__mt.MD.by['505.0']).key));await p.waitForTimeout(300);await tch('touchStart',[[190,350]]);for(let i=1;i<=20;i++)await tch('touchMove',[[190+i*7,350+Math.sin(i/3)*25]]);await tch('touchEnd',[]);await p.waitForTimeout(100);s=await st();ok('freehand',s.n===2&&s.l.p[0].n.length>2,s.n);
await p.evaluate(()=>document.querySelector('#mPap').click());await p.waitForTimeout(400);await shot('6');await btn('Make a field sheet');await p.waitForTimeout(500);await shot('7');await btn('Cancel','#mbar');
await p.evaluate(()=>document.querySelector('#saveb').click());await p.waitForTimeout(400);await shot('8');console.log('errors',p.errs);await p.done()})().catch(e=>{console.error(e);process.exit(1)});
