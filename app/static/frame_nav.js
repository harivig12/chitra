/* Photo frame history and tap zones, with no DOM and no clock. Plain ES5: the frame runs on
   Safari 9 (iOS 9), which has no let/const, arrow functions, template strings, Promise or fetch.
   The page keeps the last 20 photos as {id, caption} and holds at most three images in memory:
   the previous, the current and the next one. */
var FrameNav = (function () {
  "use strict";
  var MAX_HISTORY = 20;
  /* Left third, right third, or the middle. */
  function zone(x, width) {
    if (x < width / 3) { return "left"; }
    if (x > width * 2 / 3) { return "right"; }
    return "middle";
  }
  /* What a tap does. At night every tap is ignored. */
  function intent(z, ctx) {
    if (ctx && ctx.night) { return "ignore"; }
    if (z === "left") { return "prev"; }
    if (z === "right") { return "next"; }
    return "toggle";
  }
  function create() { return { entries: [], index: -1 }; }
  function current(nav) { return nav.index >= 0 ? nav.entries[nav.index] : null; }
  function hasAhead(nav) { return nav.index < nav.entries.length - 1; }
  /* Add a photo at the end without moving. Drops the oldest beyond MAX_HISTORY, but never the
     current one: then the new entry is discarded and false comes back. */
  function append(nav, entry) {
    if (nav.entries.length >= MAX_HISTORY) {
      if (nav.index === 0) { return false; }
      nav.entries.shift();
      if (nav.index > 0) { nav.index -= 1; }
    }
    nav.entries.push({ id: entry.id, caption: entry.caption || "" });
    return true;
  }
  function forward(nav) {
    if (!hasAhead(nav)) { return null; }
    nav.index += 1;
    return nav.entries[nav.index];
  }
  function back(nav) {
    if (nav.index <= 0) { return null; }
    nav.index -= 1;
    return nav.entries[nav.index];
  }
  /* Ids of the previous, current and next photos that exist: at most three. */
  function held(nav) {
    var ids = [], i;
    for (i = nav.index - 1; i <= nav.index + 1; i += 1) {
      if (i >= 0 && i < nav.entries.length) { ids.push(nav.entries[i].id); }
    }
    return ids;
  }
  /* Ids in `loaded` that are not in `held`: their images can be dropped. */
  function release(nav, heldIds, loaded) {
    var out = [], i;
    for (i = 0; i < loaded.length; i += 1) {
      if (heldIds.indexOf(loaded[i]) < 0) { out.push(loaded[i]); }
    }
    return out;
  }
  return {
    MAX_HISTORY: MAX_HISTORY, zone: zone, intent: intent, create: create, current: current,
    hasAhead: hasAhead, append: append, forward: forward, back: back, held: held, release: release
  };
}());
