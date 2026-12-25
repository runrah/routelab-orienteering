// t14.js map courses.ocd pc|phone tag: a map and an OCAD course setting project of the same area, together and one after the other
const T=require('./t.js'),fs=require('fs'),path=require('path'),file=f=>({name:path.basename(f),mimeType:'application/octet-stream',buffer:fs.readFileSync(f)}); // as data: the browser may drop a path with letters such as å
(async()=>{const [,,mapF,crsF,kind,tag]=process.argv,map=file(mapF),crs=file(crsF),phone=kind==='phone';const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,300));
const doc=p=>p.evaluate(()=>{const k=Object.keys(localStorage).filter(k=>k.startsWith('wcdviewer.courses.')&&!/\|0$/.test(k));return k.length?JSON.parse(localStorage.getItem(k[0])):null}),shot=(p,n)=>p.screenshot({path:'shots/Z_'+tag+'_'+n+'.png'});
const up=p=>p.waitForFunction(()=>document.querySelector('#mapwrap svg')&&!document.querySelector('#msg').classList.contains('on')&&document.querySelector('#modal').classList.contains('on'),null,{timeout:25000});
let p=await T.start({phone});await shot(p,'home');
await p.setInputFiles('#file',[crs,map]);await up(p);await p.waitForTimeout(600);await shot(p,'both');
const d=await doc(p);ok('courses on the map',d&&d.courses.length>0&&d.courses.every(c=>c.seq.length>1),d&&d.courses.map(c=>[c.name,c.seq.length]));ok('controls',!!d,d&&Object.values(d.controls).slice(0,2));
ok('asks for routes',await p.evaluate(()=>!!document.querySelector('#of_go')),await p.evaluate(()=>document.querySelector('#mbox').textContent.slice(0,160)));await p.click('#of_x');
await p.evaluate(()=>document.querySelector('#crow [data-k="0"]').click());await p.waitForTimeout(500);await shot(p,'course');
// the same pair again: nothing twice
await p.reload();await p.setInputFiles('#file',[map,crs]);await up(p);const e=await doc(p);ok('the same pair again',e.courses.length===d.courses.length&&Object.keys(e.controls).length===Object.keys(d.controls).length,[e.courses.length,Object.keys(e.controls).length]);
ok('errors',!p.errs.length,p.errs.slice(0,3));await p.done();
// courses first, then its map; map first, then the courses
p=await T.start({phone});await p.setInputFiles('#file',crs);await p.waitForSelector('#cf_m');await shot(p,'lone');{const [h]=await Promise.all([p.waitForEvent('filechooser'),p.click('#cf_m')]);await h.setFiles(map)}await up(p);ok('courses first',(await doc(p)).courses.length===d.courses.length);ok('errors',!p.errs.length,p.errs.slice(0,3));await p.done();
p=await T.start({phone});await p.setInputFiles('#file',map);await p.waitForFunction(()=>document.querySelector('#title').textContent&&!document.querySelector('#msg').classList.contains('on'));await p.waitForTimeout(1500);const [fc]=await Promise.all([p.waitForEvent('filechooser'),p.evaluate(()=>{const b=[...document.querySelectorAll('#menub button')].find(b=>b.textContent==='File');b.click();[...document.querySelectorAll('#mdrop button')].find(b=>/Open…/.test(b.textContent)).click()})]);await fc.setFiles(crs);await p.waitForSelector('#cf_h');await shot(p,'onthis');await p.click('#cf_h');await p.waitForTimeout(1200);
const g=await doc(p);ok('map first',g.courses.length===d.courses.length);await shot(p,'added');await p.keyboard.press('Control+z');await p.waitForTimeout(300);const u=await doc(p);ok('undo',!u||!u.courses.length,u);ok('errors',!p.errs.length,p.errs.slice(0,3));await p.done()})()
