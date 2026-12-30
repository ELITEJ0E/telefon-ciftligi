// ─── Small helpers ──────────────────────────────────────────
const $ = (s) => document.querySelector(s);

/** Build an element. Text is always inserted as text, never as HTML. */
function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== "list") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

function toast(text, bad = false) {
  const el = h("div", { className: "toast" + (bad ? " bad" : "") }, text);
  $("#toasts").append(el);
  setTimeout(() => el.remove(), bad ? 9000 : 3500);
}

async function api(method, path, body) {
  const options = { method };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  let r;
  try { r = await fetch("/api" + path, options); }
  catch { throw new Error("PhoneFarm is not answering. Check that its window is still open."); }
  const data = await r.json().catch(() => ({}));
  if (r.status === 404 && data.detail === "Not Found") throw new Error("An old copy of PhoneFarm is still running. Close its window, then double-click start.bat.");
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Some of the details are missing or not valid.");
  return data;
}

/** Run a click handler with the button disabled, and show any error. */
const busy = (fn) => async (event) => {
  const button = event.currentTarget;
  if (button) button.disabled = true;
  try { await fn(event); } catch (e) { toast(e.message, true); }
  finally { if (button) button.disabled = false; }
};
const button = (label, fn, className = "") => h("button", { type: "button", className, onclick: busy(fn) }, label);
const field = (label, input) => h("label", { className: "field" }, label, input);
const enc = encodeURIComponent;
const when = (iso) => iso ? new Date(iso).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
const size = (b) => b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.ceil(b / 1e3) + " KB";
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// ─── State ──────────────────────────────────────────────────
let state = { phones: [], running: {}, error: null };
let page = { update() {}, leave() {} };
const picked = new Set();
let recording = null;   // { steps, last } while recording an automation
let draft = null;       // the automation being edited
const ready = () => state.phones.filter((p) => p.status === "ready");

async function refresh() {
  try {
    state = await api("GET", "/state");
    showBanner(state.error);
  } catch (e) {
    showBanner(e.message);
    return;
  }
  for (const id of picked) if (!ready().some((p) => p.id === id)) picked.delete(id);
  page.update();
}
function showBanner(text) { $("#banner").hidden = !text; $("#banner").textContent = text || ""; }

/** Do one thing on one or more phones and report the outcome. */
async function act(phones, step, done) {
  const { results } = await api("POST", "/act", { phones, step });
  const failed = results.filter((r) => !r.ok);
  for (const f of failed) toast(`${f.name}: ${f.message}`, true);
  if (done && failed.length < results.length) toast(`${done} on ${plural(results.length - failed.length, "phone")}`);
  return failed.length === 0;
}

// ─── Phones page ────────────────────────────────────────────
const NOTES = {
  needs_permission: "Unlock this phone, tick Always allow, then tap Allow",
  offline: "Not responding. Unplug it and plug it back in.",
  disconnected: "Disconnected",
};

function phoneFacts(p) {
  const facts = [p.wifi ? "Wi-Fi" : "USB"];
  if (p.battery != null) facts.push(`${p.battery}%${p.charging ? " charging" : ""}`);
  if (p.android) facts.push(`Android ${p.android}`);
  return facts.join(", ");
}
function warning(p) {
  if (p.temperature >= 45) return `Hot: ${p.temperature}°C. Let it cool down.`;
  if (p.battery != null && p.battery <= 15 && !p.charging) return "Battery is low";
  if (p.free_gb != null && p.free_gb < 1) return "Storage is almost full";
  return "";
}

