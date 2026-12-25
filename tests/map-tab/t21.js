// t21.js pc|phone: maps that the route finder is not made for (MTBO, ski) and the betas say so wherever routes and times are shown, and forest maps do not. Needs no map of your own
const T=require('./t.js');(async()=>{const phone=process.argv[2]==='phone',tag=phone?'phone':'pc',p=await T.start({phone,html:process.env.HTML});let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log(c?'ok  ':'FAIL',tag,n,x===undefined?'':JSON.stringify(x).slice(0,300))};
ok('front page',await p.evaluate(()=>/beta for sprint maps/.test(document.querySelector('#home').innerText)));await p.screenshot({path:'shots/U_'+tag+'_home.png'});
const map=(set,o={})=>p.evaluate(([set,o])=>{let t=__nw.omap({set,scale:o.scale||(set==='issprom'?4000:10000),w:1200,h:1200,at:null});for(const [a,b] of o.rep||[])t=t.split(a).join(b);return t},[set,o]);
const open=async(name,xml)=>{await p.open({name:name+'.omap',mimeType:'application/xml',buffer:Buffer.from(xml)});await p.waitForTimeout(300)};
const see=()=>p.evaluate(()=>({pill:document.querySelector('#rkp').classList.contains('on')?document.querySelector('#rkp').textContent:'',card:(document.querySelector('#list .rkw')||{innerText:''}).innerText,tag:/not reliable/.test(document.querySelector('#list').innerText)}));
const click=s=>p.evaluate(s=>document.querySelector(s).click(),s),shot=n=>p.screenshot({path:'shots/U_'+tag+'_'+n+'.png'});
const course=async()=>{await p.evaluate(()=>{__mt.setMode('c');document.querySelector('#modal').classList.remove('on')});await p.waitForTimeout(300);const X=phone?0:350;
  if(phone&&await p.evaluate(()=>document.querySelector('#sheet').classList.contains('open')))await click('#dpan');
  const tap=async(x,y)=>{phone?await p.touchscreen.tap(x+X,y):await p.mouse.click(x+X,y);await p.waitForTimeout(250)},tool=async o=>{await p.evaluate(o=>{const b=document.querySelector('#etools [data-o="'+o+'"]');if(!b.classList.contains('on'))b.click()},o);await p.waitForTimeout(100)};
  await tool('s');await tap(150,250);await tool('f');await tap(290,560);
  await p.evaluate(()=>{[...document.querySelectorAll('#list button,#crow button')].find(b=>b.textContent==='+ New course').click();document.querySelector('#n_ok').click()});await p.waitForTimeout(300);
  if(phone&&await p.evaluate(()=>document.querySelector('#sheet').classList.contains('open')))await click('#dpan');await tool('c');await tap(280,330);await tap(160,450);
  await p.waitForFunction(()=>__wcdTest.ed().left===0,null,{timeout:20000});return p.evaluate(()=>__wcdTest.seqs())};
for(const [set,word] of [['issprom','Sprint'],['ismtbom','MTBO'],['isskiom','Ski'],['isom','']]){
  await open('u-'+set,await map(set));const C=await course();ok(set+' has a course',C.length===1&&C[0][1].length===4,C);
  if(phone)await p.evaluate(()=>{if(!document.querySelector('#sheet').classList.contains('open'))document.querySelector('#dpan').click()});await p.waitForTimeout(200);
  let s=await see();ok(set+' Courses tab',word?s.card.includes(word==='MTBO'?'MTBO routes (beta): do not trust them yet':set==='issprom'?'Sprint (beta): check the routes':set==='isskiom'?'Ski routes (beta): do not trust the routes':word+' routes are not made yet')&&(s.tag||set==='issprom'):!s.card&&!s.tag,s);ok(set+' no label over the course tools',!s.pill);if(set==='issprom')await shot('courses');
  await p.evaluate(()=>{const b=[...document.querySelectorAll('#tabs button')].find(b=>b.textContent.startsWith('Check'));b&&b.click()});await p.waitForTimeout(600);s=await see();ok(set+' Check',word?!!s.card:!s.card,s);
  await p.evaluate(()=>{__mt.setMode('r');__wcdTest.enter(0,0)});await p.waitForTimeout(300);await p.evaluate(()=>__wcdTest.auto(0,0));await p.waitForTimeout(400);
  const t=await p.evaluate(()=>document.querySelector('#toast').textContent);ok(set+' after a search',word?t.includes('Do not trust them')||set==='issprom'&&t.includes('Sprint routes are a beta')||set==='ismtbom'&&t.includes('No passable route'):!t.includes('Do not trust them'),t);
  await p.evaluate(()=>{if(!document.querySelector('#tglA').classList.contains('on'))document.querySelector('#tglA').click();[...document.querySelectorAll('#tabs button')].find(b=>b.textContent==='Analysis').click()});
  if(phone)await p.evaluate(()=>{if(!document.querySelector('#sheet').classList.contains('open'))document.querySelector('#dpan').click()});await p.waitForTimeout(300);
  s=await see();ok(set+' Routes tab',word?s.pill.includes(word)&&!!s.card&&(s.tag||set==='issprom'):!s.pill&&!s.card&&!s.tag,s);await shot('routes_'+set);
  if(phone){await p.evaluate(()=>{if(document.querySelector('#sheet').classList.contains('open'))document.querySelector('#dpan').click()});await p.waitForTimeout(3500);await shot('map_'+set)}
  const cross=await p.evaluate(()=>{const e=document.querySelector('#rkp');if(!e.classList.contains('on'))return [];const a=e.getBoundingClientRect(),o=[];if(a.left<0||a.right>innerWidth)o.push('screen');for(const i of ['dock','rail','sheet','legbar']){const q=document.getElementById(i).getBoundingClientRect();if(q.width&&a.left<q.right&&a.right>q.left&&a.top<q.bottom&&a.bottom>q.top)o.push(i)}return o});ok(set+' label is free',!cross.length,cross);
  await p.evaluate(()=>__mt.setMode('m'));ok(set+' not in the Map tab',!(await see()).pill)}
// how the kind of map is found
for(const [n,set,o,w] of [['older sprint set','issprom',{rep:[['ISSprOM','ISSOM']]},'Sprint'],['large forest map','isom',{scale:4000},'']]){await open('v-'+n.replace(/ /g,''),await map(set,o));const s=await p.evaluate(()=>[__mt.MD.setId,__mt.kind()]);ok(n,(s[1]==='issprom')===(w==='Sprint')&&(w||!s[1]),s)}
await p.done();ok('no errors',!p.errs.length,p.errs);process.exit(bad?1:0)})().catch(e=>{console.error(e);process.exit(1)});
