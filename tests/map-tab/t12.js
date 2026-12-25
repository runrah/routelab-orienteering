// t12.js map set tag (set: isom, issprom, ismtbom or isskiom): every symbol of a set is drawn on the map, saved, opened again, and compared
const T=require('./t.js'),fs=require('fs');(async()=>{const [,,F,set,tag]=process.argv;const p=await T.start();
await p.open(F);await p.evaluate(()=>__mt.setMode('m'));await p.waitForTimeout(200);
const info=await p.evaluate(set=>{const M=__mt.MD,I=__mt.iof;const L=I.list(set);const c=I.get(set);return {spec:M.iof.spec,size:c.f,own:L.filter(s=>!s.lib).length,lib:L.filter(s=>s.lib).map(s=>s.no+' '+s.name),newc:c.cols.filter((q,i)=>!c.cs[i].own).map((q)=>q.name+' '+q.k),map:c.cs.map((q,i)=>q.own?c.cols[i].name+' -> '+M.cols.find(m=>m.c===q.o).name:0).filter(Boolean)}},set);
console.log(tag,info.spec||'?',info.size,'own',info.own,'lib',info.lib.length);if(process.env.V)console.log(info);
// put them on an empty place: all symbols of the set, also those the map has (forced)
const n=await p.evaluate(set=>{const M=__mt.MD,I=__mt.iof,O=[];let id=1;I.IOF[set].idx.forEach(([r,code,name,t],i)=>{const s=M.by[set+':'+code];s.own=null;s.name=s.name;const x=(i%14)*900,y=-Math.floor(i/14)*900+90000,k=s.key;let o={id:id++,s:k,t};
  if(t===1){o.x=x+300;o.y=y-300;o.a=.6}else if(t===2)o.p=[{z:false,n:[{x,y:y-100,o:[x+250,y+50]},{x:x+650,y:y-100,i:[x+400,y+50]},{x:x+650,y:y-550},{x:x+100,y:y-550}]}];else o.p=[{z:true,n:[{x,y},{x:x+650,y},{x:x+650,y:y-600},{x,y:y-600}]}];O.push(o)});
  __mt.setFW(O);return O.length},set);
const box={x:-200,y:(await p.evaluate(()=>__mt.flip()))-90300,w:13000};
const h=Math.ceil(n/14)*900+400;await p.setViewportSize({width:1500,height:Math.round(1500*h/13000)+0});
const shot=async(f)=>{box.y=(await p.evaluate(()=>__mt.flip()))-90300;const s=await p.evaluate(([b,h])=>{const s=document.querySelector('#mapwrap svg').cloneNode(true);s.setAttribute('viewBox',[b.x,b.y,b.w,h].join(' '));s.setAttribute('width',2600);s.setAttribute('height',Math.round(2600*h/b.w));for(const e of s.querySelectorAll('image'))e.remove();for(const g of s.querySelectorAll('[transform^="rotate("]'))if(g.id==='rotg')g.removeAttribute('transform');return new XMLSerializer().serializeToString(s)},[box,h]);fs.writeFileSync('/tmp/'+f+'.html','<body style="margin:0;background:#fff">'+s);const q=await p.context().newPage();await q.setViewportSize({width:2600,height:Math.round(2600*h/13000)});await q.goto('file:///tmp/'+f+'.html');await q.screenshot({path:'shots/'+f+'.png'});await q.close()};
await shot(tag+'_a');
const ext=F.match(/\.\w+$/)[0];const out=await p.evaluate(()=>{let b=__mt.out();if(typeof b==='string')b=new TextEncoder().encode(b);let s='';for(let i=0;i<b.length;i+=30000)s+=String.fromCharCode.apply(null,b.subarray(i,i+30000));return btoa(s)}).catch(e=>{console.log('SAVE FAIL',e.message);return ''});if(!out)process.exit(1);
const o='shots/'+tag+ext;fs.writeFileSync(o,Buffer.from(out,'base64'));
if(ext==='.wcd'){const w=await p.evaluate(()=>{const b=__mt.bytes();let s='';for(let i=0;i<b.length;i+=30000)s+=String.fromCharCode.apply(null,b.subarray(i,i+30000));return btoa(s)});const B=Buffer.from(w,'base64');for(let i=0;i<4000;i++)if(B[i]===0xAD&&B[i+1]===0x0C){fs.writeFileSync('shots/'+tag+'.ocd',B.subarray(i,i+B.readUInt32LE(i-8)));break}}
await p.open(o);await p.evaluate(()=>__mt.setMode('m'));await p.waitForTimeout(300);await p.evaluate(()=>{__mt.sel=[]});
const m=await p.evaluate(n=>{const M=__mt.MD,F=__mt.FW.objs;return {objs:F.length,left:F.filter(o=>/^is/.test(o.s)).length,syms:M.syms.length,cols:M.cols.length,spec:M.iof.spec}},n);console.log('after reopening',m,n);
await shot(tag+'_b');console.log(p.errs.slice(0,5));await p.done()})();