function phonesPage(root) {
  let alive = true, shape = "";
  const heading = h("h1", {}, "Phones");
  const summary = h("p", { className: "soft" });
  const all = h("button", { type: "button", onclick: () => {
    const everything = picked.size === ready().length;
    picked.clear();
    if (!everything) ready().forEach((p) => picked.add(p.id));
    update();
  } });
  const bench = h("div", { className: "bench" });
  const bar = h("div", { className: "selection" });
  root.append(h("div", { className: "row spread" }, h("div", {}, heading, summary), all), bench, bar);

  const count = h("span");
  bar.append(count,
    button("Open app", () => chooseApp([...picked])),
    button("Open web page", () => askText("Open a web page", "Web address", "https://", "Open", (url) =>
      act([...picked], { type: "open_url", url }, "Opened"))),
    button("Screenshot", () => act([...picked], { type: "screenshot" }, "Screenshot saved")),
    button("Restart", () => confirmThen(`Restart ${plural(picked.size, "phone")}?`, "They will be unavailable for about a minute.",
      "Restart", () => act([...picked], { type: "reboot" }, "Restarting"))),
    button("Clear", () => { picked.clear(); update(); }, "plain"));

  function card(p) {
    const isReady = p.status === "ready";
    const img = isReady && h("img", { alt: "", hidden: true });
    const device = h("button", { type: "button", className: "device" + (p.status === "needs_permission" ? " ask" : ""), disabled: !isReady && p.status !== "needs_permission",
      onclick: () => isReady && (location.hash = "phone/" + enc(p.id)), "aria-label": isReady ? `Control ${p.name}` : NOTES[p.status] },
      h("span", { className: "note" }, NOTES[p.status] || "Loading screen"), img);
    const el = h("article", { className: "phone" }, device);
    if (isReady) {
      const box = h("input", { type: "checkbox", onchange: () => { box.checked ? picked.add(p.id) : picked.delete(p.id); update(); } });
      el.append(h("label", { className: "check" }, box, h("span", { className: "name" }, p.name)));
      el.box = box;
    } else el.append(h("span", { className: "name" }, p.name));
    el.facts = h("div", { className: "small soft" });
    el.warn = h("div", { className: "small bad" });
    el.append(el.facts, el.warn);
    if (p.wifi && !isReady && p.status !== "disconnected") el.append(button("Disconnect", async () => { await api("DELETE", "/phones/" + enc(p.id)); refresh(); }));
    if (p.status === "disconnected") el.append(button("Remove from list", async () => { await api("DELETE", "/phones/" + enc(p.id)); refresh(); }));
    if (img) thumbnail(p.id, img, device);
    return el;
  }

  async function thumbnail(id, img, device) {
    while (alive && (device.isConnected || !img.src)) {
      if (!document.hidden) await loadScreen(id, 260, img).then(() => { device.querySelector(".note").hidden = true; }, () => {});
      await new Promise((r) => setTimeout(r, 4000));
      if (!device.isConnected) return;
    }
  }

  function update() {
    const phones = state.phones, n = ready().length;
    summary.textContent = n ? `${plural(n, "phone")} ready. Click a screen to control it, or tick several to use them together.` : phones.length ? "No phones are ready yet." : "";
    all.hidden = n < 2;
    all.textContent = picked.size === n ? "Clear selection" : "Select all";
    const now = phones.map((p) => p.id + p.status + p.name).join("|");
    if (now !== shape || !bench.children.length) {
      shape = now;
      bench.replaceChildren(...phones.map(card));
      if (!phones.length) bench.replaceWith(empty); else if (empty.isConnected) empty.replaceWith(bench);
    }
    phones.forEach((p, i) => {
      const el = bench.children[i];
      el.classList.toggle("picked", picked.has(p.id));
      if (el.box) el.box.checked = picked.has(p.id);
      el.facts.textContent = p.status === "ready" ? phoneFacts(p) : "";
      el.warn.textContent = p.status === "ready" ? warning(p) : "";
    });
    bar.hidden = picked.size === 0;
    count.textContent = plural(picked.size, "phone") + " selected";
  }
  const empty = h("section", { className: "sheet stack" }, h("h2", {}, "No phones connected yet"),
    h("p", {}, "Plug in an Android phone with a USB cable, or connect one over Wi-Fi. The steps take about two minutes the first time."),
    h("div", {}, h("button", { type: "button", className: "primary", onclick: connectDialog }, "Show me how")));
  update();
  return { update, leave() { alive = false; } };
}

/** Load a fresh screen picture, swapping it in only once it has arrived. */
async function loadScreen(id, width, img) {
  const r = await fetch(`/api/phones/${enc(id)}/screen?width=${width}`);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "The screen could not be loaded.");
  const url = URL.createObjectURL(await r.blob());
  const old = img.src;
  img.src = url;
  await img.decode().catch(() => {});
  img.hidden = false;
  if (old.startsWith("blob:")) URL.revokeObjectURL(old);
}

