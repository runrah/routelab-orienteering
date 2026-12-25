const {chromium}=require('playwright-core');const fs=require('fs');
(async()=>{const b=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--no-sandbox']});
const p=await b.newPage({viewport:{width:390,height:844}});p.on('pageerror',e=>console.log('ERR',e.message));
await p.goto('file:///home/user/build/test.html');await p.setInputFiles('#file','/home/user/build/map.wcd');
await p.waitForFunction(()=>window.__ev('courses.length>0'),{timeout:60000});
const shapes=JSON.parse(fs.readFileSync('shapes.json'));
const r=await p.evaluate((shapes)=>window.__ev(`(()=>{const A=buildAN(),k=A.k;const cs=Object.values(controls);const hx=cs.map(c=>c.x),hy=cs.map(c=>c.y);
 const box=[Math.min(...hx),Math.min(...hy),Math.max(...hx),Math.max(...hy)];
 // hull
 const pt=cs.map(c=>[c.x,c.y]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]);const cr=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);const half=q=>{const h=[];for(const z of q){while(h.length>1&&cr(h[h.length-2],h[h.length-1],z)<=0)h.pop();h.push(z)}h.pop();return h};const hull=[...half(pt),...half([...pt].reverse())];
 const inn=z=>hull.every((a,i)=>cr(a,hull[(i+1)%hull.length],z)>=0);
 let sd=7;const rnd=()=>(sd=(sd*16807)%2147483647)/2147483647;const out=[];
 for(const s of window.__sh){for(let t=0;t<12;t++){const c=cs[Math.floor(rnd()*cs.length)],an=rnd()*6.283,co=Math.cos(an),si=Math.sin(an);const P=s.map(q=>[c.x+(co*q[0]-si*q[1])/k,c.y+(si*q[0]+co*q[1])/k]);if(!P.every(inn))continue;
  const S=analyse({pts:P});if(!S)break;
  const dp=(P,e)=>{if(P.length<3)return P;let m=0,mi=0;const [a,b]=[P[0],P[P.length-1]];const L=Math.hypot(b[0]-a[0],b[1]-a[1])||1e-9;for(let i=1;i<P.length-1;i++){const d=Math.abs(cr(a,b,P[i]))/L;if(d>m){m=d;mi=i}}return m>e?[...dp(P.slice(0,mi+1),e).slice(0,-1),...dp(P.slice(mi),e)]:[a,b]};
  const Q=dp(P,8/k),S2=analyse({pts:Q});const onp=S.ticks.filter(t=>t.onP);const w=t=>t.cat===3?2.5:5;
  const sg=S=>S.samples.reduce((a,s)=>a+(PATH_M[s.cls]?0:sideGrad(s.x,s.y,s.dx,s.dy)*s.len),0);
  out.push({P,by:S.by,V:S.V,nC:S.nC,nF:S.nF,Vp:onp.reduce((a,t)=>a+w(t),0),dist:S.dist,side:sg(S),V2:S2.V,dist2:S2.dist,side2:sg(S2)});break}}
 return {k,box,flipSum,out,vb:document.querySelector('#mapwrap svg').getAttribute('viewBox')}})()`.replace('window.__sh',JSON.stringify(shapes))),shapes);
const svg=await p.evaluate(()=>{const g=document.querySelector('#mapwrap svg');return g.outerHTML});
const m=200/r.k,[x0,y0,x1,y1]=[r.box[0]-m,r.box[1]-m,r.box[2]+m,r.box[3]+m],sc=r.k/0.846;
const w=Math.round((x1-x0)*sc),h=Math.round((y1-y0)*sc);r.org=[x0,y1,sc];r.wh=[w,h];
fs.writeFileSync('conv.json',JSON.stringify(r));console.log(r.out.length,w,h,r.k,r.vb,r.flipSum);
const q=await b.newPage({viewport:{width:w,height:h}});await q.setContent('<body style="margin:0;background:#fff">'+svg+'</body>');
await q.evaluate(([x,y,w,h,W,H])=>{const s=document.querySelector('svg');s.setAttribute('viewBox',[x,y,w,h].join(' '));s.setAttribute('width',W);s.setAttribute('height',H);s.style.cssText='display:block;width:'+W+'px;height:'+H+'px'},[x0,r.flipSum-y1,x1-x0,y1-y0,w,h]);
await q.screenshot({path:'/tmp/gps/map/map.png',timeout:100000});await b.close()})()
