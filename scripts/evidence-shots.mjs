#!/usr/bin/env node
// Screenshot evidence for the frame page and admin page, against a throwaway instance (see the README in the output folder).
// Uses the CDP helper in scripts/cdp.mjs. Run it against the demo Immich (scripts/demo_immich.py) so no real photos appear.
// Usage: node scripts/evidence-shots.mjs <outdir> <frameUrl> <deniedUrl> <adminUrl> <startPw> <newPw>
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { findChrome, launchChrome, CDPClient } from "./cdp.mjs";

const [out, frameUrl, deniedUrl, adminUrl, startPw, newPw] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ev-chrome-"));
const { proc, wsUrl } = await launchChrome(findChrome(), dir);
const cdp = new CDPClient(wsUrl);
await cdp.connect();
const { targetId } = await cdp.send("Target.createTarget", { url: "about:blank" });
const { sessionId: sid } = await cdp.send("Target.attachToTarget", { targetId, flatten: true });
await cdp.send("Page.enable", {}, sid);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ev = async (expression) => (await cdp.send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true }, sid)).result.value;
const results = {};
// The frame goes dim at night (22:00 to 06:00 by the browser clock). Pin the page clock to 14:30 so the capture shows a photo whenever it is run.
const NOON = `(function(){var R=Date,d=new R(),t=new R(d.getFullYear(),d.getMonth(),d.getDate(),14,30,0).getTime()-d.getTime();
function D(a,b,c,e,f,g,h){var n=arguments.length;if(n===0)return new R(R.now()+t);if(n===1)return new R(a);return new R(a,b,c||1,e||0,f||0,g||0,h||0);}
D.prototype=R.prototype;D.now=function(){return R.now()+t;};D.UTC=R.UTC;D.parse=R.parse;window.Date=D;})();`;

async function open(url, width, height) {
  await cdp.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: width < 700 }, sid);
  const loaded = new Promise((res) => cdp.on("Page.loadEventFired", (_, s) => s === sid && res()));
  if (url === frameUrl) await cdp.send("Page.addScriptToEvaluateOnNewDocument", { source: NOON }, sid);
  await cdp.send("Page.navigate", { url }, sid);
  await Promise.race([loaded, sleep(8000)]);
  await sleep(500);
}
async function shot(name, full) {
  const m = await ev("JSON.stringify({w:document.documentElement.scrollWidth,iw:innerWidth,h:document.documentElement.scrollHeight,ih:innerHeight})");
  const { w, iw, h, ih } = JSON.parse(m);
  results[name] = { scrollWidth: w, innerWidth: iw, noHorizontalScroll: w <= iw };
  const height = full ? h : ih;
  const { data } = await cdp.send("Page.captureScreenshot", { format: "png", captureBeyondViewport: !!full, clip: { x: 0, y: 0, width: iw, height, scale: 1 } }, sid);
  fs.writeFileSync(`${out}/${name}.png`, Buffer.from(data, "base64"));
}
const ready = async () => { for (let i = 0; i < 40; i++) { if (await ev("document.getElementById('f-album')&&document.getElementById('f-album').options.length>0&&document.getElementById('f-interval').value!==''")) return; await sleep(500); } };
const set = (id, v) => ev(`(()=>{const e=document.getElementById(${JSON.stringify(id)});e.value=${JSON.stringify(v)};e.dispatchEvent(new Event('input',{bubbles:true}));})()`);

try {
  await open(frameUrl, 1024, 768); await sleep(25000); await shot("frame-1024x768-day", false);
  await open(deniedUrl, 1024, 768); await shot("frame-not-allowed-1024x768", false);
  await open(adminUrl, 390, 800); await shot("admin-signin-390", true);
  await open(adminUrl, 1280, 800); await shot("admin-signin-1280", true);
  await set("si-pass", startPw);
  await ev("document.getElementById('signin-form').requestSubmit()"); await sleep(1500);
  await shot("admin-forced-password-change-1280", true);
  await open(adminUrl, 390, 800);
  await shot("admin-forced-password-change-390", true);
  await set("fp-cur", startPw); await set("fp-new", newPw); await set("fp-new2", newPw);
  await ev("document.getElementById('force-form').requestSubmit()"); await sleep(2000);
  await open(adminUrl, 390, 800); await ready(); await shot("admin-settings-390", true);
  await ev("document.getElementById('who-some').click()"); await sleep(6000);
  await shot("admin-people-picker-390", true);
  await open(adminUrl, 1280, 900); await ready(); await shot("admin-settings-1280", true);
  await ev("document.getElementById('who-some').click()"); await sleep(6000);
  await shot("admin-people-picker-1280", true);
  await ev("(()=>{const e=document.getElementById('people-list');e&&e.scrollIntoView();})()"); await sleep(300);
  results.csp = {};
  for (const [n, u] of [["frame", frameUrl], ["admin", adminUrl]]) {
    const r = await fetch(u); results.csp[n] = r.headers.get("content-security-policy");
  }
} finally {
  fs.writeFileSync(`${out}/scroll-check.json`, JSON.stringify(results, null, 2));
  cdp.close(); proc.kill(); await sleep(1500); try { fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5 }); } catch {};
}
console.log(JSON.stringify(results, null, 1));