// ─── One phone: live control ────────────────────────────────
function phonePage(root, id) {
  let alive = true, pokes = 0;
  const phone = () => state.phones.find((p) => p.id === id);
  const title = h("h1"), facts = h("p", { className: "soft" }), problem = h("p", { className: "bad" });
  const img = h("img", { alt: "Live phone screen. Click to tap, drag to swipe.", draggable: false });
  const live = h("div", { className: "live" }, img);
  const together = h("input", { type: "checkbox" });
  const others = h("label", { className: "check" }, together, h("span"));
  const text = h("input", { placeholder: "Text to type on the phone", "aria-label": "Text to type on the phone" });
  const recordBox = h("div");
  const wifiActions = h("div", { className: "row" });

  const targets = () => together.checked ? [id, ...ready().map((p) => p.id).filter((x) => x !== id)] : [id];
  async function send(step) {
    if (recording) {
      const pause = Math.min(30, Math.max(1, Math.round((Date.now() - recording.last) / 1000)));
      if (recording.steps.length) recording.steps.push({ type: "wait", seconds: pause });
      recording.steps.push(step);
      drawRecording();
    }
    try { await act(targets(), step); } catch (e) { toast(e.message, true); }
    if (recording) recording.last = Date.now();
    pokes++;
  }

  let start = null;
  const at = (e) => {
    const box = img.getBoundingClientRect(), clamp = (v) => Math.min(1, Math.max(0, +v.toFixed(4)));
    return { x: clamp((e.clientX - box.left) / box.width), y: clamp((e.clientY - box.top) / box.height) };
  };
  img.addEventListener("pointerdown", (e) => {
    if (!img.naturalWidth) return;
    e.preventDefault(); img.setPointerCapture(e.pointerId); start = { ...at(e), time: Date.now() };
  });
  img.addEventListener("pointercancel", () => { start = null; });
  img.addEventListener("pointerup", (e) => {
    if (!start) return;
    const from = start, to = at(e), ms = Date.now() - from.time;
    start = null;
    const landscape = img.naturalWidth > img.naturalHeight;
    const dot = h("span", { className: "dot" });
    dot.style.left = img.offsetLeft + to.x * img.offsetWidth + "px";
    dot.style.top = img.offsetTop + to.y * img.offsetHeight + "px";
    live.append(dot); setTimeout(() => dot.remove(), 500);
    if (Math.hypot(to.x - from.x, to.y - from.y) > 0.03 || ms > 500)
      send({ type: "swipe", x: from.x, y: from.y, x2: to.x, y2: to.y, ms: Math.min(3000, Math.max(120, ms)), landscape });
    else send({ type: "tap", x: to.x, y: to.y, landscape });
  });

  const key = (label, name) => h("button", { type: "button", onclick: () => send({ type: "key", key: name }) }, label);
  function drawRecording() {
    recordBox.replaceChildren(recording
      ? h("div", { className: "recording stack" }, h("strong", {}, `Recording: ${plural(recording.steps.filter((s) => s.type !== "wait").length, "action")}`),
          h("p", { className: "small" }, "Use the phone as you normally would. Text you type is saved in the automation, so do not type passwords."),
          h("div", { className: "row" },
            h("button", { type: "button", onclick: () => {
              const steps = recording.steps; recording = null;
              if (!steps.length) return drawRecording();
              draft = blank(steps, [id]); location.hash = "edit";
            } }, "Finish and save"),
            h("button", { type: "button", className: "plain", onclick: () => { recording = null; drawRecording(); } }, "Discard")))
      : h("div", { className: "stack" }, h("h2", {}, "Record an automation"),
          h("p", {}, "Do something once here, then have your phones repeat it on demand or on a schedule."),
          h("div", {}, h("button", { type: "button", className: "primary", onclick: () => { recording = { steps: [], last: Date.now() }; drawRecording(); } }, "Start recording"))));
  }
  drawRecording();

  root.append(h("div", {}, h("a", { href: "#phones" }, "Back to all phones")),
    h("div", { className: "control" },
      h("div", {}, live, h("div", { className: "keys" }, key("Back", "back"), key("Home", "home"), key("Recent apps", "recents"))),
      h("div", { className: "stack" },
        h("div", {}, title, facts, problem),
        h("div", { className: "sheet stack" },
          h("p", { className: "soft" }, "Click the screen to tap. Drag to swipe. Hold to long-press."), others,
          h("form", { className: "row", onsubmit: (e) => { e.preventDefault(); if (text.value) { send({ type: "type", text: text.value }); text.value = ""; } } },
            h("div", { className: "grow" }, text), h("button", { type: "submit" }, "Type"), key("Enter", "enter"), key("Delete", "delete")),
          h("div", { className: "row" },
            h("button", { type: "button", onclick: () => chooseApp([id], (pkg) => send({ type: "open_app", package: pkg })) }, "Open app"),
            key("Wake up", "wake"), key("Screen off", "sleep"), key("Volume up", "volume_up"), key("Volume down", "volume_down"),
            button("Screenshot", () => act([id], { type: "screenshot" }, "Screenshot saved")))),
        h("div", { className: "sheet" }, recordBox),
        h("div", { className: "row" },
          button("Rename", () => askText("Rename this phone", "Name", phone()?.name || "", "Save", async (name) => { await api("PUT", `/phones/${enc(id)}/name`, { name }); await refresh(); })),
          wifiActions,
          button("Restart phone", () => confirmThen("Restart this phone?", "It will be unavailable for about a minute.", "Restart", () => act([id], { type: "reboot" }, "Restarting")), "danger")))));

  (async () => {
    while (alive) {
      const seen = pokes;
      if (!document.hidden && phone()?.status === "ready") {
        try { await loadScreen(id, 540, img); problem.textContent = ""; }
        catch (e) { problem.textContent = e.message; await new Promise((r) => setTimeout(r, 1500)); }
      }
      for (let i = 0; i < 7 && seen === pokes; i++) await new Promise((r) => setTimeout(r, 100));
    }
  })();

  let wasWifi = null;
  function update() {
    const p = phone();
    title.textContent = p?.name || "Phone";
    facts.textContent = p?.status === "ready" ? phoneFacts(p) : "";
    if (p?.status !== "ready") problem.textContent = p ? NOTES[p.status] : "This phone is not connected.";
    const rest = ready().length - 1;
    others.hidden = rest < 1; if (rest < 1) together.checked = false;
    others.lastChild.textContent = `Do the same on ${rest === 1 ? "the other phone" : `all ${rest} other phones`}`;
    if (p && p.wifi !== wasWifi) {
      wasWifi = p.wifi;
      wifiActions.replaceChildren(p.wifi
        ? button("Disconnect", async () => { await api("DELETE", "/phones/" + enc(id)); location.hash = "phones"; refresh(); })
        : button("Switch to Wi-Fi", async () => { toast("Switching. This takes a few seconds."); await api("POST", `/phones/${enc(id)}/wifi`); toast("Connected over Wi-Fi. You can unplug the cable."); refresh(); }));
    }
  }
  update();
  return { update, leave() { alive = false; if (recording && location.hash !== "#edit") { recording = null; toast("Recording discarded"); } } };
}

