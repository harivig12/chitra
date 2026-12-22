/* Photo frame slideshow (/frame). Plain ES5 for Safari 9 on an iPad mini (iOS 9, 512 MB RAM):
   no let/const, arrow functions, template strings, Promise or fetch. The server picks the photo
   and resizes it to this screen; this page only fetches, crossfades and shows a clock.
   Tap the left third for the previous photo, the right third for the next, the middle to pause
   or continue. History and held images are in frame_nav.js. */
(function () {
  "use strict";

  var body = document.body;
  var token = body.getAttribute("data-k") || "";
  var layers = [document.getElementById("layer-a"), document.getElementById("layer-b")];
  var el = {
    time: document.getElementById("time"), ampm: document.getElementById("ampm"),
    date: document.getElementById("date"), caption: document.getElementById("caption"),
    status: document.getElementById("status")
  };
  var cfg = { interval_s: 10, clock_24h: false, show_clock: true, night: true, night_start: "22:00", night_end: "06:00" };
  // The server renders the saved settings into the page; without them night mode could start
  // from the guess above and, being dark, never fetch the real ones.
  try { var given = JSON.parse(body.getAttribute("data-cfg") || "null"); if (given && given.night_start) { cfg = given; } } catch (e) { /* keep the defaults */ }
  var NIGHT_CHECK_MS = 5 * 60 * 1000; // at night, look for changed settings (e.g. night mode switched off)
  var lastCheck = new Date().getTime();
  var FADE_MS = 1200;
  var RELOAD_MS = 6 * 3600 * 1000; // a fresh page now and then keeps old Safari's memory in check
  var PAUSED = "Paused. Tap to continue.";
  var nav = FrameNav.create();
  var imgs = {};            // id -> loaded Image; only ids in FrameNav.held(nav) are ever kept or in flight
  var loading = {};         // id -> list of callbacks while its image loads
  var layerIds = [null, null];
  var front = 0, shown = false, paused = false, night = false, failures = 0;
  var timer = null, flash = null, fetching = false, wantNext = false, started = new Date().getTime();
  function enc(v) { return encodeURIComponent(v); }

  function getJSON(url, done) {
    var xhr = new XMLHttpRequest(), finished = false;
    var guard = setTimeout(function () { if (!finished) { finished = true; xhr.abort(); done(0, null); } }, 20000);
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4 || finished) { return; }
      finished = true;
      clearTimeout(guard);
      var data = null;
      try { data = JSON.parse(xhr.responseText); } catch (e) { data = null; }
      done(xhr.status, data);
    };
    xhr.open("GET", url, true);
    xhr.send();
  }

  function setStatus(text) { el.status.textContent = text || ""; el.status.className = text ? "status on" : "status"; }

  function setCaption(text) { el.caption.textContent = text || ""; el.caption.className = text ? "caption on" : "caption"; }

  function nightNow() { return cfg.night && FrameTime.isNight(new Date(), cfg.night_start, cfg.night_end); }

  // One place sets the body classes: "night" and "no-clock" (the clock and date are hidden).
  function setBodyClass() {
    var c = (night ? "night" : "") + (cfg.show_clock === false ? " no-clock" : "");
    if (body.className !== c) { body.className = c; }
  }
  function tickClock() {
    var now = new Date(), c = FrameTime.clock(now, cfg.clock_24h);
    el.time.textContent = c.time;
    el.ampm.textContent = c.ampm;
    el.date.textContent = FrameTime.dateText(now);
    if (night && !fetching && now.getTime() - lastCheck >= NIGHT_CHECK_MS) {
      lastCheck = now.getTime();
      fetchAhead(null); // refreshes cfg; the photo is only queued, nothing is shown at night
    }
    var n = nightNow();
    setBodyClass();
    if (n !== night) {
      night = n;
      setBodyClass();
      if (night) {
        // Drop the photos so the decoded images are freed; only the dim clock stays.
        layers[0].style.backgroundImage = "none";
        layers[1].style.backgroundImage = "none";
        layerIds = [null, null];
        clearTimer();
        setCaption("");
        var ids = loadedIds(), i;
        for (i = 0; i < ids.length; i += 1) { drop(ids[i]); }
        shown = false;
      } else {
        next(); // the history is kept; no image is held until the next photo shows
      }
    }
  }

  function url(path, extra) {
    var q = extra || "";
    if (token) { q += (q ? "&" : "") + "k=" + enc(token); }
    return path + (q ? "?" + q : "");
  }
  /* The screen size in device pixels; the server picks single or paired slides by its shape. */
  function sizeQuery() {
    var ratio = window.devicePixelRatio || 1;
    return "w=" + FrameTime.side(window.innerWidth, ratio) + "&h=" + FrameTime.side(window.innerHeight, ratio);
  }
  /* A pair's id is "<a>+<b>"; enc() sends the "+" as %2B so it is never read as a space. */
  function imgSrc(id) { return url("/frame/img/" + enc(id), sizeQuery()); }
  function clearTimer() { if (timer) { clearTimeout(timer); timer = null; } }
  /* Every shown photo restarts the full interval; nothing runs while paused or at night. */
  function arm(ms) {
    clearTimer();
    if (paused || night) { return; }
    timer = setTimeout(function () { timer = null; next(); }, ms);
  }
  function flashStatus(text) {
    if (flash) { clearTimeout(flash); }
    setStatus(text);
    flash = setTimeout(function () { flash = null; setStatus(paused ? PAUSED : ""); }, 2000);
  }
  function idle() { setStatus(paused ? PAUSED : ""); }
  function drop(id) {
    var i, img = imgs[id];
    if (img) { img.onload = null; img.onerror = null; }
    delete imgs[id];
    for (i = 0; i < 2; i += 1) {
      if (layerIds[i] === id) { layers[i].style.backgroundImage = "none"; layerIds[i] = null; }
    }
  }
  function loadedIds() {
    var ids = [], id;
    for (id in imgs) { if (imgs.hasOwnProperty(id)) { ids.push(id); } }
    return ids;
  }
  /* Call done(true) when the image for id is ready, done(false) when it failed. */
  function load(id, done) {
    if (imgs[id]) { if (done) { done(true); } return; }
    if (loading[id]) { if (done) { loading[id].push(done); } return; }
    var img = new Image(), waiting = done ? [done] : [];
    loading[id] = waiting;
    function finish(ok) {
      delete loading[id];
      img.onload = null;
      img.onerror = null;
      // Dropped while loading (it left the held window): throw the image away.
      if (ok && FrameNav.held(nav).indexOf(id) >= 0) { imgs[id] = img; } else if (ok) { ok = false; }
      var i;
      for (i = 0; i < waiting.length; i += 1) { waiting[i](ok); }
    }
    img.onload = function () { finish(true); };
    img.onerror = function () { finish(false); };
    img.src = imgSrc(id);
  }
  /* Keep only previous, current and next in memory; load the ones that are missing. */
  function sync() {
    var h = FrameNav.held(nav), gone = FrameNav.release(nav, h, loadedIds()), i;
    for (i = 0; i < gone.length; i += 1) { drop(gone[i]); }
    for (i = 0; i < h.length; i += 1) { load(h[i], null); }
  }
  function show(id, text) {
    var back = layers[1 - front], old = layers[front], oldAt = front;
    back.style.backgroundImage = "url(\"" + imgSrc(id) + "\")";
    back.className = "layer on";
    old.className = "layer";
    layerIds[1 - front] = id;
    front = 1 - front;
    setCaption(text);
    setTimeout(function () {
      if (old.className === "layer") { old.style.backgroundImage = "none"; layerIds[oldAt] = null; }
    }, FADE_MS + 300);
    shown = true;
  }
  function failed(status, data) {
    failures += 1;
    var msg = data && data.error ? data.error : "Can't reach Photos companion. Trying again.";
    if (status === 403) {
      setStatus(msg);
      arm(5 * 60 * 1000);
      return;
    }
    if (failures >= 2 || !shown) { setStatus(msg); }
    arm(Math.min(60, 5 * failures) * 1000);
  }
  /* Show the current history entry once its image is ready ("Loading" when it must be fetched). */
  function display() {
    var entry = FrameNav.current(nav);
    if (!entry || night) { return; }
    var id = entry.id;
    sync();
    function ready() {
      var now = FrameNav.current(nav);
      if (night || !now || now.id !== id) { return; }
      failures = 0;
      show(id, now.caption);
      idle();
      arm(cfg.interval_s * 1000);
    }
    if (imgs[id]) { ready(); return; }
    setStatus("Loading");
    load(id, function (ok) {
      var now = FrameNav.current(nav);
      if (!now || now.id !== id) { return; }
      if (ok) { ready(); } else { failed(0, null); }
    });
  }
  /* Ask the server for one more photo and add it at the end, without moving. */
  function fetchAhead(done) {
    if (fetching) { if (done) { wantNext = true; } return; }
    fetching = true;
    getJSON(url("/frame/next", sizeQuery()), function (status, data) {
      fetching = false;
      if (status !== 200 || !data || !data.id) { failed(status, data); return; }
      if (data.settings) { cfg = data.settings; setBodyClass(); }
      FrameNav.append(nav, { id: data.id, caption: data.caption });
      if (night) { return; }
      sync();
      if (wantNext) { wantNext = false; next(); } else if (done) { done(); }
    });
  }
  function next() {
    if (night) { return; }
    maybeReload();
    clearTimer();
    if (!FrameNav.hasAhead(nav)) {
      if (!shown) { setStatus("Loading"); }
      fetchAhead(next);
      return;
    }
    FrameNav.forward(nav);
    display();
    if (!FrameNav.hasAhead(nav)) { fetchAhead(null); }
  }
  function prev() {
    if (night) { return; }
    if (!FrameNav.back(nav)) { flashStatus("No earlier photo"); return; }
    clearTimer();
    display();
  }
  function maybeReload() {
    if (new Date().getTime() - started < RELOAD_MS) { return; }
    started = new Date().getTime();
    // Only reload when the server answers; a reload while it is down would leave an error page.
    getJSON("/health", function (status) { if (status === 200) { window.location.reload(); } });
  }
  function toggle() {
    paused = !paused;
    if (paused) {
      clearTimer();
      setStatus(PAUSED);
    } else {
      setStatus("");
      arm(cfg.interval_s * 1000);
    }
  }
  function onTap(ev) {
    var x = ev.clientX || (ev.changedTouches && ev.changedTouches[0].clientX) || 0;
    var what = FrameNav.intent(FrameNav.zone(x, window.innerWidth), { night: night });
    if (what === "prev") { prev(); } else if (what === "next") { next(); } else if (what === "toggle") { toggle(); }
  }
  document.addEventListener("click", onTap, false);
  tickClock();
  setInterval(tickClock, 10000);
  if (!night) { next(); }
}());
