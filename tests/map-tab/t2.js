// draw, edit, delete, undo, save on a computer with a mouse
const T=require('./t.js'),fs=require('fs');(async()=>{const p=await T.start();const F=process.argv[2],tag=process.argv[3];const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300));
await p.open(F);await p.evaluate(()=>__mt.setMode('m'));await p.waitForTimeout(300);
await p.evaluate(()=>{const s=document.querySelector('#mapwrap svg').getAttribute('viewBox').split(/[ ,]+/).map(Number);const b=__mt.flat(__mt.MD.obj(Math.floor(__mt.MD.n/2))).bb;const cx=(b[0]+b[2])/2,cy=__mt.flip()-(b[1]+b[3])/2;__mt.view({x:cx-1200,y:cy-900,w:2400})});await p.waitForTimeout(250);
const st=()=>p.evaluate(()=>({n:__mt.FW.objs.length,h:__mt.FW.hid.length,sel:__mt.sel,last:__mt.FW.objs[__mt.FW.objs.length-1]}));
const key=k=>p.keyboard.press(k);const click=(x,y)=>p.mouse.click(x,y);
const line=await p.evaluate(()=>(__mt.MD.by['505']||__mt.MD.by['505.0']).key),area=await p.evaluate(()=>['408','406','403'].find(k=>__mt.MD.by[k])),pt=await p.evaluate(()=>['204','109','203.1','203.100'].find(k=>__mt.MD.by[k]));
await p.evaluate(()=>document.querySelector('#mSnap').click()); // snap off
await p.click('.msy[data-k="'+line+'"]');
await click(300,300);await click(400,340);await p.mouse.move(500,300);await p.mouse.down();await p.mouse.move(540,260,{steps:4});await p.mouse.up();await click(620,330);await p.screenshot({path:'shots/'+tag+'_draft.png'});await key('Enter');let s=await st();ok('line drawn',s.n===1&&s.last.p[0].n.length===4&&!!s.last.p[0].n[2].o,s.last);
await p.click('.msy[data-k="'+area+'"]');await click(300,450);await click(420,450);await click(430,540);await click(320,560);await click(300,450);s=await st();ok('area closed by clicking first point',s.n===2&&s.last.t===3&&s.last.p[0].n.length===4,s.last);
await p.click('.msy[data-k="'+pt+'"]');await click(700,450);s=await st();ok('point',s.n===3&&s.last.t===1&&s.sel[0]==='f'+s.last.id,s.last);
await key('g');await p.click('.msy[data-k="521"]').catch(()=>{});const b521=await p.evaluate(()=>!!__mt.MD.by['521']);if(b521){await click(500,450);await click(600,470);await click(590,530);await click(495,520);await key('Enter');s=await st();const n=s.last.p[0].n;const ang=n.map((a,i)=>{const b=n[(i+1)%n.length],c=n[(i+2)%n.length];const u=[b.x-a.x,b.y-a.y],v=[c.x-b.x,c.y-b.y];return Math.abs((u[0]*v[0]+u[1]*v[1])/Math.hypot(...u)/Math.hypot(...v))});ok('right angles',ang.every(a=>a<.02),[n.length,ang])}await key('g');
await key('q');await p.click('.msy[data-k="'+line+'"]');await p.mouse.move(300,620);await p.mouse.down();for(let i=0;i<=40;i++)await p.mouse.move(300+i*8,620+Math.sin(i/5)*30);await p.mouse.up();s=await st();ok('freehand',s.last.p[0].n.length>4&&s.last.p[0].n.length<20,s.last.p[0].n.length);await key('q');
const n0=s.n;await p.screenshot({path:'shots/'+tag+'_drawn.png'});
// select the first line and move a node
await key('e');await click(350,320);s=await st();ok('select by clicking the line',s.sel.length===1&&s.sel[0]==='f1',s.sel);
await p.mouse.move(400,340);await p.mouse.down();await p.mouse.move(420,380,{steps:5});await p.mouse.up();s=await st();let q=await p.evaluate(()=>{const o=__mt.FW.objs.find(o=>o.id===1),a=o.p[0].n[1];return [__mt.scr(a.x,a.y),o.p[0].n.length]});ok('node dragged',Math.hypot(q[0].x-420,q[0].y-380)<3&&q[1]===4,q);
await key('z');q=await p.evaluate(()=>{const a=__mt.FW.objs.find(o=>o.id===1).p[0].n[1];return __mt.scr(a.x,a.y)});ok('undo',Math.hypot(q.x-400,q.y-340)<3,q);
await click(350,320);await p.evaluate(()=>[...document.querySelectorAll('#mbtn .chip')].find(b=>b.textContent==='Cut').click());await p.mouse.click(450,330);
s=await st();ok('cut',s.n===n0+1||(await p.evaluate(()=>document.querySelector('#toast').textContent)),s.n);if(s.n===n0+1){await p.evaluate(()=>[...document.querySelectorAll('#mbtn .chip')].find(b=>b.textContent==='Join').click());s=await st();ok('join',s.n===n0,s.n)}
// change and delete objects of the map itself
const base=await p.evaluate(()=>{const M=__mt.MD,out={};for(let i=0;i<M.n;i++){const o=M.obj(i);if(!o)continue;const a=o.p?o.p[0].n[0]:o,s=__mt.scr(a.x,a.y);if(s.x<250||s.x>850||s.y<60||s.y>690)continue;if(!out[o.t])out[o.t]=i}return out});console.log(base);
const three=Object.values(base).slice(0,3);for(const i of three){await p.evaluate(i=>{__mt.sel=['b'+i]},i);await p.evaluate(()=>[...document.querySelectorAll('#mbtn .chip')].find(b=>b.textContent==='Copy').click())}s=await st();ok('copies',s.n===n0+three.length,s.n);
const ln=base[2]??base[3];await p.evaluate(i=>{__mt.sel=['b'+i]},ln);const a=await p.evaluate(i=>{const o=__mt.MD.obj(i),a=o.p[0].n[0];return __mt.scr(a.x,a.y)},ln);await p.mouse.move(a.x,a.y);await p.mouse.down();await p.mouse.move(a.x+30,a.y+20,{steps:4});await p.mouse.up();s=await st();ok('correcting a map object makes a fieldwork copy',s.last.from&&s.last.from.i===ln&&s.h===1,{h:s.h,s:s.last.s});
const d1=three.find(i=>i!==ln);await p.evaluate(i=>__mt.del(['b'+i]),d1);s=await st();ok('delete',s.h===2);const vis=await p.evaluate(i=>[...document.querySelectorAll('#mapwrap [o="'+i+'"]')].map(e=>e.style.display),d1);ok('hidden in drawing',vis.length&&vis.every(v=>v==='none'),vis.length);
await p.screenshot({path:'shots/'+tag+'_edit.png'});
const out=await p.evaluate(()=>{const b=__mt.out();let s='';for(let i=0;i<b.length;i+=30000)s+=String.fromCharCode.apply(null,b.subarray?b.subarray(i,i+30000):[]);return typeof b==='string'?b:btoa(s)});
const ext=F.match(/\.\w+$/)[0];const o='out_'+tag+ext;fs.writeFileSync(o,ext==='.omap'&&!/^[A-Za-z0-9+/=\s]+$/.test(out.slice(0,200))?out:Buffer.from(out,'base64'));
if(ext==='.wcd'){const w=await p.evaluate(()=>{const b=__mt.bytes();let s='';for(let i=0;i<b.length;i+=30000)s+=String.fromCharCode.apply(null,b.subarray(i,i+30000));return btoa(s)});const B=Buffer.from(w,'base64');for(let i=0;i<4000;i++)if(B[i]===0xAD&&B[i+1]===0x0C){fs.writeFileSync('out_'+tag+'.ocd',B.subarray(i,i+B.readUInt32LE(i-8)));break}}
const sum=await p.evaluate(()=>({n:__mt.FW.objs.length,hid:__mt.FW.hid.length,base:__mt.MD.n,k:__mt.FW.objs.map(o=>[o.s,o.t,Math.round(__mt.flat(o).len)])}));
await p.evaluate(()=>__mt.flush());
// reload the same file: fieldwork is back
await p.reload();await p.open(F);const b2=await p.evaluate(()=>({n:__mt.FW.objs.length,hid:__mt.FW.hid.length,d:__mt.dirty(),els:document.querySelectorAll('#mapwrap [f]').length}));ok('back after reload',b2.n===sum.n&&b2.hid===sum.hid&&b2.els>0,b2);
// open the saved file on a clean device
const p2=await T.start();await p2.open(o);const r=await p2.evaluate(()=>({base:__mt.MD.n,n:__mt.FW.objs.length,hid:__mt.FW.hid.length,d:__mt.dirty(),k:__mt.FW.objs.map(o=>[o.s,o.t,Math.round(__mt.flat(o).len)])}));
ok('saved file read back: objects',r.base===sum.base-sum.hid+sum.n&&r.n===sum.n&&!r.d,{r:[r.base,r.n,r.hid,r.d],want:[sum.base-sum.hid+sum.n,sum.n]});ok('same shapes',r.k.every((x,i)=>x[0]===sum.k[i][0]&&x[1]===sum.k[i][1]&&Math.abs(x[2]-sum.k[i][2])<=4),[r.k,sum.k]);
console.log('errors',p.errs.slice(0,5),p2.errs.slice(0,5));await p.done();await p2.done()})().catch(e=>{console.log(e);process.exit(1)})