// ─── Apps page ──────────────────────────────────────────────
function phonePicker(selected) {
  const box = h("div", { className: "stack" });
  const known = new Map(state.phones.map((p) => [p.id, p.name + (p.status === "ready" ? "" : " (not connected)")]));
  selected.forEach((id) => known.has(id) || known.set(id, id + " (not connected)"));
  for (const [id, name] of known) {
    const input = h("input", { type: "checkbox", checked: selected.has(id), onchange: () => input.checked ? selected.add(id) : selected.delete(id) });
    box.append(h("label", { className: "check" }, input, name));
  }
  if (!known.size) box.append(h("p", { className: "soft" }, "Connect a phone first."));
  return box;
}

function appsPage(root) {
  const chosen = new Set(ready().map((p) => p.id));
  const files = h("ul", { className: "list" }), installed = h("ul", { className: "list scroll" }), shots = h("div", { className: "shots" });
  const pickBox = h("div"), which = h("select", { onchange: () => loadInstalled() });
  const upload = h("input", { type: "file", accept: ".apk", "aria-label": "Add an APK file", onchange: async () => {
    if (!upload.files[0]) return;
    const data = new FormData(); data.append("file", upload.files[0]);
    upload.disabled = true;
    try { await api("POST", "/apks", data); toast("APK added"); await loadFiles(); } catch (e) { toast(e.message, true); }
    upload.disabled = false; upload.value = "";
  } });

  async function loadFiles() {
    const list = (await api("GET", "/apks")).files;
    files.replaceChildren(...list.map((f) => h("li", {}, h("div", {}, h("strong", {}, f.name), h("div", { className: "small soft" }, size(f.size))),
      h("div", { className: "row" },
        button("Install", async () => {
          if (!chosen.size) return toast("Tick at least one phone first.", true);
          toast("Installing. Large apps can take a minute.");
          await act([...chosen], { type: "install", apk: f.name }, "Installed"); loadInstalled();
        }, "primary"),
        button("Delete", () => confirmThen(`Delete ${f.name}?`, "It stays installed on your phones. Only the copy in PhoneFarm is deleted.", "Delete",
          async () => { await api("DELETE", "/apks/" + enc(f.name)); await loadFiles(); }), "danger plain")))));
    if (!list.length) files.append(h("li", { className: "soft" }, "No APK files yet. Choose one above."));
  }
  async function loadInstalled() {
    const id = which.value;
    if (!id) return installed.replaceChildren(h("li", { className: "soft" }, "Connect a phone to see its apps."));
    installed.replaceChildren(h("li", { className: "soft" }, "Loading"));
    try {
      const { apps } = await api("GET", `/phones/${enc(id)}/apps`);
      if (which.value !== id) return;
      installed.replaceChildren(...apps.map((a) => h("li", {}, a, h("div", { className: "row" },
        button("Open", () => act([id], { type: "open_app", package: a }, "Opened")),
        button("Close", () => act([id], { type: "close_app", package: a }, "Closed")),
        button("Uninstall", () => confirmThen(`Uninstall ${a}?`, "The app and its data are removed from this phone.", "Uninstall",
          async () => { await act([id], { type: "uninstall", package: a }, "Uninstalled"); loadInstalled(); }), "danger plain")))));
      if (!apps.length) installed.append(h("li", { className: "soft" }, "No apps added to this phone yet."));
    } catch (e) { installed.replaceChildren(h("li", { className: "bad" }, e.message)); }
  }
  async function loadShots() {
    const list = (await api("GET", "/screenshots")).files;
    shots.replaceChildren(...list.map((f) => { const url = "/api/screenshots/" + enc(f.name); return h("div", {},
      h("a", { href: url, target: "_blank", title: "Open full size" }, h("img", { src: url, loading: "lazy", alt: `Screenshot from ${when(f.time * 1000)}` })),
      h("div", { className: "small soft" }, when(f.time * 1000)),
      button("Delete", async () => { await api("DELETE", "/screenshots/" + enc(f.name)); loadShots(); }, "danger plain")); }));
    if (!list.length) shots.replaceChildren(h("p", { className: "soft" }, "Screenshots you take appear here."));
  }

  let shape = null;
  function update() {
    const now = state.phones.map((p) => p.id + p.name + p.status).join("|");
    if (now === shape) return;
    shape = now;
    pickBox.replaceChildren(phonePicker(chosen));
    const before = which.value;
    which.replaceChildren(...ready().map((p) => h("option", { value: p.id }, p.name)));
    if (ready().some((p) => p.id === before)) which.value = before;
    loadInstalled();
  }
  root.append(h("h1", {}, "Apps"), h("div", { className: "two" },
    h("section", { className: "sheet stack" }, h("h2", {}, "Install an app"), field("Add an APK file", upload), h("h3", {}, "Install on"), pickBox, h("h3", {}, "Your APK files"), files),
    h("section", { className: "sheet stack" }, h("h2", {}, "Installed apps"), field("Phone", which), installed)),
    h("section", { className: "sheet stack" }, h("h2", {}, "Screenshots"), shots));
  update();
  loadFiles().catch((e) => toast(e.message, true)); loadShots().catch(() => {});
  return { update, leave() {} };
}

