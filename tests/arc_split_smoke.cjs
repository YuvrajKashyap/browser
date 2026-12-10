// Exercise the native split menu and live pane behavior with disposable pages.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const { spawn, execFileSync } = require('node:child_process');

const [executable, evidence] = process.argv.slice(2);
const firstPane = process.argv.includes('--first-pane');
const pairClose = process.argv.includes('--pair-close');
const mixed = process.argv.includes('--mixed-drop');
const membership = mixed ? 'grouped' : process.argv.includes('--space-drop') ? 'space' :
  process.argv.includes('--pinned-drop') ? 'pinned' :
  process.argv.includes('--grouped-drop') ? 'grouped' : null;
const drop = membership || process.argv.includes('--drop');
const vacancy = drop || pairClose || firstPane || process.argv.includes('--vacancy');
const grid = vacancy || process.argv.includes('--grid');
const restart = process.argv.includes('--restart');
const windowed = grid || restart || process.argv.includes('--windowed');
const viaPalette = process.argv.includes('--palette');
const profileMove = process.argv.includes('--profile-move');
const rowMenu = process.argv.includes('--row-menu');
const privateMenu = process.argv.includes('--private-menu');
if (!executable || !evidence) throw Error('Usage: node tests/arc_split_smoke.cjs BROWSER EVIDENCE_DIR');
fs.mkdirSync(evidence, { recursive: true });
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function connect(url) {
  const ws = new WebSocket(url);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let sequence = 0;
  return {
    ws,
    send(method, params = {}) {
      return new Promise((resolve, reject) => {
        const id = ++sequence;
        const timer = setTimeout(() => { ws.removeEventListener('message', listener); reject(Error(method + ' timed out')); }, 10000);
        function listener(event) {
          const message = JSON.parse(event.data);
          if (message.id !== id) return;
          clearTimeout(timer);
          ws.removeEventListener('message', listener);
          if (message.error) reject(Error(message.error.message)); else resolve(message.result);
        }
        ws.addEventListener('message', listener);
        ws.send(JSON.stringify({ id, method, params }));
      });
    },
  };
}

function input(pid, action) {
  execFileSync('powershell.exe', ['-NoProfile', '-File', 'tests/arc_split_drag_input.ps1',
    '-BrowserProcessId', String(pid), '-Action', action, ...(privateMenu ? ['-PrivateMenu'] : [])], { stdio: 'inherit', timeout: 30000 });
}
function capture(pid, direction, filename) {
  return execFileSync('python', ['-m', 'tests.arc_split_direction_frame', String(pid), direction,
    path.join(evidence, filename)], { encoding: 'utf8', timeout: 60000 }).trim();
}
function archivedItems(value, url) {
  if (!value || typeof value !== 'object') return [];
  const here = value.url === url && value.meta_info?.['browsr.arc.archive'] ? [value] : [];
  return here.concat(...Object.values(value).map(child => archivedItems(child, url)));
}

async function seedDestination(profile, base) {
  const child = spawn(executable, ['--user-data-dir=' + profile, '--profile-directory=Profile 1',
    '--disable-background-timer-throttling','--no-first-run',
      '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
      '--no-default-browser-check','--disable-background-mode','--disable-background-networking',
    '--disable-component-update','--remote-debugging-port=0','--headless',base + '/seed'],
    {stdio:'ignore'});
  let browser, page;
  try {
    const portFile = path.join(profile, 'DevToolsActivePort');
    let port;
    for (let i=0; i<100 && !port; i++) {
      try { port = fs.readFileSync(portFile,'utf8').split('\n')[0]; } catch { await delay(100); }
    }
    if (!port) throw Error('Destination profile did not launch');
    const endpoint='http://127.0.0.1:' + port;
    browser=await connect((await (await fetch(endpoint+'/json/version')).json()).webSocketDebuggerUrl);
    let target;
    for (let i=0; i<60 && !target; i++) {
      target=(await (await fetch(endpoint+'/json/list')).json()).find(t=>t.url===base+'/seed');
      if (!target) await delay(150);
    }
    if (!target) throw Error('Missing destination seed page');
    page=await connect(target.webSocketDebuggerUrl);
    const state=await page.send('Network.setCookie',{name:'browsr_fixture',value:'destination',url:base,
      expires:Math.floor(Date.now()/1000)+3600});
    if (!state.success) throw Error('Could not seed the destination cookie');
    page.ws.close();page=null;
    await browser.send('Browser.close');
    for (let i=0; i<650 && child.exitCode===null; i++) await delay(100);
    if (child.exitCode!==0) throw Error('Destination seed exit code: ' + child.exitCode);
    fs.rmSync(portFile,{force:true});
    const statePath = path.join(profile, 'Local State');
    const saved = JSON.parse(fs.readFileSync(statePath, 'utf8'));
    const destination = saved.profile.info_cache['Profile 1'];
    destination.name = 'Split destination fixture';
    destination.is_using_default_name = false;
    fs.writeFileSync(statePath, JSON.stringify(saved));
    return destination.name;
  } finally {
    page?.ws.close();browser?.ws.close();if (child.exitCode===null) child.kill();
  }
}

