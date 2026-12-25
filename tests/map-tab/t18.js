// t18.js pc|phone [set]: a new map from nothing, for each IOF set (or one): draw, save as .omap and .ocd, open again, names, a picture by a known distance
const T=require('./t.js'),fs=require('fs');(async()=>{const phone=process.argv[2]==='phone',tag=phone?'phone':'pc';const p=await T.start({phone});let bad=0;const ok=(n,c,x)=>{if(!c)bad++;console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300))};
const N=await p.evaluate(()=>{const u=__nw.utm(55,12,32),v=__nw.utm(-33.8,151.2,56),n=__nw.north(55,12,32);return {u,v,n,at:['55.6761, 12.5683','55,6761 12,5683','55.6761N 12.5683E','-33.85, 151.2','55','abc'].map(__nw.at)}});
ok('UTM and north',Math.abs(N.u[0]-691875.6)<1&&Math.abs(N.u[1]-6098907.8)<1&&Math.abs(N.n.decl-5.057)<.02,N);
ok('coordinates as typed',N.at.slice(0,4).every(a=>a&&a.length===2)&&N.at[4]===null&&N.at[5]===null,N.at);
const start=async(set,o={})=>{await p.evaluate(()=>__nw.open());await p.waitForSelector('#nw.on');await p.click('#nw [data-k="'+set+'"]');if(o.name)await p.fill('#nw_n',o.name);if(o.at)await p.fill('#nw_a',o.at);if(o.shot)await p.screenshot({path:'shots/N_'+tag+'_window.png'});
  await p.click('#nw_ok');await p.waitForFunction(()=>!document.querySelector('#msg').classList.contains('on')&&!document.querySelector('#nw').classList.contains('on')&&__mt.MD&&__mt.MD.area,null,{timeout:20000});await p.waitForTimeout(500)};
const tap=async(x,y)=>{phone?await p.touchscreen.tap(x,y):await p.mouse.click(x,y);await p.waitForTimeout(phone?60:20)};
const names=[],P=phone?[[120,250],[230,300],[330,240],[300,420],[140,400]]:[[400,250],[560,300],[700,240],[660,480],[430,460]];
for(const set of process.argv[3]?[process.argv[3]]:['isom','issprom','ismtbom','isskiom','isinom']){
  await p.click('#home:visible #nwNew',{timeout:300}).catch(()=>{});await p.evaluate(()=>document.querySelector('#nw').classList.remove('on'));
  await start(set,{at:set==='issprom'?'':'55.0, 12.0',shot:set==='isom'});names.push(await p.evaluate(()=>__mt.name()));
  const S=await p.evaluate(()=>({spec:__mt.MD.iof.spec,n:__mt.MD.n,tab:document.querySelector('#stage').classList.contains('mm'),syms:__mt.MD.syms.length,a:__mt.MD.area}));ok(set+' opens empty in Map',S.spec===set&&S.n===0&&S.tab,S);
  await p.screenshot({path:'shots/N_'+tag+'_'+set+'_empty.png'});
  // a line, an area and a point by hand
  const K=await p.evaluate(()=>{const s=__mt.MD.syms.filter(s=>!s.hid);return [s.find(q=>q.t===2).key,s.find(q=>q.t===3&&/^(4|1203)/.test(q.key)).key,s.find(q=>q.t===1&&/^(1|2)/.test(q.key)&&!/^10[13]/.test(q.key)).key]});
  for(const [i,k] of K.entries()){await p.evaluate(k=>{__mt.choose(k)},k);if(phone&&await p.evaluate(()=>document.querySelector('#sheet').classList.contains('open')))await p.evaluate(()=>document.querySelector('#dpan').click());await p.waitForTimeout(150);
    if(i===2)await tap(...P[1]);else{for(const q of i?P:P.slice(0,3))await tap(...q);await p.keyboard.press('Enter')}await p.waitForTimeout(100)}
  const F=await p.evaluate(()=>__mt.FW.objs.map(o=>[o.s,o.t]));ok(set+' drawn',F.length===3,F);
  // then every symbol of the set, in rows
  await p.evaluate(()=>{const M=__mt.MD,A=M.area,S=M.syms.filter(s=>!s.hid&&s.t<4),c=14,r=Math.ceil(S.length/c),w=(A[2]-A[0])/c,h=(A[3]-A[1])/r,L=S.map((s,i)=>{const x=A[0]+(i%c+.5)*w,y=A[3]-(Math.floor(i/c)+.5)*h,d=w*.35,e=h*.3;return {id:i+1,s:s.key,t:s.t,...(s.t===1?{x,y}:{p:[{z:s.t===3,n:s.t===2?[{x:x-d,y:y-e},{x,y:y+e},{x:x+d,y:y-e}]:[{x:x-d,y:y-e},{x:x+d,y:y-e},{x:x+d,y:y+e},{x:x-d,y:y+e}]}]})}});__mt.setFW(__mt.FW.objs.concat(L))});
  await p.waitForTimeout(400);await p.evaluate(()=>document.querySelector('#zf').click());await p.waitForTimeout(300);await p.screenshot({path:'shots/N_'+tag+'_'+set+'_all.png'});
  const D=await p.evaluate(async()=>{const e=x=>{let s='';for(let i=0;i<x.length;i+=8192)s+=String.fromCharCode(...x.subarray(i,i+8192));return btoa(s)};const o=__mt.out(),before=document.querySelector('#mapwrap').innerHTML,q=await __nw.ocd();return {o:typeof o==='string'?btoa(unescape(encodeURIComponent(o))):e(o),d:e(q.b),no:q.no,n:q.n,m:__mt.FW.objs.length,same:before===document.querySelector('#mapwrap').innerHTML,geo:__dem&&0}});
  ok(set+' .ocd written, screen as before',D.same&&D.n+D.no===D.m&&D.no===0,{n:D.n,no:D.no});fs.writeFileSync('shots/new_'+set+'.omap',Buffer.from(D.o,'base64'));fs.writeFileSync('shots/new_'+set+'.ocd',Buffer.from(D.d,'base64'));
  await p.evaluate(()=>__mt.flush())}