// ─── Automations ────────────────────────────────────────────
const blank = (steps = [], phones = []) => ({ id: null, name: "", steps, phones, channels: [], schedule: { type: "manual", minutes: 60, time: "09:00" }, enabled: true });
const scheduleText = (s) => s.type === "daily" ? `Every day at ${s.time}` : s.type === "interval" ? `Every ${plural(s.minutes, "minute")}` : "Runs when you press Run now";

function automationsPage(root) {
  const list = h("div", { className: "stack" });
  let items = [], before = "";
  root.append(h("div", { className: "row spread" }, h("div", {}, h("h1", {}, "Automations"), h("p", { className: "soft" }, "Steps your phones carry out on demand or on a schedule. PhoneFarm must be running for schedules to work.")),
    h("button", { type: "button", className: "primary", onclick: () => { draft = blank(); location.hash = "edit"; } }, "New automation")), list);

  async function load() { items = (await api("GET", "/automations")).automations; draw(); }
  function draw() {
    list.replaceChildren(...items.map((a) => {
      const run = state.running[a.id];
      const facts = [a.channels?.length && plural(a.channels.length, "channel"), plural(a.steps.length, "step"), a.phones.length ? plural(a.phones.length, "phone") : "all connected phones", scheduleText(a.schedule).replace(/^./, (c) => c.toLowerCase())].filter(Boolean).join(", ");
      const on = h("input", { type: "checkbox", checked: a.enabled, onchange: async () => { try { await api("PUT", `/automations/${a.id}/enabled`, { enabled: on.checked }); } catch (e) { toast(e.message, true); } load(); } });
      return h("section", { className: "sheet row spread" },
        h("div", { className: "grow" }, h("h2", {}, a.name), h("p", { className: "soft" }, facts),
          run ? h("p", { className: "good" }, run.stopping ? "Stopping" : run.channels ? `Running: channel ${run.channel || 1} of ${run.channels}` : `Running: ${run.finished} of ${run.total} phones finished`)
            : a.next_run ? h("p", { className: "small" }, "Next run " + when(a.next_run)) : a.last_run ? h("p", { className: "small" }, "Last run " + when(a.last_run)) : null),
        h("div", { className: "row" },
          a.schedule.type !== "manual" && h("label", { className: "check" }, on, "Schedule on"),
          run ? button("Stop", async () => { await api("POST", `/automations/${a.id}/stop`); refresh(); }, "danger")
            : button("Run now", async () => { const r = await api("POST", `/automations/${a.id}/run`); toast(`Started on ${plural(r.phones, "phone")}`); await refresh(); await load(); }, "primary"),
          button("Edit", () => { draft = { ...structuredClone(a), schedule: { ...blank().schedule, ...a.schedule } }; location.hash = "edit"; }),
          button("Delete", () => confirmThen(`Delete ${a.name}?`, "This cannot be undone.", "Delete", async () => { await api("DELETE", "/automations/" + a.id); await load(); }), "danger plain")));
    }));
    if (!items.length) list.replaceChildren(h("section", { className: "sheet stack" }, h("h2", {}, "No automations yet"),
      h("p", {}, "The easiest way to make one is to record it: open a phone, press Start recording, and do the task once. You can also build it step by step.")));
  }
  load().catch((e) => toast(e.message, true));
  return { update() { const now = JSON.stringify(state.running); if (now !== before) { before = now; load().catch(() => {}); } }, leave() {} };
}

const KEYS = { home: "Home", back: "Back", recents: "Recent apps", enter: "Enter", delete: "Delete", wake: "Wake up", sleep: "Screen off", volume_up: "Volume up", volume_down: "Volume down" };
const SWIPES = { up: [.5, .75, .5, .25], down: [.5, .25, .5, .75], left: [.85, .5, .15, .5], right: [.15, .5, .85, .5] };
const STEP_NAMES = { open_app: "Open app", close_app: "Close app", open_url: "Open web page", open_channel: "Open channel", tap: "Tap", swipe: "Swipe", type: "Type text", key: "Press button", wait: "Wait", screenshot: "Take screenshot", install: "Install APK" };
const DEFAULTS = { open_app: { package: "" }, close_app: { package: "" }, open_url: { url: "https://" }, open_channel: {}, tap: { x: .5, y: .5 }, type: { text: "" }, key: { key: "home" }, wait: { seconds: 2 }, screenshot: {}, install: { apk: "" }, swipe: { x: .5, y: .75, x2: .5, y2: .25, ms: 300 } };