async function checkDirection(base, direction, paneCount) {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'browsr-direction-'));
  const destination = profileMove ? await seedDestination(profile,base) : null;
  const probe = path.join(profile, 'probe');
  const useProbe = membership && membership !== 'space';
  if (useProbe) {
    fs.mkdirSync(probe);
    fs.writeFileSync(path.join(probe, 'manifest.json'), JSON.stringify({
      manifest_version: 3, name: 'Split membership fixture', version: '1',
      permissions: ['tabs', 'tabGroups'], background: {service_worker: 'fixture.js'},
    }));
    fs.writeFileSync(path.join(probe, 'fixture.js'), 'setInterval(() => chrome.runtime.getPlatformInfo(), 10000);');
  }
  const launch = urls => spawn(executable, [
    ...(useProbe ? ['--load-extension=' + probe, '--disable-extensions-except=' + probe] : []),
    '--user-data-dir=' + profile, '--no-first-run', '--disable-background-timer-throttling',
    '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
    ...(profileMove ? ['--profile-directory=Default'] : []),
    ...(privateMenu ? ['--enable-features=NetworkServiceInProcess2'] : []),
    '--no-default-browser-check', '--remote-debugging-port=0',
    ...(windowed
      ? ['--window-position=80,100', '--window-size=1380,900'] : ['--start-maximized']),
    '--force-renderer-accessibility', ...urls], { stdio: 'ignore' });
  let process = launch([base + '/left']);
  let browser, newPage, original;
  async function attach() {
    let port;
    for (let i = 0; i < 150 && !port; i++) {
      try { port = fs.readFileSync(path.join(profile, 'DevToolsActivePort'), 'utf8').split('\n')[0]; }
      catch { await delay(100); }
    }
    if (!port) throw Error('Browser debugging endpoint was not created');
    const api = 'http://127.0.0.1:' + port;
    const version = await (await fetch(api + '/json/version')).json();
    browser = await connect(version.webSocketDebuggerUrl);
    await delay(3000);
    return api;
  }
  try {
    let api = await attach();
    execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
      'tests/arc_split_choose.ps1', '-BrowserProcessId', String(process.pid), '-Direction', direction,
      '-EvidenceDirectory', evidence, ...(viaPalette ? ['-ViaPalette'] : []), ...(privateMenu ? ['-PrivateMenu'] : [])],
      { stdio: 'inherit', timeout: 30000 });
    let targets;
    for (let i = 0; i < 80; i++) {
      targets = await (await fetch(api + '/json/list')).json();
      if (targets.filter(target => target.type === 'page').length >= 2) break;
      await delay(200);
    }
    const second = targets.find(target => target.type === 'page' && target.url !== base + '/left');
    if (!second) throw Error('New split pane was not created');
    newPage = await connect(second.webSocketDebuggerUrl);
    await newPage.send('Page.navigate', { url: base + '/first-fallback' });
    await delay(1300);
    if (grid || restart) {
      const choose = action => execFileSync('powershell.exe', ['-NoProfile', '-File',
        'tests/arc_split_choose.ps1', '-BrowserProcessId', String(process.pid),
        '-Direction', action, '-EvidenceDirectory', evidence, ...(privateMenu ? ['-PrivateMenu'] : [])], {stdio:'inherit', timeout:30000});
      async function relaunch() {
        await browser.send('Browser.close');
        browser.ws.close();
        for (let i=0; i<150 && process.exitCode === null; i++) await delay(100);
        if (process.exitCode !== 0) throw Error('Browser did not shut down cleanly');
        fs.rmSync(path.join(profile, 'DevToolsActivePort'), {force:true});
        process = launch([]);
        api = await attach();
      }
      async function checkRestart(count) {
        const pages = async () => (await (await fetch(api + '/json/list')).json())
          .filter(t => t.type === 'page').sort((a,b) => a.url.localeCompare(b.url));
        async function sizes() {
          const tabs = await pages();
          return Promise.all(tabs.map(async tab => {
            const client = await connect(tab.webSocketDebuggerUrl);
            try {
              return (await client.send('Runtime.evaluate', {
                expression:'[location.href, document.hidden, innerWidth, innerHeight]', returnByValue:true
              })).result.value;
            } finally { client.ws.close(); }
          }));
        }
        const initial = await sizes();
        input(process.pid, direction === 'Bottom' ? 'rows' : 'columns');
        if (count > 2) input(process.pid, 'rows');
        const expected = await sizes();
        const changed = axis => expected.filter((v,i) => v[axis] !== initial[i][axis]).length;
        const stacked = direction === 'Bottom';
        const resizedRows = count === 3 ? 2 : count;
        if (expected.length !== count || expected.some(v => v[1]) ||
            changed(2) !== (stacked ? 0 : count) ||
            changed(3) !== (stacked || count > 2 ? resizedRows : 0)) {
          throw Error('Resize failed ' + JSON.stringify({initial, expected}));
        }
        console.log('Before restart', direction, expected);
        newPage?.ws.close();
        // A second launch without touching the dividers also exercises session rebuilds.
        for (let pass = 1; pass <= 2; pass++) {
          await relaunch();
          let restored;
          for (let i=0; i<25; i++) {
            restored = await sizes();
            if (JSON.stringify(expected) === JSON.stringify(restored)) break;
            await delay(200);
          }
          if (JSON.stringify(expected) !== JSON.stringify(restored)) {
            throw Error('Restored sizes differ: ' + JSON.stringify(restored));
          }
          console.log('PASS restored', direction, count, 'restart', pass);
        }
        targets = await pages();
      }
      if (restart) {
        await checkRestart(2);
        if (direction === 'Bottom') return;
      }
      const onlyPair = paneCount === 2 || pairClose || (drop && direction === 'Bottom');
      for (const count of onlyPair ? [] : paneCount === 3 ? [3] : [3, 4]) {
        if (vacancy && privateMenu) input(process.pid, 'columns');
        choose('Grow');
        await delay(1200);
        const pages = (await (await fetch(api + '/json/list')).json()).filter(t => t.type === 'page');
        if (pages.length !== count) throw Error('Expected ' + count + ' tabs');
        const added = pages.find(p => !targets.some(t => t.id === p.id));
        const pane = await connect(added.webSocketDebuggerUrl);
        await pane.send('Page.navigate', {url: base + '/pane-' + count});
        pane.ws.close();
        await delay(1000);
        targets = pages;
        if (vacancy) continue;
        if (restart) {
          await checkRestart(count);
          continue;
        }
        const measure = () => Promise.all(pages.map(async page => {
          const client = await connect(page.webSocketDebuggerUrl);
          try {
            return (await client.send('Runtime.evaluate', {
              expression:'[document.hidden, innerWidth, innerHeight]', returnByValue:true
            })).result.value;
          } finally { client.ws.close(); }
        }));
        const sizes = await measure();
        if (sizes.some(([hidden,w,h]) => hidden || w <= 0 || h <= 0)) throw Error(JSON.stringify(sizes));
        if (count === 4 && [1,2].some(i => {
          const values = sizes.map(s => s[i]);
          return Math.max(...values) - Math.min(...values) > 2;
        })) throw Error('Unequal quarters ' + JSON.stringify(sizes));
        console.log(capture(process.pid, 'Grid' + count, 'grid-' + count + '.png'), sizes);
        for (const axis of count === 4 ? ['columns', 'rows', 'rowsRight'] : ['columns', 'rows']) {
          input(process.pid, axis);
          const moved = await measure();
          const dim = axis === 'columns' ? 1 : 2;
          const deltas = moved.map((v,i) => v[dim] - sizes[i][dim]);
          const expected = count === 3 && dim === 2 ? 2 : count;
          if (deltas.filter(d => Math.abs(d) > 20).length !== expected ||
              !deltas.some(d => d > 20) || !deltas.some(d => d < -20) ||
              moved.some((v,i) => v[0] || Math.abs(v[3-dim] - sizes[i][3-dim]) > 2)) {
            throw Error(axis + ' drag changed the wrong panes ' + JSON.stringify(moved));
          }
          console.log(capture(process.pid, 'Grid' + count, 'grid-' + count + '-' + axis + '.png'));
          input(process.pid, axis + 'Back');
          const reset = await measure();
          if (reset.some((v,i) => Math.abs(v[dim] - sizes[i][dim]) > 2)) {
            throw Error(axis + ' did not return to center');
          }
        }
      }
      if (restart) return;
      if (!vacancy) {
        for (const page of targets) {
          await browser.send('Target.activateTarget', {targetId:page.id});
          await delay(300);
          const client = await connect(page.webSocketDebuggerUrl);
          try {
            await client.send('Runtime.evaluate', {expression:'window.focus()'});
            const focused = await client.send('Runtime.evaluate', {expression:'document.hasFocus()'});
            if (!focused.result.value) throw Error('Pane did not receive focus ' + page.id);
          } finally { client.ws.close(); }
        }
        choose('Limit');
      }
      const list = async () => (await (await fetch(api + '/json/list')).json()).filter(t => t.type === 'page');
      const dropFirst = drop && direction === 'Bottom';
      const closePane = async page => {
        if (privateMenu) choose(dropFirst ? 'CloseTop' : 'ClosePane');
        else await browser.send('Target.closeTarget', {targetId:page.id});
        await delay(1200);
      };
      async function dimensions(page) {
        const client = await connect(page.webSocketDebuggerUrl);
        try {
          return (await client.send('Runtime.evaluate', {
            expression:'[document.hidden, innerWidth, innerHeight]', returnByValue:true
          })).result.value;
        } finally { client.ws.close(); }
      }
      if (onlyPair) {
        input(process.pid, direction === 'Bottom' ? 'rows' : 'columns');
      } else if (vacancy) {
        input(process.pid, 'columns');
        input(process.pid, 'rows');
      }
      if (firstPane) {
        const initial = await list();
        const first = initial.find(p => p.url === base + '/left');
        const originalSize = await dimensions(first);
        choose('CloseFirst');
        await delay(1200);
        const empty = (await list()).find(p => p.url.includes('browsr-empty.html'));
        if (!empty || JSON.stringify(await dimensions(empty)) !== JSON.stringify(originalSize)) {
          throw Error('Closing the first pane lost its position or size');
        }
        await browser.send('Target.activateTarget', {targetId:empty.id});
        await delay(500);
        choose('Fill:' + base + '/filled');
        await delay(1500);
        const filled = await list();
        if (filled.length !== 4 || !filled.some(p => p.id === empty.id && p.url === base + '/filled')) {
          throw Error('Address bar did not refill the first pane ' + JSON.stringify(filled.map(p=>p.url)));
        }
        choose('CloseKey');
        await delay(1200);
        const held = await list();
        if (held.length !== 4 || !held.some(p => p.url.includes('browsr-empty.html'))) {
          throw Error('Ctrl+W failed to preserve the grid');
        }
        choose('CloseFirst');
        await delay(1200);
        const remaining = await list();
        if (remaining.length !== 3 || !initial.filter(p => p.id !== first.id).every(p => remaining.some(t => t.id === p.id))) {
          throw Error('Closing the first slot lost another tab');
        }
        console.log('PASS inactive first pane, address refill, Ctrl+W and reflow');
        return;
      }
      for (const count of membership ? [paneCount] : onlyPair ? [2] : [4, 3, 2]) {
        const before = await list();
        const pathToClose = dropFirst ? '/left' : count === 2 ? '/first-fallback' : '/pane-' + count;
        const closing = before.find(p => p.url === base + pathToClose);
        const sizes = await Promise.all(before.map(dimensions));
        await closePane(closing);
        let held = await list();
        let blank = held.find(p => p.url.includes('browsr-empty.html'));
        if (!blank || held.length !== count) throw Error('Lost empty pane: ' + JSON.stringify(held.map(t=>t.url)));
        for (const [i,page] of before.entries()) {
          const next = page.id === closing.id ? blank : held.find(t => t.id === page.id);
          if (!next || JSON.stringify(await dimensions(next)) !== JSON.stringify(sizes[i])) {
            throw Error('First close changed a pane: ' + page.url);
          }
        }
        if (drop) {
          const {targetId} = await browser.send('Target.createTarget', {url:base+'/source', background:true});
          await delay(1200);
          let worker, expected;
          async function inspectSource(prepare) {
            if (membership === 'space') {
              if (prepare) {
                await browser.send('Target.activateTarget', {targetId});
                await delay(500);
                choose('SpacePin');
                await delay(500);
                await browser.send('Target.activateTarget', {targetId:blank.id});
              }
              // The pin catalog is written asynchronously to the profile.
              for (let attempt = 0; attempt < 30; attempt++) {
                await delay(500);
                const prefs = JSON.parse(fs.readFileSync(path.join(profile, 'Default', 'Preferences'), 'utf8'));
                const records = prefs.browsr?.pins?.catalog?.records || {};
                const entry = Object.entries(records).find(([,pin]) => pin.home === base + '/source');
                if (entry && !entry[1].favorite) {
                  return {key:entry[0], home:entry[1].home, space:entry[1].space};
                }
              }
              throw Error('Missing Space pin');
            }
            const response = await worker.send('Runtime.evaluate', {
              expression: `(async () => {
                const tab = (await chrome.tabs.query({})).find(t => t.url === "${base}/source");
                if (${prepare}) {
                  if ("${membership}" === "pinned") await chrome.tabs.update(tab.id, {pinned:true});
                  else await chrome.tabs.group({tabIds:[tab.id]});
                }
                const {id,pinned,groupId} = await chrome.tabs.get(tab.id);
                const others = (await chrome.tabs.query({}))
                  .filter(t => t.id !== id && !t.url.includes('browsr-empty.html'))
                  .map(t => [t.id,t.pinned,t.groupId]).sort((a,b) => a[0]-b[0]);
                return {id,pinned,groupId,others};
              })()`, awaitPromise:true, returnByValue:true
            });
            if (response.exceptionDetails) throw Error(JSON.stringify(response.exceptionDetails));
            return response.result.value;
          }
          if (useProbe) {
            const probeTarget = (await (await fetch(api + '/json/list')).json())
              .find(t => t.type === 'service_worker' && t.url.endsWith('/fixture.js'));
            if (!probeTarget) throw Error('Missing membership probe');
            worker = await connect(probeTarget.webSocketDebuggerUrl);
          }
          if (membership) {
            expected = await inspectSource(true);
            if (useProbe && (membership === 'pinned' ? !expected.pinned : expected.groupId < 0)) throw Error('Setup failed');
            await delay(1000);
          }
          const source = await connect((await list()).find(t => t.id === targetId).webSocketDebuggerUrl);
          try {
            await source.send('Runtime.evaluate', {expression:'window.dragMarker = 42'});
            if (count === 4) {
              choose('DropFirst');
              await delay(500);
              const unchanged = await list();
              if (unchanged.length !== count + 1 || !held.every(t => unchanged.some(u => u.id === t.id)) ||
                  (await dimensions(blank))[0]) {
                throw Error('Drop on a filled pane disturbed the split');
              }
              console.log('PASS occupied pane rejected drop');
            }
            choose(dropFirst ? 'DropTop' : 'Drop');
            await delay(1300);
            held = await list();
            const marker = await source.send('Runtime.evaluate', {expression:'window.dragMarker'});
            if (marker.result.value !== 42 || held.length !== count || held.some(t => t.id === blank.id)) {
              throw Error('Drop did not move live tab ' + JSON.stringify(await Promise.all(held.map(async t => [t.url, await dimensions(t)]))));
            }
            for (const [i,old] of before.entries()) {
              const page = held.find(t => t.id === (old.id === closing.id ? targetId : old.id));
              if (!page || JSON.stringify(await dimensions(page)) !== JSON.stringify(sizes[i])) {
                throw Error('Drop changed split geometry or tab identity');
              }
            }
            if (membership) {
              if (membership === 'space') {
                // Flush preferences so a stale pre-drop record cannot pass.
                await browser.send('Browser.close');
                browser.ws.close();
                browser = null;
                for (let i = 0; i < 150 && process.exitCode === null; i++) await delay(100);
                if (process.exitCode !== 0) throw Error('Space pin fixture did not exit cleanly');
              }
              const actual = await inspectSource(false);
              if (JSON.stringify(expected) !== JSON.stringify(actual)) {
                throw Error('Membership changed ' + JSON.stringify({expected,actual}));
              }
              console.log('PASS', membership, direction, count, actual);
              if (mixed) {
                // Keep the grouped page in the last slot while a Favorite
                // replaces the first. The two middle pages stay in Today.
                await source.send('Runtime.evaluate', {expression:"document.title = 'Grouped page'"});
                choose('CloseFirst');
                await delay(1100);
                const newSlot = (await list()).find(t => t.url.includes('browsr-empty.html#split'));
                if (!newSlot) throw Error('First slot did not clear');
                const {targetId:favorite} = await browser.send('Target.createTarget',
                  {url:base + '/favorite', background:true});
                await delay(1000);
                const result = await worker.send('Runtime.evaluate', {
                  expression: `chrome.tabs.query({}).then(tabs => chrome.tabs.update(
                    tabs.find(t => t.url === "${base}/favorite").id, {pinned:true}))`,
                  awaitPromise:true, returnByValue:true
                });
                if (!result.result.value?.pinned) throw Error('Missing Favorite');
                await delay(900);
                const beforeMix = await inspectSource(false);
                choose('DropFirst');
                await delay(1200);
                const afterMix = await inspectSource(false);
                const live = await list();
                if (JSON.stringify(beforeMix) !== JSON.stringify(afterMix) ||
                    afterMix.groupId !== expected.groupId || live.length !== count ||
                    !live.some(t => t.id === favorite) || (await Promise.all(live.map(dimensions))).some(d => d[0])) {
                  throw Error('Mixed drop changed membership ' + JSON.stringify({beforeMix,afterMix}));
                }
                console.log('PASS mixed grid', afterMix);
                return;
              }
              if (useProbe) {
                const snapshot = async () => Promise.all((await list()).sort((a,b) => a.url.localeCompare(b.url))
                  .map(async t => [t.url, ...await dimensions(t)]));
                const previous = await snapshot();
                input(process.pid, direction === 'Bottom' ? 'rows' : 'columns');
                if (count > 2) input(process.pid, 'rows');
                await delay(500);
                const resized = await snapshot();
                if (JSON.stringify(previous) === JSON.stringify(resized)) throw Error('Independent resize failed');
                worker.ws.close();
                source.ws.close();
                await relaunch();
                await delay(1500);
                const restored = await snapshot();
                if (JSON.stringify(restored) !== JSON.stringify(resized)) {
                  throw Error('Independent restore changed layout ' + JSON.stringify({resized,restored}));
                }
                const restoredWorker = (await (await fetch(api + '/json/list')).json())
                  .find(t => t.type === 'service_worker' && t.url.endsWith('/fixture.js'));
                if (!restoredWorker) throw Error('No membership probe after restart');
                worker = await connect(restoredWorker.webSocketDebuggerUrl);
                const saved = await inspectSource(false);
                if (saved.pinned !== expected.pinned || (saved.groupId >= 0) !== (expected.groupId >= 0) ||
                    saved.others.some(([,pin,group]) => pin || group >= 0)) {
                  throw Error('Restored membership changed ' + JSON.stringify(saved));
                }
                console.log('PASS independent resize and restart', membership, direction, count);
                const pages = await list();
                const reopened = pages.find(t => t.url === base + '/source');
                const survivors = pages.filter(t => t.id !== reopened.id);
                await closePane(reopened);
                const vacant = (await list()).find(t => t.url.includes('browsr-empty.html#split'));
                if (!vacant || (await dimensions(vacant))[0]) throw Error('Missing independent vacancy');
                await closePane(vacant);
                const remaining = await list();
                // Closing a live favorite can leave its unloaded sidebar mirror.
                // Check every surviving page by ID without waking that mirror.
                const extra = remaining.filter(t => !survivors.some(p => p.id === t.id));
                if (!survivors.every(p => remaining.some(t => t.id === p.id)) ||
                    extra.length > 1 || extra.some(t => !expected.pinned || t.url !== reopened.url) ||
                    (await Promise.all(survivors.map(dimensions))).some(d => d[0])) {
                  throw Error('Independent close changed survivors ' + JSON.stringify(remaining.map(t => t.url)));
                }
                console.log('PASS independent close and reflow', membership, direction, count);
              }
              return;
            }
            console.log('PASS live sidebar drop', direction, count);
            await closePane(held.find(t => t.id === targetId));
            held = await list();
            blank = held.find(t => t.url.includes('browsr-empty.html'));
          } finally { worker?.ws.close(); source.ws.close(); }
        }
        if (vacancy && !drop && count === 4) {
          const client = await connect(blank.webSocketDebuggerUrl);
          try {
            const background = await client.send('Runtime.evaluate', {
              expression:'getComputedStyle(document.documentElement).backgroundImage', returnByValue:true
            });
            if (!background.result.value?.includes('gradient')) throw Error('Missing Space artwork');
            await client.send('Page.navigate', {url:base + '/refilled'});
          } finally { client.ws.close(); }
          await delay(1100);
          const filled = (await list()).find(p => p.id === blank.id && p.url === base + '/refilled');
          if (!filled) throw Error('Could not refill the vacant pane');
          await closePane(filled);
          const snapshot = async () => Promise.all((await list()).sort((a,b) => a.url.localeCompare(b.url))
            .map(async p => [p.url, ...await dimensions(p)]));
          const expected = await snapshot();
          await relaunch();
          const restored = await snapshot();
          if (JSON.stringify(restored) !== JSON.stringify(expected)) {
            throw Error('Vacant grid changed after restart ' + JSON.stringify({expected, restored}));
          }
          held = await list();
          blank = held.find(p => p.url.includes('browsr-empty.html'));
          if (!blank) throw Error('Refilled page did not leave a fresh vacancy');
          console.log('PASS Space artwork, refill, close and restart');
        }
        await closePane(blank);
        const after = await list();
        if (after.length !== count - 1 || !held.filter(t => t.id !== blank.id).every(p => after.some(t => t.id === p.id))) {
          throw Error('Second close disturbed another tab ' + JSON.stringify([held, after].map(group => group.map(t => [t.id, t.url]))));
        }
        const layout = await Promise.all(after.map(dimensions));
        const heights = layout.map(v => v[2]).sort((a,b) => a-b);
        const axis = direction === 'Bottom' ? 2 : 1;
        const reflowed = count === 2
          ? layout[0][axis] >= sizes[0][axis] + sizes[1][axis]
          : count === 4
          ? heights[2] > heights[1] && heights[0] + heights[1] <= heights[2]
          : heights[0] === heights[1] && heights[0] > Math.min(...sizes.map(v => v[2]));
        if (layout.some(v => v[0]) || !reflowed) throw Error('Lost split ' + JSON.stringify(layout));
        console.log('PASS close, hold and reflow', count, layout);
      }
      return;
    }
    if (profileMove) {
      const left=targets.find(t=>t.url===base+'/left');
      original=await connect(left.webSocketDebuggerUrl);
      const result=await original.send('Network.setCookie',{name:'browsr_fixture',value:'source',url:base});
      if (!result.success) throw Error('Could not set the source profile cookie');
      const menu = action => execFileSync('powershell.exe',['-NoProfile','-ExecutionPolicy','Bypass','-File',
        'tests/arc_split_row_menu.ps1','-BrowserProcessId',String(process.pid),'-Action',action,
        '-ProfileName',destination,...(privateMenu ? ['-PrivateMenu'] : [])],{stdio:'inherit',timeout:30000});
      menu('Cancel transfer');
      let state=await (await fetch(api+'/json/list')).json();
      if (![left.id,second.id].every(id=>state.some(t=>t.id===id))) throw Error('Cancel closed a pane');
      menu('Confirm transfer');
      let copies=[];
      for(let i=0; i<90; i++) {
        state=await (await fetch(api+'/json/list')).json();
        copies=state.filter(t=>[base+'/left',base+'/first-fallback'].includes(t.url));
        if(copies.length===2 && copies.every(t=>![left.id,second.id].includes(t.id))) break;
        await delay(200);
      }
      if(copies.length!==2 || copies.some(t=>[left.id,second.id].includes(t.id)) ||
         new Set(copies.map(t=>t.url)).size!==2) throw Error('Move did not replace exactly the two source tabs');
      for(const copy of copies) {
        const page=await connect(copy.webSocketDebuggerUrl);
        try {
          // DevTools can announce the new target before its document commits.
          // Never retry a wrong cookie once the destination page has loaded.
          let loaded = false;
          for (let attempt = 0; attempt < 100; ++attempt) {
            const {result} = await page.send('Runtime.evaluate', {
              expression: '[location.href, document.readyState, document.cookie]', returnByValue: true,
            });
            const [url, ready, cookie] = result.value || [];
            if (url === copy.url && ready === 'complete') {
              if (cookie !== 'browsr_fixture=destination') throw Error('Destination cookie context was lost');
              loaded = true;
              break;
            }
            await delay(100);
          }
          if (!loaded) throw Error('Transferred pane did not finish loading');
        } finally {page.ws.close();}
      }
      console.log(capture(process.pid,direction,'moved-'+direction+'.png'));
      console.log('PASS cancel and confirm a cross-profile split, both addresses, destination cookies and split layout');
      return;
    }
    if (rowMenu) {
      const left = targets.find(target => target.url === base + '/left');
      original = await connect(left.webSocketDebuggerUrl);
      const before = await Promise.all([original, newPage].map(page => page.send('Page.getNavigationHistory')));
      const chooseRowAction = action => execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        'tests/arc_split_row_menu.ps1', '-BrowserProcessId', String(process.pid), '-Action', action,
        ...(privateMenu ? ['-PrivateMenu'] : []),
        ...(action === 'Duplicate' ? ['-CapturePath', path.resolve(evidence, 'split-row-menu-' + direction + '.png')] : [])],
        {stdio: 'inherit', timeout: 25000});
      chooseRowAction('Duplicate');
      let copies;
      for (let i=0; i<40; i++) {
        copies = (await (await fetch(api + '/json/list')).json()).filter(t => t.type === 'page');
        if (copies.length === 4 && [base + '/left',base + '/first-fallback'].every(url => copies.filter(p => p.url===url).length === 2)) break;
        await delay(150);
      }
      if (copies.length !== 4 || ![base + '/left',base + '/first-fallback'].every(url => copies.filter(p => p.url===url).length === 2))
        throw Error('Duplicate did not create one additional copy of each pane');
      await browser.send('Target.activateTarget',{targetId:left.id});
      await delay(350);
      chooseRowAction('Separate tabs');
      const after = await (await fetch(api + '/json/list')).json();
      for (const [id, url] of [[left.id, base + '/left'], [second.id, base + '/first-fallback']]) {
        if (!after.some(page => page.id === id && page.url === url)) throw Error('Separate tabs lost a pane');
      }
      const history = await Promise.all([original, newPage].map(page => page.send('Page.getNavigationHistory')));
      require('node:assert/strict').deepEqual(history, before);
      console.log('PASS', direction, 'split row menu, separation, both tab IDs and navigation histories');
      return;
    }
    console.log(capture(process.pid, direction, direction + '.png'));
    console.log('PASS direction', direction);
    if (direction !== 'Right' || privateMenu) return;

    original = await connect(targets.find(target => target.url === base + '/left').webSocketDebuggerUrl);
    for (const [side, page] of [['left', original], ['right', newPage]]) {
      input(process.pid, side);
      const result = await page.send('Runtime.evaluate', { expression: 'document.hasFocus()', returnByValue: true });
      if (!result.result.value) throw Error(side + ' pane did not receive focus');
      console.log('PASS focus', side);
    }
    const before = capture(process.pid, 'Boundary', 'drag-before.png');
    input(process.pid, 'drag');
    const after = capture(process.pid, 'Boundary', 'drag-after.png');
    console.log('Divider before:', before, 'after:', after);
    if (Math.abs(Number(after.split(' ')[0]) - Number(before.split(' ')[0])) < 150) throw Error('Divider did not move');
    input(process.pid, 'close');
    await delay(500);
    const remaining = await (await fetch(api + '/json/list')).json();
    if (!remaining.some(target => target.url === base + '/left') ||
        remaining.some(target => target.url === base + '/first-fallback')) throw Error('Wrong split pane closed');
    let saved = false;
    for (let i = 0; i < 50 && !saved; i++) {
      try {
        const bookmarks = JSON.parse(fs.readFileSync(path.join(profile, 'Default', 'Bookmarks'), 'utf8'));
        saved = archivedItems(bookmarks, base + '/first-fallback').length === 1;
      } catch { /* The archive can be written asynchronously. */ }
      if (!saved) await delay(200);
    }
    if (!saved) throw Error('Closed pane was not archived exactly once');
    console.log('PASS close and archive');
  } finally {
    original?.ws.close();
    newPage?.ws.close();
    if (browser) {
      await browser.send('Browser.close').catch(() => {});
      browser.ws.close();
    }
    for (let i = 0; i < 50 && process.exitCode === null; i++) await delay(100);
    if (process.exitCode === null) process.kill();
  }
}

const server = http.createServer((request, response) => {
  const first = request.url === '/left';
  response.writeHead(200, { 'Content-Type': 'text/html' });
  response.end('<title>' + (['/source','/favorite'].includes(request.url) ? 'DragSource' : first ? 'left' : 'first-fallback') + '</title><style>html{background:' +
    (first ? '#307888' : request.url === '/pane-3' ? '#5f50a0' :
      request.url === '/pane-4' ? '#4b9553' : '#b5794b') + '}</style>');
});
server.listen(0, '127.0.0.1', async () => {
  const base = 'http://127.0.0.1:' + server.address().port;
  try {
    const directions = mixed ? ['Right'] : restart || rowMenu || pairClose || drop ? ['Right', 'Bottom'] :
      grid || profileMove ? ['Right'] : ['Right', 'Left', 'Top', 'Bottom'];
    for (const direction of directions) {
      const counts = mixed ? [4] : membership ? (direction === 'Right' ? [2, 3, 4] : [2]) : [null];
      for (const count of counts) await checkDirection(base, direction, count);
    }
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  } finally {
    server.closeAllConnections();
    server.close();
  }
});
