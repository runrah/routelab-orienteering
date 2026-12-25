// computer: rectangle, circle, turn, measure, the colour window, select all, hiding the panel. Needs a map with ISOM 2017 symbols
const T=require('./t.js');(async()=>{const p=await T.start();const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300));await p.open(process.argv[2]);
await p.evaluate(()=>{__mt.setMode('m');const b=__mt.flat(__mt.MD.obj(Math.floor(__mt.MD.n/2))).bb;__mt.view({x:(b[0]+b[2])/2-1200,y:__mt.flip()-(b[1]+b[3])/2-900,w:2600})});await p.waitForTimeout(400);
const last=()=>p.evaluate(()=>{const o=__mt.FW.objs[__mt.FW.objs.length-1];return o&&{...o,len:__mt.flat(o).len,area:__mt.flat(o).area,n:__mt.FW.objs.length}});const pxs=await p.evaluate(()=>2600/document.querySelector('#stage').clientWidth);
await p.evaluate(()=>document.querySelector('#mSnap').click());
await p.evaluate(()=>__mt.choose('521'));await p.click('#mRect');await p.mouse.click(400,300);await p.mouse.click(500,350);await p.mouse.move(480,420);await p.waitForTimeout(100);await p.screenshot({path:'shots/t_rect.png'});await p.mouse.click(480,420);let o=await last();
ok('rectangle by clicks',o.n===1&&o.p[0].z&&o.p[0].n.length===4,[o.p[0].n.length,o.area/pxs/pxs]);
await p.keyboard.press('o');ok('key o',(await p.evaluate(()=>__mt.tool.how))==='circ');await p.mouse.move(700,300);await p.mouse.down();await p.mouse.move(740,300,{steps:4});await p.screenshot({path:'shots/t_circ.png'});await p.mouse.up();o=await last();ok('circle by dragging',o.n===2&&Math.abs(o.area/(Math.PI*1600*pxs*pxs)-1)<.03,o.area/(Math.PI*1600*pxs*pxs));
await p.evaluate(()=>__mt.choose('505'));await p.mouse.click(600,500);await p.mouse.click(630,500);o=await last();ok('circle as a closed line',o.n===3&&o.t===2&&o.p[0].z);
await p.keyboard.press('Escape');await p.keyboard.press('Escape');ok('esc to select',(await p.evaluate(()=>__mt.tool.t))==='sel');
await p.evaluate(()=>{__mt.sel=['f1']});await p.screenshot({path:'shots/t_sel.png'});const a0=await p.evaluate(()=>{const o=__mt.FW.objs[0];return [o.p[0].n.map(q=>[q.x,q.y]),__mt.flat(o).area]});
await p.keyboard.press('t');await p.mouse.move(520,360);await p.mouse.down();await p.mouse.move(450,460,{steps:5});await p.screenshot({path:'shots/t_turn.png'});await p.mouse.up();const a1=await p.evaluate(()=>{const o=__mt.FW.objs[0];return [o.p[0].n.map(q=>[q.x,q.y]),__mt.flat(o).area]});ok('turned, same size',Math.abs(a1[1]/a0[1]-1)<.01&&Math.hypot(a1[0][0][0]-a0[0][0][0],a1[0][0][1]-a0[0][0][1])>50,[a0,a1]);
await p.keyboard.press('z');const a2=await p.evaluate(()=>__mt.FW.objs[0].p[0].n[0].x);ok('undo turn',Math.abs(a2-a0[0][0][0])<.1);
await p.keyboard.press('m');await p.mouse.click(300,200);await p.mouse.click(400,200);await p.mouse.click(400,300);await p.mouse.move(300,310);await p.waitForTimeout(100);await p.screenshot({path:'shots/t_meas.png'});ok('measure',true,await p.evaluate(()=>[document.querySelector('#mInfo').textContent,__mt.tool.meas.length]));ok('expected m',true,200*pxs*.15);
await p.click('#mSel');
// colours
const vis=()=>p.evaluate(()=>[...document.querySelectorAll('#mapwrap g[c]')].filter(g=>getComputedStyle(g).display!=='none').length);const v0=await vis();
const pane=t=>p.evaluate(t=>[...document.querySelectorAll('#tabs button')].find(b=>b.textContent.startsWith(t)).click(),t);await pane('Colours');
await p.evaluate(()=>[...document.querySelectorAll('.cr')].find(d=>d.querySelector('.eyb')).querySelector('.eyb').click());ok('colour hidden',(await vis())===v0-1,[v0,await vis()]);
await p.evaluate(()=>[...document.querySelectorAll('.cr')].filter(d=>/brown/i.test(d.textContent)&&d.querySelector('.eyb'))[0].querySelector('.chip').click());await p.waitForTimeout(300);await p.screenshot({path:'shots/t_col.png'});ok('only this',(await vis())===1);
await p.evaluate(()=>__mt.setMode('c'));ok('all colours back in Courses',(await vis())===v0);await p.evaluate(()=>__mt.setMode('m'));ok('hidden again in Map',(await vis())===1);
await p.evaluate(()=>[...document.querySelectorAll('.wh .chip')].find(b=>/Show all \(/.test(b.textContent)).click());ok('show all',(await vis())===v0);
await pane('Symbols');await p.evaluate(()=>__mt.choose('204'));await p.click('#mtCurS .chip');ok('select all',(await p.evaluate(()=>__mt.sel.length))>1,await p.evaluate(()=>[__mt.sel.length,document.querySelector('#mInfo').textContent]));
await p.keyboard.press('Escape');await p.keyboard.press('p');await p.waitForTimeout(300);await p.screenshot({path:'shots/t_nop.png'});await p.click('#pshow');ok('panel back',await p.evaluate(()=>document.querySelector('#sheet').offsetWidth>0));
console.log(p.errs);await p.done()})().catch(e=>{console.log(e);process.exit(1)})
