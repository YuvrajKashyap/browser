import {readFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {connect} from './home_fixture.mjs';

const [profile, pageURL, launched, seedFile] = process.argv.slice(2);

async function waitFor(description, read) {
  const end = Date.now() + 30000;
  let lastError;
  while (Date.now() < end) {
    try {
      const value = await read();
      if (value) return value;
    } catch (error) {
      lastError = error;
    }
    await delay(15);
  }
  throw new Error('Timed out waiting for ' + description, {cause:lastError});
}

const portFile = path.join(profile, 'DevToolsActivePort');
const endpoint = await waitFor('debugging port', () => readFile(portFile, 'utf8'));
const [port, browserPath] = endpoint.trim().split(/\r?\n/);
const browser = await connect('ws://127.0.0.1:' + port + browserPath);
let tab;
try {
  const target = await waitFor('selected restored URL', async () => {
    const response = await fetch('http://127.0.0.1:' + port + '/json/list');
    return (await response.json()).find(item => item.url === pageURL);
  });
  tab = await connect(target.webSocketDebuggerUrl);
  if (seedFile) await tab.send('Page.navigate', {url:seedFile});
  async function evaluate(expression) {
    const reply = await tab.send('Runtime.evaluate', {expression, returnByValue:true});
    return reply.result.value;
  }
  const paint = await waitFor('first contentful paint of the visible fixture', () =>
    evaluate("document.title === 'Restore performance fixture' && document.visibilityState === 'visible' && performance.getEntriesByName('first-contentful-paint')[0]?.startTime"));
  const navigation = await evaluate(`(() => {
    const entry = performance.getEntriesByType('navigation')[0];
    return {epoch:performance.timeOrigin, request:entry.requestStart, response:entry.responseEnd, dom:entry.domContentLoadedEventEnd};
  })()`);
  const before = await evaluate('performance.now()');
  for (const type of ['mousePressed', 'mouseReleased']) {
    await tab.send('Input.dispatchMouseEvent', {type, x:30, y:30, button:'left', clickCount:1});
  }
  const frame = await waitFor('second animation frame after trusted button click', () => evaluate('window.clickFrame'));
  const click = await evaluate('window.clickTime');
  console.log(JSON.stringify({
    launchToDocumentMs:Math.round(navigation.epoch - Number(launched)),
    launchToFcpMs:Math.round(navigation.epoch + paint - Number(launched)),
    documentToRequestMs:Math.round(navigation.request),
    requestToResponseMs:Math.round(navigation.response - navigation.request),
    responseToDomMs:Math.round(navigation.dom - navigation.response),
    domToFcpMs:Math.round(paint - navigation.dom),
    dispatchToHandlerMs:Math.round(click - before),
    handlerToSecondFrameMs:Math.round(frame - click),
  }));
} finally {
  tab?.close();
  await browser.send('Browser.close');
  browser.close();
}
