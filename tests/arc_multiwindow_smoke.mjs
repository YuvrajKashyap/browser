// SPDX-License-Identifier: GPL-3.0-only
// node tests/arc_multiwindow_smoke.mjs BROWSER_EXE EXISTING_SCRATCH_DIR
import assert from 'node:assert/strict';
import {spawn, execFile, execFileSync} from 'node:child_process';
import {promisify} from 'node:util';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , browserExe, scratch] = process.argv;
const splits = process.argv.includes('--split-pairs');
const privateSplit = process.argv.includes('--private-split');
assert.ok(!privateSplit || splits, '--private-split requires --split-pairs');
assert.ok(browserExe && scratch);
const server = createServer((req, res) => {
  res.writeHead(200, {'Content-Type': 'text/html'});
  res.end(fixturePage(req.url.slice(1)));
});
function fixturePage(name) {
  const color = name === 'left' ? '#307888' : name === 'first-fallback' ? '#b5794b' : '#eceae7';
  return '<title>' + name + '</title><style>html{background:'+color+'}</style>';
}
server.listen(0, '127.0.0.1');
await once(server, 'listening');
server.unref();
const root = await mkdtemp(path.join(path.resolve(scratch), 'browsr-windows-'));
const src = path.join(root, 'source'), profile = path.join(root, 'profile');
await mkdir(src);
const base = 'http://127.0.0.1:' + server.address().port;
const pageURL = id => base + '/' + id;
const tabs = {};
for (const id of ['favorite','pin','left','right','first-fallback','second-fallback']) {
  tabs[id] = {data: {tab: {savedURL: pageURL(id)}}};
}
const sidebar = {
  spaces: ['a', {title:'First', containerIDs: ['pinned','pins','unpinned','first']},
    'b', {title:'Second', containerIDs: ['unpinned','second']}],
  topAppsContainerIDs: [null,'favorites'],
  items: Object.entries({...tabs, pins: {childrenIds:['pin']}, favorites:{childrenIds:['favorite']},
    first:{childrenIds:['left','first-fallback']}, second:{childrenIds:['right','second-fallback']}}).flat(),
};
function window(id, space, selected) {
  return {id, focusedSpaceID:space, contents: {splitViewState:{focusedContentID:'pane',windowContentIDs:['pane']},
    windowContents:['pane',{id:'pane'}], windowContentSidebarItemMap:{keysToValues:['pane',selected]}}};
}
const left = window('one','a','left');
const right = window('two','b','right');
if (splits) {
  left.platformData={windowMetrics:{isMaximized:true,lastLogicalSize:{width:1100,height:760}}};
  // Reverse the active pair's live pane order and focus its second member.
  left.contents.splitViewState.windowContentIDs = ['other', 'pane'];
  left.contents.windowContentSidebarItemMap.keysToValues.push('other','first-fallback');
  sidebar.items[sidebar.items.indexOf('first') + 1].childrenIds = ['pair'];
  sidebar.items.push('pair', {data:{splitView:{layoutOrientation:'vertical',
    itemWidthFactors:['left',2,'first-fallback',3]}},childrenIds:['left','first-fallback']});
  sidebar.items[sidebar.items.indexOf('second') + 1].childrenIds = ['outer'];
  sidebar.items.push('outer',{data:{splitView:{}},childrenIds:['inner']},
    'inner',{data:{splitView:{}},childrenIds:['right','second-fallback']});
}
await writeFile(path.join(src,'StorableSidebar.json'), JSON.stringify({sidebar:{containers:[sidebar]}}));
await writeFile(path.join(src,'StorableWindows.json'), JSON.stringify({windows:[left,right]}));
execFileSync('python',['-m','tools.arc_transfer', src, profile]);
async function validateSession(importing) {
  const proc = spawn(path.resolve(browserExe), ['--user-data-dir=' + profile, '--remote-debugging-port=0',
    ...(privateSplit ? ['--enable-features=NetworkServiceInProcess2'] : []),
    '--no-first-run',
      '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
      '--no-default-browser-check',
    ...(importing ? ['--browsr-import-workspace','--browsr-import-launcher','about:blank'] : [])], {stdio:'ignore'});
  const closed = once(proc,'exit');
  let socket;
  async function until(test) {
    const end = Date.now() + 60000;
    let last;
    while (Date.now() < end && proc.exitCode === null) {
      try {return await test();} catch (error) {last = error;}
      await delay(200);
    }
    throw last || Error('Browser exited');
  }
  let seq = 0;
  function send(method,params = {},sessionId) {
    const id = ++seq;
    return new Promise((resolve,reject) => {
      const timer = setTimeout(() => {socket.removeEventListener('message',listener); reject(Error(method));},10000);
      function listener(evt) {
        const msg = JSON.parse(evt.data);
        if (msg.id !== id) return;
        clearTimeout(timer);
        socket.removeEventListener('message',listener);
        if (msg.error) reject(Error(msg.error.message)); else resolve(msg.result);
      }
      socket.addEventListener('message',listener);
      socket.send(JSON.stringify({id,method,params,sessionId}));
    });
  }
  try {
    const [port, endpoint] = await until(async () => (await readFile(path.join(profile,'DevToolsActivePort'),'utf8')).trim().split(/\r?\n/));
    socket = new WebSocket('ws://127.0.0.1:' + port + endpoint);
    await once(socket,'open',{signal:AbortSignal.timeout(5000)});
    if (importing) {
      const report = await until(async () => readFile(path.join(profile,'Browsr import result.txt'),'utf8'));
      assert.match(report,/selection in 2 window\(s\)/);
      if (splits) assert.match(report,/Native split pairs: 1\. Split layouts retained as tabs: 2\./);
    }
    // The native verifier compared selected tab IDs. Also inspect the live targets
    // after the deferred cross-window pin reconciler has had time to run.
    async function checkWindows() {
      const {targetInfos} = await send('Target.getTargets');
      const grouped = new Map();
      for (const target of targetInfos.filter(t => t.type === 'page')) {
        const {windowId} = await send('Browser.getWindowForTarget', {targetId:target.targetId});
        const list = grouped.get(windowId) || [];
        list.push(target.url);
        grouped.set(windowId,list);
      }
      const signature = ids => ids.map(pageURL).sort().join('|');
      const values = [...grouped.values()].map(urls => urls.sort().join('|')).sort();
      assert.deepEqual(values,[signature(['favorite','pin','left','first-fallback']),
        signature(['favorite','pin','right','second-fallback'])].sort());
    }
    await until(checkWindows);
    await delay(1200);
    await checkWindows();
    console.log('PASS two windows, selection and active Space, shared Favorites/pins, distinct Today tabs after reconciliation');
    if (splits) {
      const {targetInfos}=await send('Target.getTargets');
      const pane=targetInfos.find(t=>t.type==='page' && t.url===pageURL('left'));
      await send('Target.activateTarget',{targetId:pane.targetId});
      if (privateSplit) {
        // A pending target URL can already match before the restored document has loaded.
        const panes = [];
        for (const name of ['first-fallback', 'left']) {
          const target = targetInfos.find(t => t.type === 'page' && t.url === pageURL(name));
          const {sessionId} = await send('Target.attachToTarget', {targetId:target.targetId, flatten:true});
          panes.push({name, sessionId});
        }
        const {bounds} = await send('Browser.getWindowForTarget', {targetId:pane.targetId});
        assert.equal(bounds.windowState, 'maximized');
        await until(async () => {
          for (const {name, sessionId} of panes) {
            const {result} = await send('Runtime.evaluate', {returnByValue:true,
              expression:'[document.title, document.visibilityState, innerWidth, innerHeight, location.href, document.readyState, document.body?.innerText.slice(0,160)]'}, sessionId);
            const [title, visibility, width, height, url, ready, body] = result.value;
            assert.equal(title, name, JSON.stringify({title, name, visibility, width, height, url, ready, body}));
            assert.equal(visibility, 'visible');
            assert.ok(width > 100 && height > 100);
          }
          console.log('PASS both restored split documents loaded and became visible');
        });
      }
      // Keep serving both loopback pages while the native screenshot is taken.
      const frameDirectory = privateSplit ? path.join(root, importing ? 'import' : 'restart') : root;
      await mkdir(frameDirectory, {recursive:true});
      const {stdout} = await promisify(execFile)('python', ['-m','tests.arc_split_frame',String(proc.pid),frameDirectory]);
      process.stdout.write(stdout);
    }
  } finally {
    if (socket?.readyState === WebSocket.OPEN) await send('Browser.close').catch(() => {});
    const timeout = setTimeout(() => proc.kill(),45000);
    try {
      const [code, signal] = await closed;
      assert.equal(signal, null);
      assert.equal(code, 0, 'Browser must close cleanly before session restore');
    } finally {
      clearTimeout(timeout);
      socket?.close();
    }
  }
}

try {
  await validateSession(true);
  if (privateSplit) {
    await rm(path.join(profile, 'DevToolsActivePort'), {force:true});
    await validateSession(false);
    console.log('PASS imported split and both windows survived clean restart');
  }
} finally {
  server.close();
}