function editPage(root) {
  if (!draft) { location.hash = "automations"; return { update() {}, leave() {} }; }
  const a = draft, chosen = new Set(a.phones);
  let everyone = !a.phones.length, apkNames = [];
  const name = h("input", { value: a.name, maxLength: 80, placeholder: "Morning app check" });
  const steps = h("ol", { className: "steps" }), pick = h("div", { className: "stack" }), schedule = h("div", { className: "stack" });
  const suggestions = h("datalist", { id: "app-ids" });
  const percent = (s, k, label) => h("input", { type: "number", min: 0, max: 100, step: .1, value: +(100 * (s[k] ?? .5)).toFixed(1), "aria-label": label, title: label, oninput: (e) => { s[k] = Math.min(1, Math.max(0, e.target.value / 100)); } });
  const textBox = (s, k, label, extra = {}) => h("input", { value: s[k] ?? "", placeholder: label, "aria-label": label, oninput: (e) => { s[k] = e.target.value.trimStart(); }, ...extra });

  const channels = h("textarea", { value: (a.channels ?? []).join("\n"), rows: 5, spellcheck: false, autocapitalize: "off", placeholder: "@name\nhttps://v.douyin.com/...\nhttps://www.youtube.com/@name" });
  const VISIT = [["open_channel"], ["wait", { seconds: 5 }], ["screenshot"], ["swipe"], ["wait"], ["screenshot"]];
  const addVisit = () => { a.steps.push(...VISIT.map(([type, values]) => ({ type, ...DEFAULTS[type], ...values }))); drawSteps(); };

  function details(s) {
    switch (s.type) {
      case "open_app": case "close_app": return textBox(s, "package", "App ID, such as com.android.settings", { list: "app-ids" });
      case "open_url": return textBox(s, "url", "Web address");
      case "open_channel": return h("span", { className: "soft small" }, "Opens the next channel from your list");
      case "type": return textBox(s, "text", "Text to type");
      case "wait": return h("label", { className: "row" }, h("input", { type: "number", min: 0, max: 3600, step: .5, value: s.seconds ?? 2, style: "width:100px", oninput: (e) => { s.seconds = +e.target.value; } }), "seconds");
      case "tap": return h("div", { className: "row" }, h("div", { style: "width:90px" }, percent(s, "x", "% from the left")), h("div", { style: "width:90px" }, percent(s, "y", "% from the top")), h("span", { className: "small soft" }, "% from left, % from top"));
      case "key": return h("select", { "aria-label": "Button", onchange: (e) => { s.key = e.target.value; } }, Object.entries(KEYS).map(([v, l]) => h("option", { value: v, selected: s.key === v }, l)));
      case "install": return h("select", { "aria-label": "APK file", onchange: (e) => { s.apk = e.target.value; } }, h("option", { value: "" }, "Choose an APK file"), apkNames.map((n) => h("option", { value: n, selected: s.apk === n }, n)));
      case "swipe": {
        const at = [s.x ?? .5, s.y ?? .5, s.x2 ?? .5, s.y2 ?? .5];
        const match = Object.keys(SWIPES).find((d) => SWIPES[d].every((v, i) => v === at[i]));
        return h("select", { "aria-label": "Swipe direction", onchange: (e) => { const d = SWIPES[e.target.value]; if (d) [s.x, s.y, s.x2, s.y2] = d; drawSteps(); } },
          !match && h("option", { value: "", selected: true }, at[0] === at[2] && at[1] === at[3] ? "Long press, as recorded" : "As recorded"),
          Object.keys(SWIPES).map((d) => h("option", { value: d, selected: d === match }, "Swipe " + d)));
      }
      default: return h("span", { className: "soft small" }, "Saved on the Apps page");
    }
  }
  function drawSteps() {
    steps.replaceChildren(...a.steps.map((s, i) => h("li", {},
      h("select", { "aria-label": `Step ${i + 1}`, onchange: (e) => { a.steps[i] = { type: e.target.value, ...DEFAULTS[e.target.value] }; drawSteps(); } },
        Object.entries(STEP_NAMES).map(([v, l]) => h("option", { value: v, selected: s.type === v }, l))),
      h("div", {}, details(s)),
      h("div", { className: "row" },
        h("button", { type: "button", disabled: i === 0, "aria-label": `Move step ${i + 1} up`, onclick: () => { a.steps.splice(i - 1, 0, ...a.steps.splice(i, 1)); drawSteps(); } }, "Up"),
        h("button", { type: "button", disabled: i === a.steps.length - 1, "aria-label": `Move step ${i + 1} down`, onclick: () => { a.steps.splice(i + 1, 0, ...a.steps.splice(i, 1)); drawSteps(); } }, "Down"),
        h("button", { type: "button", className: "danger", "aria-label": `Remove step ${i + 1}`, onclick: () => { a.steps.splice(i, 1); drawSteps(); } }, "Remove")))));
  }
  function drawPhones() {
    pick.replaceChildren(
      h("label", { className: "check" }, h("input", { type: "radio", name: "who", checked: everyone, onchange: () => { everyone = true; drawPhones(); } }), "All connected phones"),
      h("label", { className: "check" }, h("input", { type: "radio", name: "who", checked: !everyone, onchange: () => { everyone = false; drawPhones(); } }), "Only these phones"),
      everyone ? "" : phonePicker(chosen));
  }
  function drawSchedule() {
    const s = a.schedule, option = (v, l) => h("option", { value: v, selected: s.type === v }, l);
    schedule.replaceChildren(h("select", { "aria-label": "When to run", onchange: (e) => { s.type = e.target.value; a.enabled = true; drawSchedule(); } }, option("manual", "Only when I press Run now"), option("daily", "Every day"), option("interval", "Repeatedly")),
      s.type === "daily" ? field("Time", h("input", { type: "time", value: s.time, oninput: (e) => { s.time = e.target.value; } })) : s.type === "interval" ? field("Minutes between runs", h("input", { type: "number", min: 1, max: 10080, value: s.minutes, oninput: (e) => { s.minutes = +e.target.value; } })) : "");
  }
  drawSteps(); drawPhones(); drawSchedule();
  api("GET", "/apks").then((r) => { apkNames = r.files.map((f) => f.name); drawSteps(); }).catch(() => {});
  if (ready()[0]) api("GET", `/phones/${enc(ready()[0].id)}/apps`).then((r) => suggestions.append(...["com.android.settings", "com.android.chrome", ...r.apps].map((p) => h("option", { value: p })))).catch(() => {});

  root.append(h("h1", {}, a.id ? "Edit automation" : "New automation"), suggestions,
    h("section", { className: "sheet stack" }, field("Name", name)),
    h("section", { className: "sheet stack" }, h("h2", {}, "Channels"),
      h("p", { className: "soft" }, "Optional. The steps below run once for each channel, on one phone. Visits can open, scroll and take screenshots, but not tap or type. Leave the phone alone while they run."),
      field("Channels to visit, one per line", channels),
      h("p", { className: "small soft" }, "Use @name for TikTok. For Douyin, YouTube and Instagram, paste the link from Share, then Copy link."),
      h("div", {}, h("button", { type: "button", onclick: addVisit }, "Add steps for a channel visit"))),
    h("section", { className: "sheet stack" }, h("h2", {}, "Steps"), h("p", { className: "soft" }, "Each phone is woken up first, then does these in order. If a step fails, that phone stops."), steps,
      h("div", {}, h("button", { type: "button", onclick: () => { a.steps.push({ type: "open_app", ...DEFAULTS.open_app }); drawSteps(); } }, "Add step"))),
    h("div", { className: "two" }, h("section", { className: "sheet stack" }, h("h2", {}, "Phones"), pick), h("section", { className: "sheet stack" }, h("h2", {}, "When to run"), schedule)),
    h("div", { className: "row" }, button("Save automation", async () => {
      a.name = name.value.trim(); a.phones = everyone ? [] : [...chosen];
      a.channels = channels.value.split("\n").map((c) => c.trim()).filter(Boolean);
      if (!a.name) throw new Error("Give the automation a name.");
      if (!a.steps.length) throw new Error("Add at least one step.");
      if (!everyone && !chosen.size) throw new Error("Tick at least one phone.");
      const gap = a.steps.findIndex((s) => ["package", "text", "apk", "url"].some((k) => k in DEFAULTS[s.type] && !String(s[k] ?? "").replace(/^https?:\/\/$/, "").trim()));
      if (gap >= 0) throw new Error(`Step ${gap + 1} (${STEP_NAMES[a.steps[gap].type]}) needs to be filled in.`);
      await api("POST", "/automations", a);
      draft = null; toast("Automation saved"); location.hash = "automations";
    }, "primary"), h("button", { type: "button", className: "plain", onclick: () => { draft = null; location.hash = "automations"; } }, "Cancel")));
  return { update() {}, leave() {} };
}

