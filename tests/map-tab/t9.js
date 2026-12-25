// print layouts: assigning, dragging, undo, saving, and the PDF. Needs a map with at least three courses
const T=require('./t.js'),fs=require('fs'),{execFileSync}=require('child_process');(async()=>{const f=process.argv[2];const ok=(n,c,x)=>console.log(c?'ok  ':'FAIL',n,x===undefined?'':JSON.stringify(x).slice(0,400));
await Promise.all([0,1].map(async phone=>{const p=await T.start({phone});p.on('framenavigated',f=>console.log('   nav',f.url()));p.on('crash',()=>console.log('   crash'));await p.open(f);await p.evaluate(()=>__mt.setMode('c'));await p.waitForTimeout(400);const lay=()=>p.evaluate(()=>__wcdTest.lay()),t0=Date.now();
  await p.evaluate(()=>document.querySelector('#eLy').click());await p.waitForFunction(()=>/^Drag the map|cover|outside|could not/.test(document.querySelector('#ly_n').textContent),null,{timeout:60000});await p.waitForTimeout(300);
  console.log('   preview after',Date.now()-t0,'ms');const tag=phone?'phone':'wide';await p.screenshot({path:'shots/l1_'+tag+'.png'});ok('nothing stored by looking',(await lay()).L.list.length===0);
  const n=await p.evaluate(()=>document.querySelectorAll('[data-u]').length);
  await p.selectOption('[data-u="1"]','new');let L=await lay();ok('new layout for row 2',L.L.list.length===2,L.L.use);
  await p.selectOption('select[data-k=scale]','10000');await p.selectOption('select[data-k=paper]','A3');
  await p.selectOption('[data-u="2"]','new');await p.selectOption('select[data-k=scale]','7500');L=await lay();ok('three layouts',new Set(L.jobs.map(j=>j.lay)).size===3,L.jobs.map(j=>[j.co,j.cls,j.lay,j.pw,j.ph,+j.out.toFixed(1)]));
  await p.waitForTimeout(300);await p.screenshot({path:'shots/l2_'+tag+'.png'});
  await p.evaluate(()=>document.querySelector('[data-r="1"]').click());await p.waitForTimeout(200);
  const b=await p.locator('#ly_c').boundingBox(),cx=b.x+b.width/2,cy=b.y+b.height/2;await p.mouse.move(cx,cy);await p.mouse.down();await p.mouse.move(cx+30,cy+20,{steps:5});await p.mouse.up();await p.waitForTimeout(200);
  L=await lay();ok('print area moved for one course',L.L.list.filter(l=>Object.values(l.own).some(o=>o.a)).length===1&&Object.keys(L.L.list[1].own).length===1,L.L.list[1].own);
  await p.waitForTimeout(200);await p.screenshot({path:'shots/l3_'+tag+'.png'});
  const L1=async()=>(await lay()).L.list[1],it=async k=>(await L1()).items.find(q=>q.k===k),place=()=>p.evaluate(()=>{const c=document.querySelector('#ly_c').getBoundingClientRect(),j=__wcdTest.lay().jobs[1],s=Math.min((c.width-16)/j.pw,(c.height-16)/j.ph);return {s,x:c.x+(c.width-j.pw*s)/2,y:c.y+(c.height-j.ph*s)/2,...j}}),
    drag=async(x,y,X,Y)=>{const g=await place(),q=(a,b)=>[g.x+a*g.s,g.y+b*g.s];await p.mouse.move(...q(x,y));await p.mouse.down();await p.mouse.move(...q((x+X)/2,(y+Y)/2),{steps:3});await p.mouse.move(...q(X,Y),{steps:3});await p.mouse.up();await p.waitForTimeout(150)};
  // texts: words, fields, typeface, size, colour
  await p.click('[data-i="1"]');await p.fill('[data-e=text]','Test (ÆØÅ) – long');await p.press('[data-e=text]','Tab');await p.selectOption('[data-e=font]','t');await p.fill('[data-e=pt]','30');await p.press('[data-e=pt]','Tab');await p.fill('input[data-e=col]','#c00000');await p.waitForTimeout(150);
  let q=await it('title');ok('title: text, typeface, size, colour',q.text==='Test (ÆØÅ) – long'&&q.font==='t'&&q.pt===30&&q.col==='#c00000',q);
  await p.click('[data-add=text]');await p.fill('[data-e=text]','{class} {controls} controls\n{nothing} ');await p.press('[data-e=text]','Tab');await p.selectOption('select[data-k=font]','c');q=await it('text');ok('own text with fields',/controls/.test(q.text)&&(await L1()).font==='c',q);
  // a logo from a file, .png and .svg
  const png=await p.evaluate(()=>{const c=document.createElement('canvas');c.width=300;c.height=150;const x=c.getContext('2d');x.fillStyle='#06c';x.arc(75,75,70,0,7);x.fill();x.fillStyle='#fc0';x.fillRect(160,20,120,110);return c.toDataURL().split(',')[1]});
  const pic=async f=>{const w=p.waitForEvent('filechooser');await p.click('[data-add=img]');await p.waitForTimeout(200);const b=await p.$('#ly_l button:last-child');if(b)await b.click();await (await w).setFiles(f);await p.waitForTimeout(500)};
  await pic({name:'club.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});await pic({name:'sign.svg',mimeType:'image/svg+xml',buffer:Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><path d="M2 18L20 2L38 18Z" fill="#0a0"/><circle cx="20" cy="13" r="3" fill="#fff"/></svg>')});
  const im=(await L1()).items.filter(q=>q.k==='img');ok('two logos',im.length===2&&im[0].pic!==im[1].pic,im);
  // the frame: its right edge, then the map lies still; numbers
  let g=await place();const a0=(await L1()).own['Course 1']||Object.values((await L1()).own)[0];await drag(g.l+g.mw,g.t+g.mh/2,g.l+g.mw-40,g.t+g.mh/2);let g2=await place();ok('frame smaller from the right',Math.abs(g2.mw-g.mw+40)<1.5&&g2.l===g.l,[g.mw,g2.mw,(await L1()).fr]);
  const map0=[g.x0,g.y0],map1=[g2.x0,g2.y0];ok('the map lies still',Math.hypot(map0[0]-map1[0],map0[1]-map1[1])*g.k<.3,[map0,map1]);
  await p.fill('[data-m=b]','60');await p.press('[data-m=b]','Tab');g2=await place();ok('room below in mm',Math.abs(g2.ph-g2.t-g2.mh-60)<.01);
  // drag the logo into the free room, and make it larger by its corner
  const bx=async id=>p.evaluate(id=>__wcdTest.lyBox().find(b=>b[0]===id),'i'+id);let b1=await bx(im[1].id);await drag(b1[1]+b1[3]/2,b1[2]+b1[4]/2,g2.l+30,g2.ph-30);const b2=await bx(im[1].id);ok('logo moved',b2[2]>g2.ph-60,[b1,b2]);
  await drag(b2[1]+b2[3],b2[2]+b2[4],b2[1]+b2[3]+20,b2[2]+b2[4]+5);const b3=await bx(im[1].id);ok('logo larger',Math.abs(b3[3]-b2[3]-20)<1.5&&Math.abs(b3[1]-b2[1])<.3&&Math.abs(b3[2]-b2[2])<.6,b3);await p.screenshot({path:'shots/l5_'+tag+'.png'});
  const J=(await lay()).jobs.length,out=await p.evaluate(async()=>{const r=await __wcdTest.pdf({});return {note:r.note,d:await new Promise(k=>{const f=new FileReader();f.onload=()=>k(f.result.split(',')[1]);f.readAsDataURL(new Blob([r.d]))})}});fs.writeFileSync('shots/l_'+tag+'.pdf',Buffer.from(out.d,'base64'));
  const sz=execFileSync('pdfinfo',['-f','1','-l','99','shots/l_'+tag+'.pdf']).toString().match(/size:.*/g);fs.writeFileSync('shots/l_'+tag+'.txt',execFileSync('pdffonts',['shots/l_'+tag+'.pdf']));ok('one page for each course and layout',sz.length-0>=J,[J,sz,out.note]);
  await p.evaluate(()=>document.querySelector('[data-p=print]').click());await p.waitForTimeout(300);await p.screenshot({path:'shots/l4_'+tag+'.png'});ok('print window',await p.evaluate(()=>document.querySelector('#p_b').value==='own'),await p.evaluate(()=>document.querySelector('#p_o').innerText));
  await p.keyboard.press('Escape');const nrm=o=>o&&typeof o==='object'?Array.isArray(o)?o.map(nrm):Object.fromEntries(Object.keys(o).sort().map(k=>[k,nrm(o[k])])):o,s0=JSON.stringify(nrm((await lay()).L));if(!phone){await p.keyboard.press('Control+z');ok('one undo takes all of it back',(await lay()).L.list.length===0);await p.keyboard.press('Control+y');ok('redo',JSON.stringify(nrm((await lay()).L))===s0)}
  await p.reload();await p.open(f);ok('kept after opening again',JSON.stringify(nrm((await lay()).L))===s0);const o2=await p.evaluate(async()=>(await __wcdTest.pdf({})).note);ok('logos found again',!o2.some(t=>/missing/.test(t)),o2);
  console.log(p.errs);await p.done()}))
})().catch(e=>{console.log(e);process.exit(1)})
