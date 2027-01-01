// Node + playwright-core: CHROME_PATH=/path/to/chrome node tools/check-jumps.cjs
const {chromium}=require('playwright-core');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const assert=require('node:assert/strict');
const url=pathToFileURL(path.resolve(process.argv[2]||path.join(__dirname,'../index.html'))).href;

async function run(browser,touch){
  const page=await browser.newPage({hasTouch:touch,isMobile:touch,viewport:touch?{width:390,height:844}:{width:1280,height:760}});
  const cdp=await page.context().newCDPSession(page);
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  // Position each fixture, then drive the real input handlers and simulation.
  await page.addInitScript(()=>{
    const raf=requestAnimationFrame.bind(window);
    window.requestAnimationFrame=fn=>fn.name==='frame'?0:raf(fn);
  });
  await page.goto(url);
  await page.click('#sound');
  const points=await page.evaluate(()=>Object.fromEntries(['left','right','jump'].map((key,id)=>{
    const r=document.querySelector(`[data-key="${key}"]`).getBoundingClientRect();
    return [key,{id:id+1,x:r.x+r.width/2,y:r.y+r.height/2}];
  })));
  const input=async (dir,jump,down)=>{
    if(touch){
      const fingers=[points[dir]];
      if(jump)fingers.push(points.jump);
      await cdp.send('Input.dispatchTouchEvent',{type:down?'touchStart':'touchEnd',touchPoints:down?fingers:[]});
    }else{
      const key=dir==='right'?'ArrowRight':'ArrowLeft';
      if(down){await page.keyboard.down(key);if(jump)await page.keyboard.down('Space')}
      else{await page.keyboard.up(key);if(jump)await page.keyboard.up('Space')}
    }
  };
  const stats={};
  async function trial(floor,target,lead,phase,type,jump=true){
    const dir=floor%2?'right':'left';
    await page.evaluate(({floor,x,phase})=>{
      restart();
      p.n=floor-1;p.x=x;p.face=dir(p.n);clock=phase;
      refresh();
    },{floor,x:target-lead,phase});
    await input(dir,jump,true);
    const out=await page.evaluate(({target,floor,lead})=>{
      if(!input.size||Object.keys(state.items).length)throw Error('Missing input or unexpected equipment');
      const end=floor===9&&lead>=12?1080:target+40;
      for(let i=0;i<1000&&mode==='run'&&p.n===floor-1&&p.x<end;i++)tick(1/120);
      return {floor:p.n+1,hp:p.hp,mode,x:p.x,message:document.querySelector('#toast').textContent};
    },{floor,target,lead});
    await input(dir,jump,false);
    const ok=jump?(floor===9?out.mode==='win':out.floor===floor&&(floor!==4||out.hp===5)):
      (floor===4?out.hp===4:out.floor===1);
    const result=stats[type]??={pass:0,total:0};
    result.total++;
    if(ok)result.pass++;else if(!result.firstFailure)result.firstFailure={target,lead,phase,out};
  }
  for(const target of [297,708,982]){
    // Beyond 100 px the starting position may already overlap the previous snake.
    for(const lead of [25,35,50,65,80,95,100])await trial(4,target,lead,.07,'flower');
    await trial(4,target,30,.07,'walkFlower',false);
  }
  for(const lead of [58,65,72])for(const phase of [0,.7,1.4,2.1]){
    await trial(4,160,lead,phase,'snake');
  }
  await trial(4,160,48,0,'walkSnake',false);
  for(const start of [0,20,50,85,100]){
    for(const phase of [0,.7,1.4,2.1])await trial(4,297,297-start,phase,'snakeThenFlower');
  }
  for(const [floor,target] of [[5,262],[7,323],[7,743],[8,594]]){
    for(const lead of [20,35,50,65,80,95,105])await trial(floor,target,lead,.12,'portal');
    await trial(floor,target,22,.12,'walkPortal',false);
  }
  for(const start of [0,12,28,43,55,62]){
    for(const phase of [0,.17,.49,.88])await trial(9,78,78-start,phase,'array');
  }
  await trial(9,78,11,0,'walkActiveArray',false);
  // A vertical jump is not immunity: landing on a lit gate must still reset.
  const penalties=await page.evaluate(()=>{
    restart();p.n=4;p.x=262;p.y=16;
    begin();checkContacts();
    const airborne=p.n;
    for(let i=0;i<50;i++)tick(1/120);
    const landed=p.n;
    restart();p.n=8;p.x=78;clock=.5;
    begin();checkContacts();
    const dim=p.n;
    for(let i=0;i<64;i++)tick(1/120);
    return [airborne,landed,dim,p.n];
  });
  console.log(touch?'Touch':'Keyboard',JSON.stringify(stats));
  await page.close();
  assert.deepEqual(errors,[]);
  assert.deepEqual(penalties,[4,0,8,0]);
  return Object.values(stats).every(s=>s.pass===s.total);
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH});
  try{
    const keyboard=await run(browser,false);
    const touch=await run(browser,true);
    assert.ok(keyboard&&touch);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
