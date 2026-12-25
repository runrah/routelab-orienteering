const T=require('./t.js'),fs=require('fs'),cp=require('child_process');(async()=>{const F=process.argv[2],tag=process.argv[3],p=await T.start();const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,400));
await p.open(F);await p.evaluate(()=>__mt.setMode('m'));await p.waitForTimeout(300);await p.click('#mPap');await p.waitForTimeout(200);
const btn=(t,r='body')=>p.evaluate(([t,r])=>{const b=[...document.querySelectorAll(r+' button')].find(b=>b.textContent.startsWith(t)&&b.offsetParent);if(!b)return false;b.click();return true},[t,r]);
ok('make button',await btn('Make a field sheet'));await p.waitForTimeout(300);await p.screenshot({path:'shots/'+tag+'_frame.png'});
const [dl]=await Promise.all([p.waitForEvent('download',{timeout:30000}),btn('Make PDF')]);const pdf='/tmp/'+tag+'.pdf';await dl.saveAs(pdf);console.log(dl.suggestedFilename(),fs.statSync(pdf).size);
cp.execSync('pdftoppm -r 200 -png -singlefile '+pdf+' /tmp/'+tag);for(const m of ['scan','photo'])cp.execSync('python3 photo.py /tmp/'+tag+'.png /tmp/'+tag+'_'+m+'.jpg '+m);
const S=await p.evaluate(()=>__mt.FW.sheets[0]);
for(const m of ['scan','photo']){
 const n0=await p.evaluate(()=>__mt.scans.length);const [fc]=await Promise.all([p.waitForEvent('filechooser'),btn('Load a scan')]);await fc.setFiles('/tmp/'+tag+'_'+m+'.jpg');await p.waitForSelector('#lu_ok',{timeout:20000});
 ok(m+': marks found',await p.evaluate(()=>__mt.pairs.auto),await p.evaluate(()=>__mt.pairs.c.map(q=>q.map(Math.round))));await p.waitForTimeout(200);await p.screenshot({path:'shots/'+tag+'_'+m+'_lu.png'});
 await p.click('#lu_ok');await p.waitForFunction(n=>__mt.scans.length>n,n0,{timeout:20000}).catch(()=>{});await p.waitForTimeout(600);
 const r=await p.evaluate(async S=>{const s=__mt.scans[__mt.scans.length-1];if(!s)return null;const b=await createImageBitmap(s.blob),c=document.createElement('canvas');c.width=b.width;c.height=b.height;const x=c.getContext('2d');x.drawImage(b,0,0);
  const u=(S.m[1][0]-S.m[0][0])/(297-2*8-10),ox=S.m[0][0]-13*u,oy=S.m[0][1]+13*u; // mm on the sheet to map
  return {w:c.width,h:c.height,u,d:[[60,50],[230,60],[150,105],[70,160],[240,150]].map(q=>{const X=ox+q[0]*u,Y=oy-q[1]*u,px=(X-s.m[0])/s.m[2]*c.width,py=(Y-s.m[1])/s.m[5]*c.height,R=Math.round(4*u/s.m[2]*c.width),D=x.getImageData(px-R,py-R,2*R,2*R).data;let n=0,a=0,e=0;for(let i=0;i<4*R*R;i++)if(D[4*i]-Math.max(D[4*i+1],D[4*i+2])>70){n++;a+=i%(2*R);e+=Math.floor(i/2/R)}return [n,(a/n-R+.5)*s.m[2]/c.width/u,(e/n-R+.5)*s.m[2]/c.width/u].map(v=>+v.toFixed(2))})}},S);
 ok(m+': pen dots within 0.3 mm on paper',r&&r.d.every(q=>Math.hypot(q[1],q[2])<.3),r);await p.screenshot({path:'shots/'+tag+'_'+m+'_on.png'})}
await btn('Only the pen');await p.evaluate(()=>{const b=[...document.querySelectorAll('button')].filter(b=>b.textContent==='Hide');b[b.length-1].click()});await p.waitForTimeout(1500);await p.screenshot({path:'shots/'+tag+'_pen.png'});
console.log(await p.evaluate(()=>__mt.scans.map(s=>[s.name,s.on,s.pen,!!s.penB])));await p.evaluate(()=>__mt.setMode('c'));await p.waitForTimeout(500);ok('no scan in Courses',await p.evaluate(()=>!document.querySelector('image.mscan')&&__mt.scans.length===2));await p.screenshot({path:'shots/crs.png'});await p.evaluate(()=>__mt.setMode('m'));await p.waitForTimeout(200);ok('scan back in Map',await p.evaluate(()=>!!document.querySelector('image.mscan')));console.log('errors',p.errs);
await p.done()})().catch(e=>{console.error(e);process.exit(1)});
