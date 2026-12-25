// t23.js pc|phone: route choices on a mountain bike map (ISMTBOM 2022): riding speeds, no riding off the tracks, closed tracks, elite classes only. The map is made up; needs no map of your own
const T=require('./t.js');(async()=>{const phone=process.argv[2]==='phone',tag=phone?'phone':'pc',p=await T.start({phone,html:process.env.HTML});let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log(c?'ok  ':'FAIL',tag,n,x===undefined?'':JSON.stringify(x).slice(0,400))};
// objects in metres, y up; 1:10 000, so 1 m = 100 units in the file
const make=(objs,rep=[],set='ismtbom')=>p.evaluate(([objs,rep,set])=>{let t=__nw.omap({set,scale:10000,w:3000,h:3000,at:null});for(const [a,b] of rep)t=t.split(a).join(b);
  const X=objs.map(([code,pts,area])=>{const m=t.match(new RegExp('<symbol [^>]*code="'+code.replace('.','\\.')+'"[^>]*>'));if(!m)throw new Error('no symbol '+code);const P=area?pts.concat([pts[0]]):pts;
    return '<object type="1" symbol="'+/ id="(\d+)"/.exec(m[0])[1]+'"><coords count="'+P.length+'">'+P.map((q,i)=>q[0]*100+' '+-q[1]*100+(area&&i===P.length-1?' 18':'')).join(';')+';</coords></object>'});
  return t.replace(/<objects count="0">/,'<objects count="'+X.length+'">'+X.join(''))},[objs,rep,set]);
const open=async(n,x)=>{await p.open({name:n+'.omap',mimeType:'application/xml',buffer:Buffer.from(x)});await p.waitForTimeout(300)};
const find=(a,b)=>p.evaluate(async([a,b])=>{const L=await __wcdTest.find({x:a[0]*10,y:a[1]*10},{x:b[0]*10,y:b[1]*10});return L.map(r=>({t:Math.round(r.time),top:Math.max(...r.pts.map(q=>q[1]))/10,low:Math.min(...r.pts.map(q=>q[1]))/10}))},[a,b]);
const at=(x,y)=>p.evaluate(q=>__wcdTest.sym(q),[x*10,y*10]);
const A=[-500,0],B=[500,0],slow=['819',[A,B]],loop=['815',[A,[-500,500],[500,500],B]],frame=['815',[[-900,-900],[900,-900]]];
await open('m1',await make([slow,loop,frame]));
ok('kind',await p.evaluate(()=>__mt.kind()==='ismtbom'));
let L=await find(A,B);ok('fast way round beats the slow straight track',L.length>1&&L[0].top>490&&L.some(r=>r.top<20),L);
// 2000 m at 87.5 % and 1000 m at 37.5 % of 127 s/km
ok('times follow the tracks',Math.abs(L[0].t-290)<6&&Math.abs(L.find(r=>r.top<20).t-339)<8,L);
let r=await at(0,200);ok('off the tracks is closed',r.cls==='blocked'&&/Off the tracks/.test(r.why),r);ok('track classes',(await at(0,0)).cls==='mbSlow'&&(await at(0,500)).cls==='mbFast');
await open('m2',await make([slow,loop,frame,['716',[[-200,500],[200,500]]]],[['code="817"','code="716"']]));L=await find(A,B);ok('a closed track is not used',L.length===1&&L[0].top<20,L);
await open('m3',await make([slow,loop,frame,['518',[[0,-50],[0,50]]]]));L=await find(A,B);ok('a fence that the track goes through is a gate',L.some(r=>r.top<20),L);
await open('m4',await make([['815',[A,[-100,0]]],['815',[[100,0],B]],frame]));L=await find(A,B);ok('no way where the tracks do not meet',!L.length,L);
await open('m5',await make([['815',[A,[-100,0]]],['815',[[100,0],B]],frame,['824',[[-120,-60],[120,-60],[120,60],[-120,60]],true]]));L=await find(A,B);ok('over open land where riding is allowed',L.length===1&&L[0].t>140&&L[0].t<175,L);
await open('m6',await make([['815',[A,[-100,0]]],['815',[[100,0],B]],frame,['824',[[-120,-60],[120,-60],[120,60],[-120,60]],true],['521',[[-20,-61],[20,-61],[20,61],[-20,61]],true]]));L=await find(A,B);ok('not through a building',!L.length,L);
// two tracks that cross in the middle of a line, without a shared point: a crossing, but not at a bridge
const X=[['815',[[-500,-300],[500,300]]],['815',[[-500,300],[500,-300]]],frame];await open('mx',await make(X));L=await find([-500,-300],[500,-300]);ok('tracks that cross are joined',L.length===1&&L[0].t>160&&L[0].t<180,L);
// the symbols of 2010
await open('m7',await make([['835',[A,B]],['831',loop[1]],['831',frame[1]]],[['code="819"','code="835"'],['code="815"','code="831"']]));L=await find(A,B);ok('older symbol numbers',L.length>1&&L[0].top>490,L);
// settings
await open('m8',await make([slow,loop,frame]));await p.evaluate(()=>document.querySelector('#aSet').click());await p.waitForTimeout(200);
const S=await p.evaluate(()=>({t:document.querySelector('#mbox').innerText,c:[...document.querySelectorAll('#b_cls option')].map(o=>o.textContent)}));
ok('settings: elite only, riding speeds',S.c.join()==='M21 elite,W21 elite'&&/medium riding/.test(S.t)&&!/Forest hardness/.test(S.t),S.c);await p.screenshot({path:'shots/V_'+tag+'_settings.png'});
await p.evaluate(()=>{const e=document.querySelector('#b_cls');e.value='D21';e.onchange()});L=await find(A,B);ok('W21 takes longer',L[0].t>330&&L[0].t<350,L);
await p.evaluate(()=>{const e=document.querySelector('#b_off');e.checked=true;e.onchange()});ok('pushing allowed',(await at(0,200)).cls==='mbOff');
await p.evaluate(()=>document.querySelector('#b_reset').click());await p.evaluate(()=>__wcdTest.grid());await find(A,B);ok('reset',(await at(0,200)).cls==='blocked');await p.evaluate(()=>document.querySelector('#b_ok').click());
// forest maps are as before
await open('m9',await make([['505',[A,B]],['505',[[-500,400],[500,-400]]]],[],'isom'));await find(A,B);ok('a forest map has forest rules',(await at(0,200)).cls==='forest'&&(await at(0,0)).cls==='path'&&await p.evaluate(()=>__mt.kind()===''));
ok('no errors',!p.errs.length,p.errs);await p.done();process.exit(bad?1:0)})().catch(e=>{console.error(e);process.exit(1)});
