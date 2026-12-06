// SPDX-License-Identifier: GPL-3.0-only
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {closeHomeFixture, connect, openHomeFixture} from './home_fixture.mjs';

const [, , executable, scratch] = process.argv;
const root = await mkdtemp(path.join(scratch, 'browsr-cookie-'));
const source = path.join(root, 'Arc');
const destination = path.join(root, 'Staged');
await mkdir(source);
const server = createServer((req, res) => {
  const responseHeaders = {'Content-Type': req.url === '/observe' ? 'text/plain' : 'text/html', 'Cache-Control': 'no-store'};
  const set = /^\/set\/(shared|isolated)$/.exec(req.url);
  if (set) responseHeaders['Set-Cookie'] = 'browsr_secret=' + set[1] + '; HttpOnly; Path=/; SameSite=Strict; Max-Age=600';
  res.writeHead(200, responseHeaders);
  res.end(req.url === '/observe' ? req.headers.cookie || '' : '<title>Cookie fixture</title>');
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
const origin = 'http://127.0.0.1:' + server.address().port;
const profile = {default: {}};
const separate = {custom: {_0: {directoryBasename: 'Profile 2'}}};
const spaces = [], items = [];
for (const [name, owner, route] of [['One', profile, '/site'], ['Two', profile, '/second'], ['Three', separate, '/site']]) {
  spaces.push(name, {title: name, profile: owner, containerIDs: ['unpinned', name + '-tabs']});
  items.push(name + '-tabs', {childrenIds: [name + '-page']},
             name + '-page', {data: {tab: {savedURL: origin + route}}});
}
await writeFile(path.join(source, 'StorableSidebar.json'), JSON.stringify({sidebar: {containers: [{spaces, items}]}}));
const cookieName = 'browsr_fixture=';

async function check(userData, firstRun, shared) {
  const child = spawn(executable, ['--headless', '--user-data-dir=' + userData, '--remote-debugging-port=0',
    '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--disable-background-mode',
    '--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1',
    ...(firstRun ? ['--browsr-import-workspace', '--browsr-import-launcher', 'about:blank'] : ['--restore-last-session'])],
    {stdio: 'ignore'});
  const exit = once(child, 'exit'), sockets = [];
  let browser;
  try {
    const session = await openHomeFixture(userData, child);
    browser = session.browser;
    async function page(route) {
      let activated = false;
      for (let i = 0; i < 150; i++) {
        const targets = await (await fetch(session.base + '/json/list')).json();
        const target = targets.find(t => t.type === 'page' && t.url === origin + route && t.title === 'Cookie fixture');
        if (target) {
          const tab = await connect(target.webSocketDebuggerUrl);
          sockets.push(tab);
          return tab;
        }
        if (!activated) {
          const pending = targets.find(t => t.type === 'page' && t.url === origin + route);
          if (pending) {
            await browser.send('Target.activateTarget', {targetId: pending.id});
            activated = true;
          }
        }
        await delay(100);
      }
      console.error('Synthetic fixture targets:', JSON.stringify((await (await fetch(session.base + '/json/list')).json())
          .filter(t => t.type === 'page').map(t => ({url:t.url,title:t.title}))));
      throw Error('Missing synthetic tab for ' + route);
    }
    async function evaluate(tab, expression) {
      const result = await tab.send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
      assert.ok(!result.exceptionDetails);
      return result.result.value;
    }
    const observe = async tab => (await evaluate(tab, "fetch('/observe').then(r=>r.text())")).split('; ').filter(Boolean).sort();
    const storage = tab => evaluate(tab, `(async () => {
      const hit = await caches.match('/cached-identity');
      return [localStorage.getItem('browsr-identity'), hit ? await hit.text() : null];
    })()`);
    async function set(tab, value) {
      await evaluate(tab, `(async () => {
        document.cookie = ${JSON.stringify(cookieName + value + '; Path=/; Max-Age=600; SameSite=Strict')};
        await fetch(${JSON.stringify('/set/' + value)});
        localStorage.setItem('browsr-identity', ${JSON.stringify(value)});
        const cache = await caches.open('browsr-test');
        await cache.put('/cached-identity', new Response(${JSON.stringify(value)}));
      })()`);
    }
    const one = await page('/site');
    const value = shared ? 'shared' : 'isolated';
    const cookies = [cookieName + value, 'browsr_secret=' + value].sort();
    assert.deepEqual(await observe(one), firstRun ? [] : cookies);
    assert.deepEqual(await storage(one), firstRun ? [null, null] : [value, value]);
    if (firstRun) await set(one, value);
    assert.deepEqual(await observe(one), cookies);
    assert.deepEqual(await storage(one), [value, value]);
    assert.equal(await evaluate(one, 'document.cookie'), cookieName + value);
    if (shared) {
      const two = await page('/second');
      assert.deepEqual(await observe(two), cookies);
      assert.deepEqual(await storage(two), [value, value]);
    }
    await delay(500);
  } finally {
    for (const socket of sockets) socket.close();
    await closeHomeFixture(browser, child, exit);
  }
}

try {
  execFileSync('python', ['-m', 'tools.arc_migrate', 'stage', '--source', source, '--all', '--destination', destination]);
  const {profiles} = JSON.parse(await readFile(path.join(destination, 'Import summary.json')));
  assert.deepEqual(profiles.map(p => p.spaces), [['One', 'Two'], ['Three']]);
  for (const firstRun of [true, false]) {
    await check(path.join(destination, 'Profile 1'), firstRun, true);
    await check(path.join(destination, 'Profile 2'), firstRun, false);
  }
  console.log('PASS same-profile Spaces share HTTP-only and ordinary cookies, local storage and Cache Storage; both imported profiles stay isolated after restart.');
} finally {
  server.close();
}
