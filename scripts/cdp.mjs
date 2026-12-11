// A small Chrome DevTools Protocol helper (Node 22+, no dependencies): find Chrome, start it headless, talk to it.
// Adapted from the screenshot tool of a sibling project.
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

export function findChrome() {
  const candidates = [process.env.CHROME_PATH, "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser"].filter(Boolean);
  for (const p of candidates) if (fs.existsSync(p)) return p;
  const pw = path.join(process.env.HOME || "", ".cache", "ms-playwright");
  if (fs.existsSync(pw)) {
    for (const e of fs.readdirSync(pw)) {
      const bin = path.join(pw, e, "chrome-linux64", "chrome");
      if (e.startsWith("chromium-") && fs.existsSync(bin)) return bin;
    }
  }
  throw new Error("No Chrome/Chromium binary found. Set CHROME_PATH.");
}

export async function launchChrome(chromePath, userDataDir, extraArgs = []) {
  const proc = spawn(chromePath, ["--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage", "--disable-crash-reporter",
    "--remote-debugging-port=0", `--user-data-dir=${userDataDir}`, ...extraArgs, "about:blank"],
  { stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, XDG_CONFIG_HOME: userDataDir, XDG_CACHE_HOME: userDataDir } });
  const wsUrl = await new Promise((resolve, reject) => {
    let stderr = "";
    const timer = setTimeout(() => reject(new Error("Timed out waiting for Chrome DevTools WS URL")), 15000);
    proc.stderr.on("data", (chunk) => {
      stderr += chunk.toString();
      const m = stderr.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) { clearTimeout(timer); resolve(m[1]); }
    });
    proc.on("exit", (code) => { clearTimeout(timer); reject(new Error(`Chrome exited early with code ${code}: ${stderr}`)); });
  });
  return { proc, wsUrl };
}

export class CDPClient {
  constructor(wsUrl) { this.ws = new WebSocket(wsUrl); this.nextId = 1; this.pending = new Map(); this.listeners = new Map(); }
  async connect() {
    await new Promise((resolve, reject) => {
      this.ws.addEventListener("open", resolve, { once: true });
      this.ws.addEventListener("error", reject, { once: true });
    });
    this.ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(`${msg.error.code}: ${msg.error.message}`)); else resolve(msg.result);
      } else if (msg.method) {
        for (const fn of this.listeners.get(msg.method) || []) fn(msg.params, msg.sessionId);
      }
    });
  }
  on(method, fn) { if (!this.listeners.has(method)) this.listeners.set(method, []); this.listeners.get(method).push(fn); }
  send(method, params = {}, sessionId = undefined) {
    const id = this.nextId++;
    const payload = { id, method, params };
    if (sessionId) payload.sessionId = sessionId;
    return new Promise((resolve, reject) => { this.pending.set(id, { resolve, reject }); this.ws.send(JSON.stringify(payload)); });
  }
  close() { this.ws.close(); }
}
