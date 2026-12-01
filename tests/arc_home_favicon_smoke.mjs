import {connect, openHomeFixture, closeHomeFixture} from './home_fixture.mjs';
// Exercise the installed browser's two new-tab documents in an isolated profile.
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , executable, scratch] = process.argv;
assert.ok(executable && scratch);
const profile = await mkdtemp(path.join(scratch, 'browsr-home-favicon-'));
// A real, locally visited page supplies a distinctive favicon. The profile
// contains a matching normal custom shortcut and no personal browser data.
const {createServer}=await import('node:http');
const colored=execFileSync('python',['-c',"from PIL import Image; import io,sys; i=Image.new('RGB',(32,32),(252,28,170)); b=io.BytesIO(); i.save(b,format='PNG'); sys.stdout.buffer.write(b.getvalue())"]);
const server=createServer((req,res)=>{
   if(req.url==='/icon.png' || req.url==='/favicon.ico'){res.writeHead(200,{'Content-Type':'image/png'});res.end(colored);}
   else {res.writeHead(200,{'Content-Type':'text/html'});res.end('<title>Meadow icon test</title><link rel="icon" type="image/png" href="/icon.png">Test');}
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));server.unref();
const site='http://127.0.0.1:'+server.address().port+'/';
await mkdir(path.join(profile,'Default'),{recursive:true});
await writeFile(path.join(profile,'Default','Preferences'),JSON.stringify({custom_links:{initialized:true,list:[{title:'Meadow icon test',url:site,isMostVisited:false}]},ntp:{use_most_visited_tiles:false}}));
const child = spawn(executable, ['--headless', '--no-first-run',
  '--disable-background-networking', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
  '--user-data-dir='+profile, '--remote-debugging-port=0', '--window-size=1280,800',
  '--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1','about:blank'],{stdio:'ignore'});
const exit=once(child,'exit');
let browser;
try {
  const session = await openHomeFixture(profile, child);
  const base = session.base;
  browser = session.browser;


  const added=await (await fetch(base+'/json/new?'+encodeURIComponent(site),{method:'PUT'})).json();
  const first=await connect(added.webSocketDebuggerUrl);
  await delay(1800);
  for(const route of ['new-tab-page-third-party','new-tab-page']){
    const t=await(await fetch(base+'/json/new?'+encodeURIComponent('chrome://'+route+'/'),{method:'PUT'})).json();
    const tab=await connect(t.webSocketDebuggerUrl);
    const probe="(()=>{const r=document.querySelector('ntp-app')?.shadowRoot||document;const list=r.querySelector('cr-most-visited')?.shadowRoot;if(!list)return null;return [...list.querySelectorAll('.tile')].map(t=>{const i=t.querySelector('img');const b=i?.getBoundingClientRect();return {title:t.title,url:t.querySelector('a')?.href,w:i?.naturalWidth,x:b?.x,y:b?.y,iconWidth:b?.width,iconHeight:b?.height};});})()";
    let tile;let all;
    for(let i=0;i<50&&!tile;i++){await delay(150);all=(await tab.send('Runtime.evaluate',{expression:probe,returnByValue:true})).result.value;tile=all?.find(t=>t.url===site && t.w>0 && t.iconWidth>0);}
    console.log(route,'tiles',all?.map(t=>t.title));
    assert.ok(tile,'visible native loopback shortcut with loaded favicon');
    const png=await tab.send('Page.captureScreenshot',{format:'png',clip:{x:tile.x,y:tile.y,width:tile.iconWidth,height:tile.iconHeight,scale:1}});
    const output=path.join(profile,route+'-favicon.png'); await writeFile(output,Buffer.from(png.data,'base64'));
    const measure=Number(execFileSync('python',['-c',"from PIL import Image;import sys;im=Image.open(sys.argv[1]).convert('RGB'); print(sum(r>230 and g<60 and b>130 for r,g,b in (im.getpixel((x,y)) for x in range(im.width) for y in range(im.height)))/(im.width*im.height))",output],{encoding:'utf8'}));
    console.log(route,'native icon pixel coverage',measure,output);assert.ok(measure>.45);
    tab.close();
  }
  first.close();
} finally {
  await closeHomeFixture(browser, child, exit);
}
