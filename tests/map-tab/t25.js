// t25.js pc|phone: routes on a ski map: over the green tracks, joined where they cross, and through the snow only when it is short. A made-up map
const T=require('./t.js');(async()=>{const phone=process.argv[2]==='phone',tag=phone?'phone':'pc',p=await T.start({phone,html:process.env.HTML});let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log(c?'ok  ':'FAIL',tag,n,x===undefined?'':JSON.stringify(x).slice(0,400))};
const base=await p.evaluate(()=>__nw.omap({set:'isskiom',scale:10000,w:2000,h:2000,at:null}));
const id=c=>+base.match(new RegExp('id="(\\d+)" code="'+c.replace('.','\\.')+'"'))[1];
// metres to map units of 0.001 mm, y down
const L=(c,pts,closed)=>'<object type="1" symbol="'+id(c)+'"><coords count="'+(pts.length+(closed?1:0))+'">'+[...pts,...(closed?[pts[0]]:[])].map((q,i,a)=>Math.round(q[0]*100)+' '+Math.round(-q[1]*100)+(closed&&i===a.length-1?' 18':'')).join(';')+';</coords></object>';
const map=objs=>base.replace(/<objects count="0">/,'<objects count="'+objs.length+'">'+objs.join(''));
const open=async(name,objs)=>{await p.evaluate(()=>0);await p.open({name:name+'.omap',mimeType:'application/xml',buffer:Buffer.from(map(objs))});await p.waitForTimeout(300)};
// the search itself, from a to b in metres
const go=(a,b)=>p.evaluate(async([a,b])=>{const u=v=>({x:v[0]*10,y:v[1]*10}),R=await __ski.routes(u(a),u(b));return R.map(r=>{const st=__ski.analyse(r.pts);return {t:Math.round(st.time),d:Math.round(st.dist),by:Object.fromEntries(Object.entries(st.by).map(([k,v])=>[k,Math.round(v)])),bad:st.invalid}})},[a,b]);
// 1: a short slow track (600 m) and a wide one round it (850 m): the wide one wins
await open('k1',[L('804',[[-300,0],[300,0]]),L('802',[[-300,0],[-200,-200],[200,-200],[300,0]])]);
let r=await go([-300,0],[300,0]);ok('a ski map',await p.evaluate(()=>__mt.kind())==='isskiom');ok('wide track before a slow one',r.length>1&&r[0].by.sk2>800&&r[1].by.sk4>550,r);
// 2: two tracks that cross in the middle, without a common point
await open('k2',[L('801',[[-300,-300],[300,300]]),L('801',[[-300,300],[300,-300]])]);
r=await go([-300,-300],[300,-300]);ok('tracks that cross are joined',r.length&&!(r[0].by.sko>5)&&Math.abs(r[0].d-849)<15,r);
await open('k2b',[L('801',[[-300,-300],[300,300]]),L('801',[[-300,300],[300,-300]]),L('512',[[-8,-8],[8,8]])]);
ok('not at a bridge',await p.evaluate(()=>__ski.dbg().join)===false);
// 3: 25 m of snow between two tracks against a long way round
await open('k3',[L('802',[[-300,0],[0,0]]),L('802',[[0,25],[300,25]]),L('802',[[-300,0],[-300,600],[300,600],[300,25]])]);
r=await go([-300,0],[300,25]);ok('a short cut through the snow',r.length&&r[0].by.sko>15&&r[0].by.sko<45,r);
// 4: a lake that may be crossed and one that may not
const lake=[[-60,-250],[60,-250],[60,250],[-60,250]];
const edge=[L('101',[[-400,-400],[400,-400]]),L('101',[[-400,400],[400,400]])];
await open('k4',[...edge,L('301.1',lake,true)]);r=await go([-200,0],[200,0]);ok('over a frozen lake',r.length&&Math.abs(r[0].d-400)<10,r);
await open('k5',[...edge,L('301.2',lake,true)]);r=await go([-200,0],[200,0]);ok('round forbidden water',r.length&&r[0].d>550&&!r[0].bad,r);
// 5: uphill costs more than downhill, on the same track
await open('k6',[L('802',[[-300,0],[300,0]]),...[-200,-100,0,100,200].map(x=>L('101',[[x,-400],[x,400]]))]);
r=await go([-300,0],[300,0]);ok('contours cost time',r.length&&r[0].t>600*.17/.95,r);
await p.evaluate(()=>__mt.setMode('r'));await p.waitForTimeout(300);await p.screenshot({path:'shots/SK_'+tag+'.png'});
ok('no errors',!p.errs.length,p.errs);console.log(bad?bad+' FAILED':'all ok');await p.done();process.exit(bad?1:0)})()
