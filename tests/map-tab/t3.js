// AutOmap's zip, uncertain list, fieldwork moved to a "newer" run (objects shifted order, other angle and origin), save .ocd
const T=require('./t.js'),fs=require('fs');const Z=process.argv[2];(async()=>{const p=await T.start();const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,400));
await p.setInputFiles('#file',Z);await p.waitForFunction(()=>window.__mt&&__mt.info()&&__mt.dem(),null,{timeout:20000}).catch(()=>{});await p.waitForTimeout(500);
ok('opened',await p.evaluate(()=>__mt.MD&&__mt.MD.n)>0,await p.evaluate(()=>[__mt.name(),__mt.MD&&__mt.MD.n,__mt.info()&&__mt.info().size,!!__mt.dem(),__mt.MD.syms.length,document.querySelector('#rail').className]));
console.log(await p.evaluate(()=>{const M=__mt.info(),u=__mt.unc(),by={};for(const q of u)by[q.basis]=(by[q.basis]||0)+1;return {by,first:u[0],d:__mt.dem()&&[__mt.dem().on,__mt.dem().src,__mt.dem().rms]}}));
await p.evaluate(()=>{[...document.querySelectorAll('#tabs .chip')].find(b=>/^Check/.test(b.textContent)).click()});await p.waitForTimeout(100);await p.evaluate(()=>[...document.querySelectorAll('#list .chip')].find(b=>/Show on the map/.test(b.textContent)).click());await p.waitForTimeout(200);await p.screenshot({path:'shots/auto1.png'});
// fieldwork: correct a line, delete an area, new boulder
const r=await p.evaluate(()=>{const M=__mt.MD,o=[];for(let i=0;i<M.n;i++){const q=M.obj(i);if(q)o.push([i,q.s,q.t,Math.round(__mt.flat(q).len)])}return o});
const ln=r.filter(q=>q[2]===2&&q[3]>300&&q[3]<4000)[3],ar=r.filter(q=>q[2]===3&&q[3]>300&&q[3]<4000)[2];console.log(ln,ar);
await p.evaluate(([l,a])=>{const o=__mt.MD.obj(l),n=o.p[0].n,k=n.length>>1;const P=__mt.scr(n[k].x,n[k].y);window.__P={x:n[k].x,y:n[k].y};__mt.view({x:n[k].x-600,y:__mt.flip()-n[k].y-400,w:1500});__mt.sel=['b'+l]},[ln[0],ar[0]]);await p.waitForTimeout(250);
const a=await p.evaluate(()=>__mt.scr(__P.x,__P.y));await p.mouse.move(a.x,a.y);await p.mouse.down();await p.mouse.move(a.x+25,a.y-35,{steps:5});await p.mouse.up();
await p.evaluate(a=>__mt.del(['b'+a]),ar[0]);await p.evaluate(()=>__mt.choose('204'));await p.mouse.click(300,650);
const f0=await p.evaluate(()=>({n:__mt.FW.objs.length,h:__mt.FW.hid.length,b:[__mt.FW.objs[1].x,__mt.FW.objs[1].y]}));ok('fieldwork',f0.n===2&&f0.h===2,f0);
await p.evaluate(()=>__mt.flush());await p.waitForTimeout(100);
const b=Buffer.from(await p.evaluate(()=>{const b=__mt.out();let s='';for(let i=0;i<b.length;i+=30000)s+=String.fromCharCode.apply(null,b.subarray(i,i+30000));return btoa(s)}),'base64');fs.writeFileSync('out_auto.ocd',b);
// everything of the map deleted: only the fieldwork left, to see it in Mapper
const only=Buffer.from(await p.evaluate(()=>{const L=[];for(let i=0;i<__mt.MD.n;i++)if(!__mt.FW.hid.some(h=>h.i===i)&&__mt.MD.obj(i))L.push('b'+i);__mt.del(L);const b=__mt.bytes();let s='';for(let i=0;i<b.length;i+=30000)s+=String.fromCharCode.apply(null,b.subarray(i,i+30000));document.querySelector('#mUn').click();return btoa(s)}),'base64');fs.writeFileSync('out_only.ocd',only);
// a newer run: same place, map turned by 3 degrees and another origin, objects in reverse order
const {readOcad}=require('ocad2geojson');const zip=require('child_process').execSync('unzip -p "'+Z+'" "*.ocd"',{maxBuffer:1e8});let n2=Buffer.from(zip);const o=await readOcad(Buffer.from(zip),{quietWarnings:true}),crs=o.getCrs();console.log({E:crs.easting,N:crs.northing,g:crs.grivation,s:crs.scale});
const k=crs.scale/1e5,A=crs.grivation,A2=A+3*Math.PI/180,E2=crs.easting+120,N2=crs.northing-80;const mv=(x,y)=>{const E=crs.easting+k*(Math.cos(A)*x+Math.sin(A)*y)-E2,N=crs.northing+k*(-Math.sin(A)*x+Math.cos(A)*y)-N2;return [(Math.cos(A2)*E-Math.sin(A2)*N)/k,(Math.sin(A2)*E+Math.cos(A2)*N)/k]};
for(const q of o.objects){let e=q.objIndex.pos+56;for(let i=0;i<q.coordinates.length;i++){const x=n2.readInt32LE(e),y=n2.readInt32LE(e+4),[X,Y]=mv(x>>8,y>>8);n2.writeInt32LE((Math.round(X)*256)|(x&255),e);n2.writeInt32LE((Math.round(Y)*256)|(y&255),e+4);e+=8}}
// parameter string 1039 in place: same length text is needed
const s=n2.toString('latin1'),m=/\tm\d+[^\0]*?\tx[-\d.]+\ty[-\d.]+[^\0]*/.exec(s);console.log(JSON.stringify(m&&m[0]));
let t=m[0].replace(/\tx[-\d.]+/,x=>'\tx'+E2.toFixed(3)).replace(/\ty[-\d.]+/,'\ty'+N2.toFixed(3)).replace(/\ta[-\d.]+/,'\ta'+(A2*180/Math.PI).toFixed(3));console.log(JSON.stringify(t));if(t.length>m[0].length)t=t.replace(/(\.\d)\d*(?=\t|$)/g,'$1');n2.write(t.padEnd(m[0].length,'\0'),m.index,'latin1');fs.writeFileSync('/tmp/map.ocd',n2);
await p.evaluate(()=>[...document.querySelectorAll('#tabs .chip')].find(b=>b.textContent==='Layers').click());
const [fc]=await Promise.all([p.waitForEvent('filechooser'),p.evaluate(()=>[...document.querySelectorAll('#list .chip')].find(b=>/newer map/.test(b.textContent)).click())]);await fc.setFiles('/tmp/map.ocd');await p.waitForTimeout(2500);
const f1=await p.evaluate(()=>({n:__mt.FW.objs.length,hid:__mt.FW.hid.map(h=>[h.i,h.s,h.by,h.dup]),msg:__mt.msg,b:[__mt.FW.objs[1].x,__mt.FW.objs[1].y]}));const w=mv(...f0.b);
ok('moved to the newer map',f1.n===2&&f1.hid.some(h=>h[0]===ln[0])&&f1.hid.some(h=>h[0]===ar[0])&&Math.hypot(f1.b[0]-w[0],f1.b[1]-w[1])<3,{f1,w});await p.evaluate(()=>__mt.setMode('m'));await p.evaluate(()=>[...document.querySelectorAll('#tabs .chip')].find(b=>b.textContent==='Layers').click());await p.waitForTimeout(200);await p.screenshot({path:'shots/auto2.png'});
console.log('errors',p.errs.slice(0,6));await p.done()})().catch(e=>{console.log(e);process.exit(1)})
