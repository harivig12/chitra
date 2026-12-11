/* Photo frame helpers with no DOM. Plain ES5: the frame runs on Safari 9 (iOS 9), which has
   no let/const, arrow functions, template strings, Promise or fetch. Keep it that way. */
var FrameTime = (function () {
  "use strict";

  var DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December"];

  function minutes(hhmm) {
    var m = /^(\d{1,2}):(\d{2})$/.exec(hhmm || "");
    if (!m) { return null; }
    return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
  }

  /* True when `now` falls in [start, end); the window may wrap past midnight (22:00-06:00). */
  function isNight(now, start, end) {
    var s = minutes(start), e = minutes(end), t = now.getHours() * 60 + now.getMinutes();
    if (s === null || e === null || s === e) { return false; }
    return s < e ? (t >= s && t < e) : (t >= s || t < e);
  }

  function pad(n) { return n < 10 ? "0" + n : String(n); }

  function clock(now, h24) {
    var h = now.getHours(), m = pad(now.getMinutes());
    if (h24) { return { time: pad(h) + ":" + m, ampm: "" }; }
    return { time: (h % 12 || 12) + ":" + m, ampm: h < 12 ? "am" : "pm" };
  }

  function dateText(now) {
    return DAYS[now.getDay()] + ", " + now.getDate() + " " + MONTHS[now.getMonth()];
  }

  /* Screen side in device pixels, rounded up to 64 so the server can reuse resized images. */
  function side(cssPx, ratio) {
    var v = Math.ceil((cssPx || 0) * (ratio || 1));
    v = Math.max(160, Math.min(2048, v));
    return Math.min(2048, Math.ceil(v / 64) * 64);
  }

  return { isNight: isNight, clock: clock, dateText: dateText, side: side, minutes: minutes };
}());
