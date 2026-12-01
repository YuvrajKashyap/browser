// SPDX-License-Identifier: GPL-3.0-only
// node tests/arc_multiwindow_smoke.mjs BROWSER_EXE EXISTING_SCRATCH_DIR
import assert from 'node:assert/strict';
import {spawn, execFileSync} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [, , browserExe, scratch] = process.argv;
const splits = process.argv.includes('--split-pairs');
assert.ok(browserExe && scratch);
const server = createServer((req, res) => {
  res.writeHead(200, {'Content-Type': 'text/html'});
  const color = req.url === '/left' ? '#307888' : req.url === '/first-fallback' ? '#b5794b' : '#eceae7';
  res.end('<title>' + req.url.slice(1) + '</title><style>html{background:'+color+'}</style>');
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
server.unref();
const base = 'http://127.0.0.1:' + server.address().port;
const root = await mkdtemp(path.join(path.resolve(scratch), 'browsr-windows-'));
const src = path.join(root, 'source'), profile = path.join(root, 'profile');
await mkdir(src);
const tabs = {};
for (const id of ['favorite','pin','left','right','first-fallback','second-fallback']) {
  tabs[id] = {data: {tab: {savedURL: base + '/' + id}}};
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
const proc = spawn(path.resolve(browserExe), ['--user-data-dir=' + profile, '--remote-debugging-port=0',
  '--no-first-run','--no-default-browser-check','--browsr-import-workspace','--browsr-import-launcher',
  'about:blank'], {stdio:'ignore'});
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
function send(method,params = {}) {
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
    socket.send(JSON.stringify({id,method,params}));
  });
}
try {
  const [port, endpoint] = await until(async () => (await readFile(path.join(profile,'DevToolsActivePort'),'utf8')).trim().split(/\r?\n/));
  socket = new WebSocket('ws://127.0.0.1:' + port + endpoint);
  await once(socket,'open',{signal:AbortSignal.timeout(5000)});
  const report = await until(async () => readFile(path.join(profile,'Browsr import result.txt'),'utf8'));
  assert.match(report,/selection in 2 window\(s\)/);
  if (splits) assert.match(report,/Native split pairs: 1\. Split layouts retained as tabs: 2\./);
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
    const signature = ids => ids.map(id => base + '/' + id).sort().join('|');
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
    const pane=targetInfos.find(t=>t.type==='page' && t.url===base+'/left');
    await send('Target.activateTarget',{targetId:pane.targetId});
    execFileSync('python', ['-m','tests.arc_split_frame',String(proc.pid),root], {stdio:'inherit'});
  }
} finally {
  if (socket?.readyState === WebSocket.OPEN) await send('Browser.close').catch(() => {});
  const timeout = setTimeout(() => proc.kill(),5000);
  try {await closed;} finally {clearTimeout(timeout);socket?.close();server.close();}
}
