// The start screen on short screens: everything can be reached by dragging with a finger. Usage: node t28.js [page]
const {chromium}=require('playwright-core');
const page=process.argv[2]||'file://'+require('path').resolve(__dirname,'../../dist/index.html');
(async()=>{
  const b=await chromium.launch({executablePath:process.env.CHROME||'/opt/pw-browsers/chromium'});let bad=0;
  for(const [w,h] of [[390,844],[390,664],[360,560],[320,480],[740,340]]){
    const c=await b.newContext({viewport:{width:w,height:h},hasTouch:true,isMobile:true}),p=await c.newPage(),s=await c.newCDPSession(p);
    await p.goto(page);await p.waitForSelector('#pick');
    const top=await p.evaluate(()=>document.querySelector('#home h1').getBoundingClientRect().top);
    const touch=(type,y)=>s.send('Input.dispatchTouchEvent',{type,touchPoints:y==null?[]:[{x:w/2|0,y:y|0}]});
    for(let i=0;i<6;i++){await touch('touchStart',h*.85);for(let k=1;k<=12;k++){await touch('touchMove',h*(.85-.06*k));await p.waitForTimeout(16)}await touch('touchEnd');await p.waitForTimeout(150)}
    const end=await p.evaluate(()=>[...document.getElementById('home').children].filter(e=>e.offsetHeight).pop().getBoundingClientRect().bottom);
    const ok=top>=0&&end<=h;if(!ok)bad++;
    console.log(ok?'ok  ':'FAIL',w+'x'+h,'top',Math.round(top),'end after dragging',Math.round(end));await c.close();
  }
  await b.close();process.exit(bad?1:0);
})();
