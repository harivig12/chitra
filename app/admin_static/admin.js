"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const SOURCE = { admin: "Saved here", env: "From .env", default: "Default" };
  const state = { csrf: "", doc: null, albums: [], people: [], peopleError: "", loadNote: "", picked: new Set(), ips: [], hidden: [], clientIp: "" };

  async function api(method, path, body) {
    const opts = { method, headers: {}, credentials: "same-origin" };
    if (method !== "GET") opts.headers["X-CSRF-Token"] = state.csrf;
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    let res;
    try { res = await fetch(path, opts); } catch { return { status: 0, data: { error: "Cannot reach the admin page. Check the connection and try again." } }; }
    let data = {};
    try { data = await res.json(); } catch { /* not JSON */ }
    if (res.status === 401 && data.error === "sign_in_required" && path !== "/api/signin") show("signin");
    else if (res.status === 403 && data.error === "password_change_required") show("password");
    return { status: res.status, data };
  }
  const say = (el, text) => { el.textContent = text || ""; };
  const msg = (r) => (r.data && typeof r.data.error === "string" && r.data.error) || "Something went wrong. Try again.";

  function show(view) {
    for (const v of ["signin", "password", "admin"]) $("view-" + v).hidden = v !== view;
    $("signout").hidden = view === "signin";
    document.body.dataset.view = view;
    const first = { signin: "si-user", password: "fp-cur", admin: null }[view];
    if (first) $(first).focus();
  }

  // ---- sign in / forced password change ----
  async function boot() {
    const view = document.body.dataset.view;
    if (view === "signin") return show("signin");
    const r = await api("GET", "/api/session");
    if (r.status !== 200) return;
    afterSession(r.data);
  }
  async function afterSession(info) {
    state.csrf = info.csrf; state.clientIp = info.client_ip || "";
    if (info.must_change) return show("password");
    show("admin");
    await loadAll();
  }
  $("signin-form").addEventListener("submit", async (e) => {
    e.preventDefault(); say($("si-err"), "");
    const r = await api("POST", "/api/signin", { username: $("si-user").value, password: $("si-pass").value });
    $("si-pass").value = "";
    if (r.status !== 200) return say($("si-err"), msg(r));
    state.csrf = r.data.csrf;
    const s = await api("GET", "/api/session");
    if (s.status === 200) afterSession(s.data);
  });
  $("force-form").addEventListener("submit", async (e) => {
    e.preventDefault(); say($("fp-err"), "");
    if ($("fp-new").value !== $("fp-new2").value) return say($("fp-err"), "The two new passwords are not the same.");
    const r = await api("POST", "/api/password", { current: $("fp-cur").value, new: $("fp-new").value });
    if (r.status !== 200) return say($("fp-err"), msg(r));
    for (const id of ["fp-cur", "fp-new", "fp-new2"]) $(id).value = "";
    const s = await api("GET", "/api/session");
    if (s.status === 200) afterSession(s.data);
  });
  async function signOut() {
    await api("POST", "/api/signout", {});
    state.csrf = ""; show("signin");
  }
  $("signout").addEventListener("click", signOut);
  $("signout2").addEventListener("click", signOut);

  // ---- loading ----
  async function loadAll() {
    $("my-ip").textContent = state.clientIp;
    $("this-device").hidden = !state.clientIp;
    const [s, a, p, t] = await Promise.all([api("GET", "/api/settings"), api("GET", "/api/albums"), api("GET", "/api/people"), api("GET", "/api/token")]);
    if (s.status !== 200) return banner(msg(s));
    state.albums = a.status === 200 && Array.isArray(a.data) ? a.data : [];
    state.people = p.status === 200 ? p.data.people || [] : [];
    state.peopleError = p.status === 200 ? p.data.error || "" : msg(p);
    state.loadNote = a.status !== 200 ? "The album list could not be loaded: " + msg(a) : "";
    state.tokenInfo = t.status === 200 ? t.data : null;
    renderToken();
    render(s.data);
  }
  function banner(text) { const b = $("banner"); b.textContent = text || ""; b.hidden = !text; }

  // ---- render settings ----
  function render(doc) {
    state.doc = doc;
    const v = doc.values;
    const notes = [state.loadNote];
    if (doc.status === "unreadable") notes.push("Saved settings could not be read, so the values from .env and the defaults are used. Saving now replaces the unreadable file.");
    banner(notes.filter(Boolean).join(" "));
    // album
    const sel = $("f-album"); sel.replaceChildren();
    const names = state.albums.map((x) => x.name);
    if (!names.includes(v.album)) sel.append(new Option(v.album + " (not found)", v.album));
    for (const a of state.albums) sel.append(new Option(`${a.name} (${a.count} photos)`, a.name));
    sel.value = v.album;
    // people
    state.picked = new Set(v.people);
    $("who-all").checked = v.people.length === 0; $("who-some").checked = v.people.length > 0;
    (v.people_mode === "together" ? $("mode-together") : $("mode-any")).checked = true;
    renderPeople();
    // dates, slideshow, night
    $("f-from").value = v.date_from || ""; $("f-to").value = v.date_to || "";
    $("f-interval").value = v.interval_s;
    $("f-otd").checked = v.on_this_day; $("f-details").checked = v.show_details; $("f-24h").checked = v.clock_24h; $("f-clock").checked = v.show_clock;
    $("f-night").checked = v.night; $("f-ns").value = v.night_start; $("f-ne").value = v.night_end;
    state.ips = v.allow_list.slice(); renderIps();
    state.hidden = v.hidden_photos.slice(); renderHidden();
    $("f-open").checked = v.open_mode; $("open-warn").hidden = !v.open_mode;
    renderMeta();
  }
  function renderMeta() {
    for (const box of document.querySelectorAll("[data-meta]")) {
      const f = box.dataset.meta, src = state.doc.sources[f] || "default";
      box.replaceChildren();
      const b = document.createElement("span"); b.className = "badge"; b.textContent = SOURCE[src] || src;
      box.append(b);
      if (src === "admin") {
        const r = document.createElement("button"); r.type = "button"; r.textContent = "Reset to .env";
        r.setAttribute("aria-label", "Reset " + f.replace(/_/g, " ") + " to .env");
        r.addEventListener("click", () => reset(f));
        box.append(r);
      }
    }
  }
  function showErrors(errors) {
    for (const e of document.querySelectorAll("[data-err]")) say(e, "");
    const extra = [];
    for (const [f, m] of Object.entries(errors || {})) {
      const el = document.querySelector(`[data-err="${f}"]`);
      if (el) say(el, m); else extra.push(`${f}: ${m}`);
    }
    say($("save-err"), extra.join(" "));
  }

  // ---- people ----
  function renderPeople() {
    const some = $("who-some").checked;
    $("people-picker").hidden = !some;
    say($("people-error"), state.peopleError);
    if (!some) return;
    const q = $("people-search").value.trim().toLowerCase();
    const list = $("people-list"); list.replaceChildren();
    const known = new Set(state.people.map((p) => p.id));
    const rows = state.people.filter((p) => !q || p.name.toLowerCase().includes(q));
    for (const id of state.picked) if (!known.has(id) && !q) rows.unshift({ id, name: "Unknown person (not found in Immich)", missing: true });
    for (const p of rows) {
      const li = document.createElement("li"), lab = document.createElement("label");
      const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = state.picked.has(p.id);
      cb.addEventListener("change", () => { cb.checked ? state.picked.add(p.id) : state.picked.delete(p.id); updateCount(); });
      lab.append(cb);
      if (!p.missing) {
        const img = document.createElement("img"); img.loading = "lazy"; img.decoding = "async"; img.alt = ""; img.width = 44; img.height = 44;
        img.src = `/api/people/${encodeURIComponent(p.id)}/thumbnail`; lab.append(img);
      }
      lab.append(document.createTextNode(p.name));
      li.append(lab); list.append(li);
    }
    updateCount();
  }
  function updateCount() {
    const n = state.picked.size;
    say($("people-count"), `${n} picked. ${state.people.length} named people.`);
    $("mode-box").hidden = n < 2;
  }
  for (const id of ["who-all", "who-some"]) $(id).addEventListener("change", renderPeople);
  $("people-search").addEventListener("input", renderPeople);

  // ---- hidden photos ----
  const PHOTO_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  function renderHidden() {
    const ul = $("hidden-list"); ul.replaceChildren();
    if (!state.hidden.length) { const li = document.createElement("li"); li.textContent = "No photos are hidden."; ul.append(li); }
    for (const id of state.hidden) {
      const li = document.createElement("li"), c = document.createElement("code"); c.textContent = id;
      const b = document.createElement("button"); b.type = "button"; b.className = "ghost"; b.textContent = "Remove";
      b.setAttribute("aria-label", "Remove hidden photo " + id);
      b.addEventListener("click", () => { state.hidden = state.hidden.filter((x) => x !== id); renderHidden(); say($("save-state"), ""); });
      li.append(c, b); ul.append(li);
    }
  }
  function addHidden(value) {
    const id = value.trim().toLowerCase(); say($("hidden-err"), "");
    if (!id) return;
    if (!PHOTO_ID.test(id)) return say($("hidden-err"), "That is not a photo id. It looks like 0b7e3c1a-1234-4abc-8def-0123456789ab.");
    if (state.hidden.length >= 500 && !state.hidden.includes(id)) return say($("hidden-err"), "At most 500 hidden photos.");
    if (!state.hidden.includes(id)) state.hidden.push(id);
    $("hidden-new").value = "";
    renderHidden();
  }
  $("hidden-add").addEventListener("click", () => addHidden($("hidden-new").value));
  $("hidden-new").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("hidden-add").click(); } });
  // ---- devices ----
  function renderIps() {
    const ul = $("ip-list"); ul.replaceChildren();
    if (!state.ips.length) { const li = document.createElement("li"); li.textContent = "No devices added yet."; ul.append(li); }
    for (const ip of state.ips) {
      const li = document.createElement("li"), c = document.createElement("code"); c.textContent = ip;
      const b = document.createElement("button"); b.type = "button"; b.className = "ghost"; b.textContent = "Remove";
      b.setAttribute("aria-label", "Remove " + ip);
      b.addEventListener("click", () => { state.ips = state.ips.filter((x) => x !== ip); renderIps(); });
      li.append(c, b); ul.append(li);
    }
    $("add-me").disabled = state.ips.includes(state.clientIp);
  }
  function addIp(value) {
    const ip = value.trim(); say($("ip-err"), "");
    if (!ip) return;
    if (state.ips.length >= 64) return say($("ip-err"), "At most 64 addresses.");
    if (!state.ips.includes(ip)) state.ips.push(ip);
    renderIps();
  }
  $("add-me").addEventListener("click", () => addIp(state.clientIp));
  $("ip-add").addEventListener("click", () => { addIp($("ip-new").value); $("ip-new").value = ""; });
  $("ip-new").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("ip-add").click(); } });
  $("f-open").addEventListener("change", () => { $("open-warn").hidden = !$("f-open").checked; });

  // ---- save / reset ----
  function collect() {
    return {
      album: $("f-album").value,
      people: $("who-some").checked ? [...state.picked] : [],
      people_mode: $("mode-together").checked ? "together" : "any",
      date_from: $("f-from").value || null, date_to: $("f-to").value || null,
      interval_s: $("f-interval").value === "" ? null : Number($("f-interval").value),
      on_this_day: $("f-otd").checked, show_details: $("f-details").checked, clock_24h: $("f-24h").checked, show_clock: $("f-clock").checked,
      night: $("f-night").checked, night_start: $("f-ns").value, night_end: $("f-ne").value,
      allow_list: state.ips.slice(), hidden_photos: state.hidden.slice(), open_mode: $("f-open").checked,
    };
  }
  $("view-admin").addEventListener("submit", async (e) => {
    e.preventDefault();
    say($("save-state"), "Saving…"); say($("save-err"), ""); showErrors({});
    $("save").disabled = true;
    const r = await api("PUT", "/api/settings", collect());
    $("save").disabled = false;
    if (r.status === 200) {
      say($("save-state"), "Saved. The frame uses it at its next photo.");
      render(r.data);
    } else {
      say($("save-state"), "");
      if (r.data && r.data.errors) { showErrors(r.data.errors); say($("save-err"), "Nothing was saved. Fix the marked fields and save again."); }
      else say($("save-err"), msg(r));
    }
  });
  $("view-admin").addEventListener("input", () => say($("save-state"), ""));
  async function reset(field) {
    say($("save-err"), "");
    const r = await api("DELETE", "/api/settings/" + encodeURIComponent(field));
    if (r.status === 200) { render(r.data); say($("save-state"), "Reset. Any other unsaved changes were dropped."); }
    else say($("save-err"), r.data && r.data.errors ? Object.values(r.data.errors).join(" ") : msg(r));
  }

  // ---- frame link ----
  function renderToken() {
    const t = state.tokenInfo;
    if (!t) { say($("token-note"), "The frame link could not be loaded."); $("token-show").disabled = $("token-new").disabled = true; return; }
    $("link-text").textContent = t.masked_link;
    $("token-new").disabled = !t.can_change;
    say($("token-note"), t.can_change ? "Open this link on the frame. It works from any device that has it."
      : "The link is set by FRAME_TOKEN in .env, so it cannot be changed here.");
  }
  $("token-show").addEventListener("click", async () => {
    say($("token-err"), "");
    const r = await api("POST", "/api/token/show", {});
    if (r.status === 200) $("link-text").textContent = r.data.link; else say($("token-err"), msg(r));
  });
  $("token-new").addEventListener("click", async () => {
    say($("token-err"), "");
    if (!window.confirm("Make a new link? The old link stops working.")) return;
    const r = await api("POST", "/api/token/new", {});
    if (r.status === 200) $("link-text").textContent = r.data.link; else say($("token-err"), msg(r));
  });

  // ---- account ----
  $("pw-save").addEventListener("click", async () => {
    say($("pw-err"), ""); say($("pw-ok"), "");
    if ($("pw-new").value !== $("pw-new2").value) return say($("pw-err"), "The two new passwords are not the same.");
    const r = await api("POST", "/api/password", { current: $("pw-cur").value, new: $("pw-new").value });
    if (r.status !== 200) return say($("pw-err"), msg(r));
    for (const id of ["pw-cur", "pw-new", "pw-new2"]) $(id).value = "";
    say($("pw-ok"), "Password changed. Other signed-in devices were signed out.");
  });

  boot();
})();