// ─── Activity ───────────────────────────────────────────────
function activityPage(root) {
  const body = h("tbody"), none = h("p", { className: "soft" }, "Nothing yet. Installs, screenshots and automation runs are listed here.");
  const table = h("table", {}, h("thead", {}, h("tr", {}, ["Time", "Phone", "What", "Result"].map((t) => h("th", {}, t)))), body);
  async function load() {
    const { activity } = await api("GET", "/activity");
    table.hidden = !activity.length; none.hidden = !!activity.length;
    body.replaceChildren(...activity.map((r) => h("tr", {}, h("td", {}, when(r.time)), h("td", {}, r.phone), h("td", {}, r.action),
      h("td", { className: r.ok ? "" : "bad" }, r.ok ? "Done" : "Failed", r.message ? `: ${r.message}` : ""))));
  }
  root.append(h("h1", {}, "Activity"), h("section", { className: "sheet" }, table, none));
  load().catch((e) => toast(e.message, true));
  return { update() { load().catch(() => {}); }, leave() {} };
}

// ─── Dialogs ────────────────────────────────────────────────
const dialog = $("#dialog");
function openDialog(...content) { dialog.replaceChildren(h("div", { className: "stack" }, ...content)); if (!dialog.open) dialog.showModal(); }
const closeButton = (label = "Cancel") => h("button", { type: "button", className: "plain", onclick: () => dialog.close() }, label);

