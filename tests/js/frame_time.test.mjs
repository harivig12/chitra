import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

// frame_time.js is a plain browser script (ES5, one global). Load it the way a browser would.
const HERE = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(HERE, "../../app/static/frame_time.js"), "utf8");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(src, ctx);
const T = vm.runInContext("FrameTime", ctx);

const at = (h, m) => new Date(2026, 11, 10, h, m);

test("night window that wraps past midnight", () => {
  assert.equal(T.isNight(at(22, 0), "22:00", "06:00"), true);
  assert.equal(T.isNight(at(23, 59), "22:00", "06:00"), true);
  assert.equal(T.isNight(at(0, 0), "22:00", "06:00"), true);
  assert.equal(T.isNight(at(5, 59), "22:00", "06:00"), true);
  assert.equal(T.isNight(at(6, 0), "22:00", "06:00"), false);
  assert.equal(T.isNight(at(21, 59), "22:00", "06:00"), false);
  assert.equal(T.isNight(at(12, 0), "22:00", "06:00"), false);
});

test("night window inside one day, and an empty one", () => {
  assert.equal(T.isNight(at(13, 0), "13:00", "15:00"), true);
  assert.equal(T.isNight(at(15, 0), "13:00", "15:00"), false);
  assert.equal(T.isNight(at(3, 0), "07:00", "07:00"), false);
  assert.equal(T.isNight(at(3, 0), "bad", "07:00"), false);
});

test("clock text", () => {
  assert.deepEqual({ ...T.clock(at(7, 5), false) }, { time: "7:05", ampm: "am" });
  assert.deepEqual({ ...T.clock(at(0, 30), false) }, { time: "12:30", ampm: "am" });
  assert.deepEqual({ ...T.clock(at(12, 0), false) }, { time: "12:00", ampm: "pm" });
  assert.deepEqual({ ...T.clock(at(19, 42), false) }, { time: "7:42", ampm: "pm" });
  assert.deepEqual({ ...T.clock(at(7, 5), true) }, { time: "07:05", ampm: "" });
});

test("date text", () => {
  assert.equal(T.dateText(at(8, 0)), "Thursday, 10 December");
});

test("requested image side matches the server's 64 px steps", () => {
  assert.equal(T.side(1024, 1), 1024);
  assert.equal(T.side(768, 1), 768);
  assert.equal(T.side(1000, 1), 1024);
  assert.equal(T.side(1, 1), 192);
  assert.equal(T.side(5000, 2), 2048);
});