ok('every name is its own',new Set(names).size===names.length,names);
// saved files open again with everything in them
for(const set of process.argv[3]?[process.argv[3]]:['isom','issprom','ismtbom','isskiom','isinom'])for(const x of ['omap','ocd']){await p.evaluate(()=>{const s=document.querySelector('#modal');s.classList.remove('on')});await p.open(__dirname+'/shots/new_'+set+'.'+x);await p.waitForTimeout(400);
  const R=await p.evaluate(()=>{__mt.setMode('m');const o=[];return {n:__mt.FW.objs.length,all:__mt.MD.n,syms:__mt.MD.syms.length,spec:__mt.MD.iof.spec,k:__mt.MD.kind,dirty:__mt.dirty()}});ok(set+' .'+x+' again',R.n===R.all&&R.n>60&&R.spec===set&&!R.dirty,R);await p.evaluate(()=>document.querySelector('#zf').click());await p.waitForTimeout(400);await p.screenshot({path:'shots/N_'+tag+'_'+set+'_'+x+'.png'})}
// an empty map kept and opened again from the list, then a picture by a known distance
await start('isom',{name:'Pictures'});const png=await p.evaluate(()=>{const c=document.createElement('canvas');c.width=1000;c.height=800;const x=c.getContext('2d');x.fillStyle='#cfe8c0';x.fillRect(0,0,1000,800);x.fillStyle='#a33';x.fillRect(100,700,500,12);x.font='60px sans-serif';x.fillText('old map',300,300);return c.toDataURL('image/png').split(',')[1]});const pic='shots/pic_'+tag+(process.argv[3]||'')+'.png';fs.writeFileSync(pic,Buffer.from(png,'base64'));
if(phone)await p.evaluate(()=>{const s=document.querySelector('#sheet');if(!s.classList.contains('open'))document.querySelector('#dpan').click()});await p.click('#tabs [data-p="p"]');const [fc]=await Promise.all([p.waitForEvent('filechooser'),p.click('text=Load a scan or photo…')]);await fc.setFiles(pic);await p.waitForSelector('#lu_c');await p.waitForTimeout(300);
ok('an empty map asks for a distance',await p.inputValue('#lu_s')==='-1');const b=await (await p.$('#lu_c')).boundingBox();for(const u of [.1,.6]){const x=b.x+b.width*u,y=b.y+b.height*.8825;phone?await p.touchscreen.tap(x,y):await p.mouse.click(x,y)}
await p.fill('#lu_d','500');await p.screenshot({path:'shots/N_'+tag+'_picture.png'});await p.click('#lu_ok');await p.waitForFunction(()=>__mt.scans.length===1);await p.waitForTimeout(400);const s=await p.evaluate(()=>__mt.scans[0].m);
ok('1000 of 1000 dots = 1000 m',Math.abs(s[2]*.1-1000)<8&&Math.abs(s[3])<.5,s);if(phone)await p.evaluate(()=>{if(document.querySelector('#sheet').classList.contains('open'))document.querySelector('#dpan').click()});await p.waitForTimeout(300);await p.screenshot({path:'shots/N_'+tag+'_picture_on_map.png'});
// a course on the new map
await p.evaluate(()=>__mt.setMode('c'));await p.waitForTimeout(300);await p.screenshot({path:'shots/N_'+tag+'_courses.png'});
ok('errors',!p.errs.length,p.errs.slice(0,4));await p.done();process.exit(bad?1:0)})()