function confirmThen(title, text, label, fn) {
  openDialog(h("h2", {}, title), h("p", {}, text), h("div", { className: "row" }, button(label, async () => { await fn(); dialog.close(); }, "primary"), closeButton()));
}
function askText(title, label, value, action, fn) {
  const input = h("input", { value }), go = h("button", { type: "submit", className: "primary" }, action);
  openDialog(h("h2", {}, title), h("form", { className: "stack", onsubmit: async (e) => { e.preventDefault(); go.disabled = true; try { await fn(input.value.trim()); dialog.close(); } catch (x) { toast(x.message, true); } go.disabled = false; } },
    field(label, input), h("div", { className: "row" }, go, closeButton())));
  input.focus(); input.select();
}
async function chooseApp(ids, then = (pkg) => act(ids, { type: "open_app", package: pkg }, "Opened")) {
  const filter = h("input", { placeholder: "Search or enter an app ID", "aria-label": "Search or enter an app ID" }), list = h("ul", { className: "list scroll" }, h("li", { className: "soft" }, "Loading"));
  let apps = [];
  const open = async (pkg) => { await then(pkg); dialog.close(); };
  const draw = () => {
    const q = filter.value.trim(), found = apps.filter((a) => a.toLowerCase().includes(q.toLowerCase()));
    list.replaceChildren(...found.map((a) => h("li", {}, a, button("Open", () => open(a)))));
    if (!found.length) list.append(h("li", {}, q || "No apps found", q && button("Open", () => open(q))));
  };
  filter.addEventListener("input", draw);
  openDialog(h("h2", {}, "Open an app"), filter, list, h("div", {}, closeButton()));
  try { apps = ["com.android.settings", "com.android.chrome", ...(await api("GET", `/phones/${enc(ids[0])}/apps`)).apps]; } catch (e) { toast(e.message, true); }
  apps = [...new Set(apps)]; draw();
}

function connectDialog() {
  const body = h("div", { className: "stack" });
  const tabs = { usb: h("button", { type: "button", onclick: () => show("usb") }, "USB cable"), wifi: h("button", { type: "button", onclick: () => show("wifi") }, "Wi-Fi") };
  const developer = [h("li", {}, "On the phone, open Settings, then About phone. Tap Build number 7 times. On Xiaomi phones, tap MIUI or OS version instead."), h("li", {}, "Go back and open Developer options. It is often under System or Additional settings.")];
  const usb = () => [h("ol", {}, developer, h("li", {}, "Turn on USB debugging."), h("li", {}, "Plug the phone into this computer with a cable that carries data. Some cables only charge."), h("li", {}, "Unlock the phone. Tick Always allow from this computer, then tap Allow.")),
    h("p", { className: "small soft" }, "On Xiaomi, Redmi and POCO phones, also turn on USB debugging (Security settings) and Install via USB, or taps and installs will be blocked."),
    h("div", { className: "row" }, button("Check for phones", async () => {
      state = await api("POST", "/scan"); page.update();
      const waiting = state.phones.some((p) => p.status === "needs_permission");
      if (ready().length) { dialog.close(); toast(`${plural(ready().length, "phone")} ready`); }
      else toast(waiting ? "Phone found. Unlock it and tap Allow." : state.error || "No phone found. Try another cable or USB port, and check that USB debugging is on.", true);
    }, "primary"), closeButton("Close"))];
  const wifi = () => {
    const pairAt = h("input", { placeholder: "192.168.1.20:37123" }), code = h("input", { placeholder: "6 digits", inputMode: "numeric" }), at = h("input", { placeholder: "192.168.1.20:41235" });
    const connected = async () => { await refresh(); dialog.close(); toast("Phone connected"); };
    return [h("p", {}, "Needs Android 11 or newer, on the same Wi-Fi as this computer. For older phones, connect by USB first, then press Switch to Wi-Fi on the phone's page."),
      h("ol", {}, developer, h("li", {}, "Turn on Wireless debugging and tap its name to open it."), h("li", {}, "Tap Pair device with pairing code. Enter what it shows here:")),
      h("div", { className: "row" }, h("div", { className: "grow" }, field("Pairing address", pairAt)), h("div", { style: "width:130px" }, field("Pairing code", code))),
      h("div", {}, button("Pair phone", async () => {
        const r = await api("POST", "/pair", { address: pairAt.value, code: code.value });
        if (r.connected) return connected();
        at.value = pairAt.value.split(":")[0] + ":"; at.focus();
        toast("Paired. Now enter the main address below.");
      }, "primary")),
      h("h3", {}, "Already paired?"), h("p", { className: "small soft" }, "Use the IP address and port on the main Wireless debugging screen. The port is different from the pairing one, and changes over time."),
      h("div", { className: "row" }, h("div", { className: "grow" }, at), button("Connect", async () => { await api("POST", "/connect", { address: at.value }); await connected(); })), h("div", {}, closeButton("Close"))];
  };
  function show(which) { for (const k in tabs) tabs[k].setAttribute("aria-pressed", k === which); body.replaceChildren(...(which === "usb" ? usb() : wifi())); }
  openDialog(h("h2", {}, "Connect a phone"), h("div", { className: "choice" }, tabs.usb, tabs.wifi), body);
  show("usb");
}
$("#connect-button").onclick = connectDialog;

// ─── Navigation ─────────────────────────────────────────────
const PAGES = { phones: phonesPage, phone: phonePage, apps: appsPage, automations: automationsPage, edit: editPage, activity: activityPage };
function route() {
  const [name, id] = location.hash.slice(1).split("/");
  const key = name in PAGES ? name : "phones";
  page.leave();
  if (dialog.open) dialog.close();
  const root = $("#page"); root.replaceChildren();
  for (const a of document.querySelectorAll("#tabs a")) {
    if (a.hash === "#" + ({ phone: "phones", edit: "automations" }[key] || key)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  page = PAGES[key](root, id && decodeURIComponent(id));
  window.scrollTo(0, 0);
}
addEventListener("hashchange", route);
await refresh();
route();
(async () => { for (;;) { await new Promise((r) => setTimeout(r, 2000)); if (!document.hidden) await refresh(); } })();
