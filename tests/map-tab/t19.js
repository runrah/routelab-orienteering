// Time for crossing streams and ditches. node t19.js map.wcd   lines of 304, 305 and 306 drawn across a quiet line, for several classes, and over a path
const T=require('./t.js'),fs=require('fs');(async()=>{const p=await T.start({phone:true,html:process.env.HTML});const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300));
await p.open({name:'map.wcd',mimeType:'application/octet-stream',buffer:fs.readFileSync(process.argv[2])});
const S=await p.evaluate(async()=>{await __wcdTest.auto(0,1);const k=__wcdTest.grid().k,L=30/k;
  for(const c of Object.values(__wcdTest.ctls()))for(let a=0;a<40;a++){const x=c.x+(a%8-4)*50/k,y=c.y+(Math.floor(a/8)-2)*50/k,q=[[x-L,y],[x+L,y]],s=__wcdTest.an(q);if(s.inv||s.streams)continue;
    let near=false;for(let i=-6;i<=6;i++)for(let j=-6;j<=6;j++)if(!['forest','open','rough','slow','walk'].includes(__wcdTest.sym([x+i*5/k,y+j*5/k]).cls))near=true;if(!near)return q}});
if(!S){console.log('FAIL no quiet place');process.exit(1)}
const x=Math.round((S[0][0]+S[1][0])/2),y=Math.round(S[0][1]),d=Math.round((S[1][0]-S[0][0])/4),put=L=>p.evaluate(o=>{__mt.setMode('m');__mt.setFW(o);__mt.setMode('r')},L),line=(id,s,a,b)=>({id,s,t:2,p:[{n:[{x:a[0],y:a[1]},{x:b[0],y:b[1]}],z:false}]});
const sec=set=>p.evaluate(([S,set])=>__wcdTest.an(S,set),[S,set]).then(r=>[r.streams,Math.round(r.streamPen*100)/100]),C={H21:[217,1],top:[190,1],H65:[313,1.2],H85:[455,1.4]};
const want={304:{H21:3,top:2.63,H65:5.19,H85:6},305:{H21:1,top:.88,H65:1.73,H85:2},306:{H21:.5,top:.44,H65:.87,H85:1}};
for(const s in want){await put([line(1,'isom:'+s,[x,y-d],[x,y+d])]);for(const c in C){const r=await sec({key:c,pace:C[c][0],terrG:C[c][1],climbS:.5});ok(s+' '+c,r[0]===1&&Math.abs(r[1]-want[s][c])<.011,r)}}
await put([line(1,'isom:304',[x,y-d],[x,y+d]),line(2,'isom:505',[x-d,y],[x+d,y])]);ok('no time on a path',(await sec(null))[1]===0,await sec(null));
await put([]);await p.done();ok('no errors',!p.errs.length,p.errs)})().catch(e=>{console.error(e);process.exit(1)});
