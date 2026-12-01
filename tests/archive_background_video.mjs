// SPDX-License-Identifier: GPL-3.0-only
// Inspect only loopback test documents in the disposable browser.
const [port, phase, playing, paused] = process.argv.slice(2);
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
async function open(url) {
  const target = targets.find(item => item.type === "page" && item.url === url);
  if (!target || !url.startsWith("http://127.0.0.1:")) throw Error("Fixture tab missing");
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let id = 0;
  const pending = new Map();
  ws.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (!pending.has(message.id)) return;
    const { resolve, reject } = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) reject(Error(message.error.message)); else resolve(message.result);
  };
  function send(method, params = {}) {
    return new Promise((resolve, reject) => {
      pending.set(++id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async function probe(expression) {
    for (let attempt = 0; attempt < 12; ++attempt) {
      try {
        const reply = await send("Runtime.evaluate", {
          expression, returnByValue: true, awaitPromise: true, userGesture: true,
        });
        if (reply.exceptionDetails) throw Error(JSON.stringify(reply.exceptionDetails));
        return reply.result.value;
      } catch (error) {
        if (!/navigated|context was destroyed|Cannot find context/i.test(error.message) || attempt === 11) throw error;
        await new Promise(resolve => setTimeout(resolve, 120));
      }
    }
  }
  return { ws, send, probe, id: target.id };
}
const sample = `(() => {const v=document.querySelector("video"); return v && {
  hidden:document.hidden, elementMuted:v.muted, paused:v.paused, frames:v.getVideoPlaybackQuality().totalVideoFrames,
  ready:v.readyState, time:v.currentTime, pip:!!document.pictureInPictureElement
}})()`;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function wait(check) {
  for (let attempt = 0; attempt < 60; ++attempt) {
    const result = await check();
    if (result) return result;
    await sleep(120);
  }
  throw Error("Timed out waiting for synthetic media. See last state above.");
}
const page = await open(playing);
try {
  if (phase === "start") {
    const control = await open(paused);
    try {
      // Both never-shown restored renderers get a temporary opportunity to
      // load media. Neither native tab is selected, and all capture handles
      // are released before we start watching the real archive sweep.
      for (const [tab, url] of [[control, paused], [page, playing]]) {
        console.error("Loading synthetic video", url);
        await tab.send("Emulation.setFocusEmulationEnabled", {enabled: true});
        try {
          await tab.send("Page.navigate", {url});
          await wait(() => tab.probe('!!document.querySelector("video")'));
          await tab.probe('document.querySelector("video").load(); true');
          if (tab === page) await tab.probe('document.querySelector("video").play(); true');
          await wait(async () => {
            const state = await tab.probe(sample);
            return state.ready >= 2 && (tab === control || state.frames > 1);
          });
        } finally {
          await tab.send("Emulation.setFocusEmulationEnabled", {enabled: false});
        }
      }
      // Keep this fixture exercising active playback if the platform pauses
      // a player after a visibility transition or audio-focus change.
      await page.probe(`const fixturePlayer = document.querySelector("video");
        fixturePlayer.addEventListener("pause", () => {
          if (!fixturePlayer.dataset.finished) fixturePlayer.play().catch(() => {});
        });
        fixturePlayer.play(); true`);
      const state = await control.probe(sample);
      if (!state.hidden || state.elementMuted || !state.paused) throw Error(JSON.stringify(state));
    } finally { control.ws.close(); }
  }
  let state;
  try {
    await wait(async () => {
      state = await page.probe(sample);
      return state?.hidden && !state.paused && !state.pip && state.frames > 1;
    });
  } catch (error) {
    throw Error(error.message + " " + JSON.stringify(state));
  }
  if (phase === "check") {
    // The sweep and identity/decoding observations are complete. Release the
    // test-owned media renderer before the fixture closes its browser.
    await page.probe('const v = document.querySelector("video"); v.dataset.finished = "1"; v.pause(); true');
  }
  console.log(JSON.stringify({id: page.id, ...state}));
} finally {
  page.ws.close();
}
