import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import { fileURLToPath } from "node:url";
// frame_nav.js is a plain browser script (ES5, one global). Load it the way a browser would.
const HERE = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(HERE, "../../app/static/frame_nav.js"), "utf8");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(src, ctx);
const N = vm.runInContext("FrameNav", ctx);
const entry = (i) => ({ id: "p" + i, caption: "c" + i });
const filled = (count, index) => {
  const nav = N.create();
  for (let i = 0; i < count; i++) N.append(nav, entry(i));
  nav.index = index;
  return nav;
};
test("tap zones are thirds", () => {
  assert.equal(N.zone(0, 900), "left");
  assert.equal(N.zone(299, 900), "left");
  assert.equal(N.zone(300, 900), "middle");
  assert.equal(N.zone(600, 900), "middle");
  assert.equal(N.zone(601, 900), "right");
  assert.equal(N.zone(900, 900), "right");
});
test("intents, and night ignores every zone", () => {
  assert.equal(N.intent("left", { night: false }), "prev");
  assert.equal(N.intent("right", { night: false }), "next");
  assert.equal(N.intent("middle", { night: false }), "toggle");
  for (const z of ["left", "middle", "right"]) assert.equal(N.intent(z, { night: true }), "ignore");
});
test("first entry is reached by forward", () => {
  const nav = N.create();
  assert.equal(N.current(nav), null);
  assert.equal(N.append(nav, entry(0)), true);
  assert.equal(N.hasAhead(nav), true);
  assert.equal(N.forward(nav).id, "p0");
  assert.equal(N.hasAhead(nav), false);
  assert.equal(N.forward(nav), null);
});
test("back and forward stay inside the list and keep captions", () => {
  const nav = filled(3, 2);
  assert.equal(N.back(nav).caption, "c1");
  assert.equal(N.back(nav).caption, "c0");
  assert.equal(N.back(nav), null);
  assert.equal(nav.index, 0);
  assert.equal(N.forward(nav).id, "p1");
  assert.equal(N.forward(nav).id, "p2");
  assert.equal(N.forward(nav), null);
  assert.equal(nav.index, 2);
});
test("history keeps 20, drops the oldest, and the current never changes by append", () => {
  const nav = filled(20, 19);
  assert.equal(N.append(nav, entry(20)), true);
  assert.equal(nav.entries.length, 20);
  assert.equal(nav.entries[0].id, "p1");
  assert.equal(N.current(nav).id, "p19");
  const old = filled(20, 0);
  assert.equal(N.append(old, entry(20)), false);
  assert.equal(old.entries.length, 20);
  assert.equal(N.current(old).id, "p0");
});
test("held is previous, current and next, at most three", () => {
  assert.deepEqual(Array.from(N.held(filled(5, 2))), ["p1", "p2", "p3"]);
  assert.deepEqual(Array.from(N.held(filled(5, 0))), ["p0", "p1"]);
  assert.deepEqual(Array.from(N.held(filled(5, 4))), ["p3", "p4"]);
  assert.deepEqual(Array.from(N.held(N.create())), []);
  const nav = filled(20, 0);
  for (let i = 0; i < 40; i++) {
    N.forward(nav);
    N.append(nav, entry(100 + i));
    assert.ok(N.held(nav).length <= 3);
    assert.ok(N.held(nav).indexOf(N.current(nav).id) >= 0);
  }
});
test("release lists loaded ids outside held", () => {
  const nav = filled(5, 3);
  assert.deepEqual(Array.from(N.release(nav, N.held(nav), ["p0", "p2", "p3", "p4"])), ["p0"]);
  assert.deepEqual(Array.from(N.release(nav, N.held(nav), [])), []);
});
