// Compare the actual WebGL texture uploads of the installed NTP and Ardia's
// offline Meadow bundle. All wrapped GL calls run unchanged.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
import {closeHomeFixture, connect, openHomeFixture} from './home_fixture.mjs';

const [, , executable, scratch, original] = process.argv;
assert.ok(executable && scratch && original);
const profile = await mkdtemp(path.join(scratch,'browsr-meadow-brush-'));
await mkdir(path.join(profile,'Default'));
await writeFile(path.join(profile,'Default','Preferences'),JSON.stringify({
  browsr:{home:{artwork_palette:10}},
}));
const child = spawn(executable, ['--headless','--no-first-run','--disable-background-networking',
  '--use-angle=swiftshader','--enable-unsafe-swiftshader','--remote-debugging-port=0',
  '--user-data-dir='+profile,'--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1','about:blank'],
  {stdio:'ignore'});
const exit=once(child,'exit');
let browser;

// The original 84x30 texture stores the x/y grass bend in RG. The 64x40 RG
// wet-paint texture stores screen-space displacement in normalized units.
function observe() {
  const api=WebGL2RenderingContext.prototype;
  const stats={bend:0,bendPeak:0,smear:0,smearPeak:0,firstTime:null,time:null,grassDraws:0};
  const upload=api.texSubImage2D;
  api.texSubImage2D=function(...args){
    const [, , , ,width,height, , ,pixels]=args;
    if(pixels instanceof Float32Array &&
        ((width===84&&height===30)||(width===64&&height===40))){
      const grass=width===84, stride=grass?4:2;
      let peak=0;
      for(let i=0;i<pixels.length;i+=stride){
        peak=Math.max(peak,Math.abs(pixels[i]),Math.abs(pixels[i+1]));
      }
      const field=grass?'bend':'smear';
      stats[field]=peak;
      stats[field+'Peak']=Math.max(stats[field+'Peak'],peak);
    }
    return upload.apply(this,args);
  };
  const uniforms=new WeakMap();
  for(const method of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced']){
    const draw=api[method];
    api[method]=function(...args){
      const program=this.getParameter(this.CURRENT_PROGRAM);
      if(program && !uniforms.has(program)){
        const wind=this.getUniformLocation(program,'uWind');
        uniforms.set(program,wind?{wind,time:this.getUniformLocation(program,'uTime')}:null);
      }
      const grass=program&&uniforms.get(program);
      if(grass && this.getUniform(program,grass.wind)===1){
        stats.time=this.getUniform(program,grass.time);
        stats.firstTime??=stats.time;
        stats.grassDraws++;
      }
      return draw.apply(this,args);
    };
  }
  window.__brushQA=stats;
}
const results={};
try {
  const fixture=await openHomeFixture(profile,child);browser=fixture.browser;
  for(const [name,url] of [['Browsr','chrome://new-tab-page/'],['Ardia',pathToFileURL(original).href+'#day']]){
    const t=await(await fetch(fixture.base+'/json/new?'+encodeURIComponent(url),{method:'PUT'})).json();
    const page=await connect(t.webSocketDebuggerUrl);
    await page.send('Emulation.setDeviceMetricsOverride',{width:640,height:480,deviceScaleFactor:1,mobile:false});
    let scene=page;
    if(name==='Browsr'){
      let frame;
      for(let i=0;i<100&&!frame;i++){
        const {targetInfos}=await browser.send('Target.getTargets',{filter:[{type:'iframe'}]});
        frame=targetInfos.find(f=>f.url.endsWith('browsr-meadow/meadow.html#day'));
        if(!frame)await delay(100);
      }
      assert.ok(frame);
      scene=await connect('ws://'+new URL(t.webSocketDebuggerUrl).host+'/devtools/page/'+frame.targetId);
    }
    const evaluate=async expr=>(await scene.send('Runtime.evaluate',{expression:expr,returnByValue:true})).result.value;
    const stats=()=>evaluate('window.__brushQA');
    const capture=async phase=>{
      const {data}=await page.send('Page.captureScreenshot',{format:'png'});
      await writeFile(path.join(profile,name+'-'+phase+'.png'),Buffer.from(data,'base64'));
    };
    const mouse=(x,y)=>page.send('Input.dispatchMouseEvent',{type:'mouseMoved',x,y,buttons:0});
    try {
      let ready=false;
      for(let i=0;i<150&&!ready;i++){
        ready=await evaluate("document.querySelector('.hero')?.dataset.meadow==='ready'");
        if(!ready)await delay(130);
      }
      assert.ok(ready);
      assert.deepEqual(await evaluate('[innerWidth,innerHeight]'),[640,480]);
      await evaluate('('+observe.toString()+')()');
      // Let the original sunrise reveal settle before measuring natural motion.
      for(let i=0;i<140 && !(await stats()).time;i++)await delay(100);
      for(let i=0;i<150 && (await stats()).time<4;i++)await delay(130);
      const before=await stats();
      await capture('idle-before');
      let idle;
      for(let i=0;i<50;i++){
        await delay(180);idle=await stats();
        if(idle.grassDraws>=before.grassDraws+4 && idle.time-before.time>.25)break;
      }
      assert.ok(idle.grassDraws>=2 && idle.time>idle.firstTime,JSON.stringify(idle));
      assert.equal(idle.bendPeak,0);assert.equal(idle.smearPeak,0);
      await capture('idle-after');
      // Same twelve foreground points in each renderer. Holding for a drawn
      // frame at each point makes the input independent of host frame rate.
      for(let i=0;i<=12;i++){
        const prior=(await stats()).grassDraws;
        await mouse(165+i*22,370+Math.round(9*Math.sin(i/3)));
        for(let j=0;j<50 && (await stats()).grassDraws===prior;j++)await delay(45);
      }
      const stroke=await stats();
      assert.ok(stroke.bendPeak>.05 && stroke.smearPeak>.005,JSON.stringify(stroke));
      await capture('stroke');
      // Move into clear sky and keep still: this releases the blades without
      // depending on the headless host to synthesize a desktop pointer exit.
      await mouse(40,35);
      let settled=await stats();
      for(let i=0;i<160;i++){
        await delay(180);settled=await stats();
        if(settled.bend<stroke.bendPeak*.2 && settled.smear<stroke.smearPeak*.2)break;
      }
      assert.ok(settled.bend<stroke.bendPeak*.2 && settled.smear<stroke.smearPeak*.2,JSON.stringify(settled));
      await capture('settled');
      results[name]={before,idle,stroke,settled};
      console.log(name,JSON.stringify(results[name]));
    } finally {
      if(scene!==page)scene.close();
      page.close();await browser.send('Target.closeTarget',{targetId:t.id});
    }
  }
  await writeFile(path.join(profile,'response.json'),JSON.stringify(results,null,2));
  console.log('Brush comparison evidence:',profile);
} finally {
  await closeHomeFixture(browser,child,exit);
}
