/* Mod Studio: story scenes (scenes.py): new ones for a mod's own maps and the game's own story files, in one editor.
   Each line is a card: the game's screen with the text typed into it, icons beside it for the rest. Effects, looks and
   the pickers for game codes are in story_fx.js. The studio writes the game's story script. */
"use strict";

const SCN = { cat: {}, faces: {} };

async function sceneCatalog() {
  const key = S.mod || "";
  if (!SCN.cat[key]) {
    SCN.cat[key] = api(`scene-catalog?mod=${encodeURIComponent(key)}`);
    SCN.cat[key].catch(() => { delete SCN.cat[key]; });
  }
  return SCN.cat[key];
}
const faceUrl = (code, face) => `/api/scene-face?code=${encodeURIComponent(code)}&face=${face || 0}`;
const bgUrl = (name) => `/api/scene-background?name=${encodeURIComponent(name)}`;
const soundUrl = (kind, name) => `/api/scene-sound?kind=${kind}&name=${encodeURIComponent(name)}`;
async function faceInfo(code) {
  if (!(code in SCN.faces)) SCN.faces[code] = api(`scene-faces?code=${encodeURIComponent(code)}`);
  try { return await SCN.faces[code]; } catch (err) { delete SCN.faces[code]; throw err; }
}
const faceCount = async (code) => (await faceInfo(code)).count;
const WHEN_LABELS = { start: "Before the battle", end: "After winning", fail: "After losing" };
const SIZE_LABELS = { small: "Small", "": "Normal", big: "Big", huge: "Huge" };
const SIZE_PX = { small: "0.8em", big: "1.35em", huge: "1.7em" };
const sizePx = (v) => SIZE_PX[v] || (+v ? `${(+v / 40).toFixed(2)}em` : "");
const effId = (x) => typeof x === "string" ? x : (x && x.id) || "";
const COLORS = ["#FFFFFF", "#FF5555", "#FFAA33", "#FFE14D", "#66DD66", "#00CCFF", "#5588FF", "#CC77FF", "#999999"];

/** openDialog, wide; the topmost box only (pickers stack over other dialogs). */
function openWide(...content) {
  document.activeElement?.blur?.();         // typing must not go on into the page behind
  const close = openDialog(...content);
  const boxes = [...document.querySelectorAll(".dialog:not(.hidden) .dialog-box")];
  const box = boxes[boxes.length - 1];
  box.classList.add("wide");
  return () => { box.classList.remove("wide"); close(); };
}

// ------------------------------------------------------------------ text: runs <-> editable box

const PAUSE_TEXT = "＋ next box · same speaker and settings";
const PAUSE_TITLE = "The player clicks, then this box goes on with the same speaker and settings (the game's +)";
const PAUSE_HTML = `<span class="sc-pause" contenteditable="false" title="${PAUSE_TITLE.replace(/'/g, "&#39;")}">${PAUSE_TEXT}</span>&#8203;`;
/** Runs ({t, b, i, color, size} | {br} | {pause}) as HTML for the editable box (and the stage preview). */
function runsToNodes(runs, forEdit) {
  const out = [];
  for (const r of runs || []) {
    if (r.br) out.push(h("br"));
    else if (r.pause) out.push(forEdit ? h("span", { class: "sc-pause", contenteditable: "false", title: PAUSE_TITLE }, PAUSE_TEXT)
                                       : h("span", { class: "sc-pause-mark" }, "▼"));
    else if (r.raw !== undefined) { if (forEdit) out.push(h("span", { class: "sc-raw", contenteditable: "false", "data-raw": r.raw, title: "A tag of the game's, kept as it is" }, r.raw)); }
    else if (r.t) {
      let el = document.createTextNode(r.t);
      if (r.b) el = h("b", {}, el);
      if (r.i) el = h("i", {}, el);
      if (r.size || r.color) {
        const span = h("span", r.size ? { "data-size": r.size } : {}, el);
        if (r.size) span.style.fontSize = sizePx(r.size);
        if (r.color) span.style.color = r.color;
        el = span;
      }
      out.push(el);
    }
  }
  return out;
}

function hexColor(v) {
  if (!v) return "";
  if (/^#([0-9a-f]{6}|[0-9a-f]{8})$/i.test(v)) return v.toUpperCase();
  const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(v);
  return m ? "#" + m.slice(1, 4).map(x => (+x).toString(16).padStart(2, "0")).join("").toUpperCase() : "";
}

/** The editable box's content as runs. */
function nodesToRuns(root) {
  const runs = [];
  const push = (r) => {
    const last = runs[runs.length - 1];
    if (r.t !== undefined && last && last.t !== undefined && !!last.b === !!r.b && !!last.i === !!r.i
        && (last.color || "") === (r.color || "") && (last.size || "") === (r.size || "")) last.t += r.t;
    else runs.push(r);
  };
  const walk = (node, st, first) => {
    if (node.nodeType === 3) {
      const t = node.nodeValue.replace(/​/g, "");
      if (t) push(Object.fromEntries(Object.entries({ t, b: st.b, i: st.i, color: st.color, size: st.size }).filter(([, v]) => v)));
      return;
    }
    if (node.nodeType !== 1) return;
    const tag = node.tagName;
    if (tag === "BR") { push({ br: 1 }); return; }
    if (node.classList.contains("sc-pause")) { push({ pause: 1 }); return; }
    if (node.dataset && node.dataset.raw !== undefined) { push({ raw: node.dataset.raw }); return; }
    const s = { ...st };
    if (tag === "B" || tag === "STRONG" || +node.style.fontWeight >= 600 || node.style.fontWeight === "bold") s.b = 1;
    if (tag === "I" || tag === "EM" || node.style.fontStyle === "italic") s.i = 1;
    const c = hexColor(node.getAttribute("color") || node.style.color);
    if (c) s.color = c;
    if (node.dataset && node.dataset.size) s.size = SIZE_PX[node.dataset.size] ? node.dataset.size : +node.dataset.size;
    const block = (tag === "DIV" || tag === "P") && !first;
    if (block && runs.length && !runs[runs.length - 1].br) push({ br: 1 });
    [...node.childNodes].forEach((ch, i) => walk(ch, s, i === 0 && first));
  };
  [...root.childNodes].forEach((ch, i) => walk(ch, {}, i === 0));
  while (runs.length && runs[runs.length - 1].br) runs.pop();
  return runs;
}

/** Formatted stretches in each step of the text (a pause starts a step; a line break stays in it). The game's
    typewriter handles one per step (story_script.text_of writes the rest plain). */
function formattedParts(runs) {
  const out = [];
  let n = 0, last = "";
  for (const r of runs || []) {
    if (r.pause) { out.push(n); n = 0; last = ""; continue; }
    const f = r.t ? `${r.size || ""}|${(r.color || "").toUpperCase()}` : "";
    if (f && f !== "|" && f !== last) n++;
    last = f === "|" ? "" : f;
  }
  out.push(n);
  return out;
}

/** Text box with formatting buttons; onChange(runs). */
function richText(runs, onChange, extras = []) {
  const box = h("div", { class: "sc-text", contenteditable: "true", spellcheck: "true" });
  box.replaceChildren(...runsToNodes(runs, true));
  const warn = h("div", { class: "sc-warn small hidden" }, "The game shows only one coloured or sized part per text box: the first keeps its look, the rest show plain. Put the rest in a ＋ Next box.");
  const check = (rs) => warn.classList.toggle("hidden", Math.max(0, ...formattedParts(rs)) < 2);
  const changed = () => { const rs = nodesToRuns(box); check(rs); onChange(rs); };
  check(runs);
  box.addEventListener("input", changed);
  box.addEventListener("keydown", (ev) => {
    // Enter breaks the line inside the box (the game's //n); + starts the next box (the game's +)
    if (ev.key === "Enter") { ev.preventDefault(); document.execCommand("insertLineBreak"); changed(); }
    if (ev.key === "+") { ev.preventDefault(); document.execCommand("insertHTML", false, PAUSE_HTML); changed(); }
    if ((ev.ctrlKey || ev.metaKey) && ["b", "i", "u"].includes(ev.key.toLowerCase())) ev.preventDefault();   // the game's story text has no bold or italic
  });
  box.addEventListener("paste", (ev) => {
    ev.preventDefault();
    // pasted story text keeps its + (next box) and //n (line break); other line ends become spaces
    const esc = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const raw = (ev.clipboardData || window.clipboardData).getData("text/plain").replace(/\s*[\r\n]+\s*/g, " ");
    document.execCommand("insertHTML", false, raw.split(/(\+|\/\/n)/).map(t => t === "+" ? PAUSE_HTML : t === "//n" ? "<br>" : esc(t)).join(""));
    changed();
  });
  const keep = (fn) => (ev) => { ev.preventDefault(); box.focus(); fn(); changed(); };
  const wrap = (attrs, style) => {
    const sel = window.getSelection();
    if (!sel.rangeCount || sel.isCollapsed || !box.contains(sel.anchorNode)) return toast("Select some text first");
    const range = sel.getRangeAt(0), span = h("span", attrs);
    Object.assign(span.style, style);
    span.append(range.extractContents());
    span.querySelectorAll("[data-size]").forEach(x => { if (attrs["data-size"] !== undefined) { x.removeAttribute("data-size"); x.style.fontSize = ""; } });
    range.insertNode(span);
    sel.removeAllRanges();
  };
  const colorInput = h("input", { type: "color", value: "#ff5555", title: "Any colour" });
  colorInput.addEventListener("input", () => { box.focus(); document.execCommand("styleWithCSS", false, false); document.execCommand("foreColor", false, colorInput.value); changed(); });
  const bar = h("div", { class: "sc-toolbar" },
    h("span", { class: "sc-swatches" }, ...COLORS.map(c => h("button", { class: "sc-swatch", title: "Colour", style: `background:${c}`,
      onmousedown: keep(() => { document.execCommand("styleWithCSS", false, false); document.execCommand("foreColor", false, c); }) })), colorInput),
    ...["small", "big", "huge"].map(sz => h("button", { class: "small", title: `${SIZE_LABELS[sz]} text`, onmousedown: keep(() => wrap({ "data-size": sz }, { fontSize: SIZE_PX[sz] })) }, SIZE_LABELS[sz])),
    h("button", { class: "small", title: "Back to plain text", onmousedown: keep(() => {
      const sel = window.getSelection();
      if (!sel.rangeCount || sel.isCollapsed) return;
      const text = sel.toString();
      document.execCommand("removeFormat");
      document.execCommand("insertText", false, text);
    }) }, "Plain"),
    h("button", { class: "small", title: "Another box after a click, with the same speaker and settings (the game's +). Typing + does the same.", onmousedown: keep(() => {
      document.execCommand("insertHTML", false, PAUSE_HTML);
    }) }, "＋ Next box"), ...extras);
  return h("div", { class: "sc-rich" }, bar, box, warn);
}

// ------------------------------------------------------------------ pickers

function scenePicker(title, items, opts) {
  // opts.thumb(item) -> element, opts.preview(item) -> element (right side), opts.grid
  return new Promise((resolve) => {
    let close, chosen = null, page = 60;
    const search = h("input", { type: "search", placeholder: "Search…" });
    const list = h("div", { class: opts.grid ? "sc-grid" : "sc-list" });
    const side = opts.preview ? h("div", { class: "sc-pick-side" }, h("p", { class: "muted small" }, "Pick one on the left to see it here.")) : null;
    const use = h("button", { class: "primary", disabled: true, onclick: () => { close(); resolve(chosen); } }, "Use this");
    const done = (v) => { close(); resolve(v); };
    const render = () => {
      const q = search.value.trim().toLowerCase();
      const hits = items.filter(r => !q || r.name.toLowerCase().includes(q) || String(r.id).toLowerCase().includes(q));
      list.replaceChildren(...hits.slice(0, page).map(r => {
        const b = h("button", { class: "sc-item", title: r.id }, opts.thumb ? opts.thumb(r) : null,
          h("span", { class: "sc-name" }, r.name), r.name !== r.id && !opts.grid ? h("span", { class: "muted small" }, r.id) : null,
          r.uses ? h("span", { class: "muted small" }, `used ${r.uses}×`) : null);
        b.addEventListener("click", async () => {
          list.querySelectorAll(".sc-item.on").forEach(x => x.classList.remove("on"));
          b.classList.add("on");
          if (!opts.preview) return done(r);
          chosen = { item: r };
          use.disabled = false;
          side.replaceChildren(await opts.preview(r, (v) => { chosen = v; }, () => { close(); resolve(chosen); }));
        });
        return b;
      }), ...[hits.length > page ? h("button", { class: "small", onclick: () => { page += 60; render(); } }, `Show more (${hits.length - page} left)`) : null,
        hits.length ? null : h("div", { class: "empty" }, "Nothing found")].filter(Boolean));
    };
    search.addEventListener("input", () => { page = 60; render(); });
    close = openWide(h("h3", {}, title), opts.help ? h("p", { class: "muted small" }, opts.help) : null, search,
      h("div", { class: "sc-pick" }, list, side),
      h("div", { class: "row" }, opts.preview ? use : null, h("button", { onclick: () => done(null) }, "Cancel")));
    render();
    search.focus();
  });
}

/** A speaker's picture and face: {code, face, name} or null. */
async function pickPortrait(current) {
  const cat = await sceneCatalog();
  const got = await scenePicker("Pick who appears", cat.portraits, {
    help: "Characters as the game's story shows them. Most used first. Pick one to see its faces, then pick a face.",
    preview: async (r, set, finish) => {
      const box = h("div", {}, h("b", {}, r.name), h("p", { class: "muted small" }, "Loading the pictures… (the first time takes a few seconds)"));
      faceCount(r.id).then(n => {
        let face = current && current.code === r.id ? current.face || 0 : 0;
        set({ code: r.id, face, name: r.name });
        const big = h("img", { class: "sc-face-big", src: faceUrl(r.id, face), alt: r.name });
        const strip = h("div", { class: "sc-faces" }, ...Array.from({ length: n }, (_, i) => {
          const label = (r.faces || [])[i];
          const b = h("button", { class: "sc-face" + (i === face ? " on" : ""), title: label || `Face ${i + 1}`,
            onclick: () => { face = i; big.src = faceUrl(r.id, i); strip.querySelectorAll(".on").forEach(x => x.classList.remove("on")); b.classList.add("on"); set({ code: r.id, face: i, name: r.name }); },
            ondblclick: () => finish() }, h("img", { src: faceUrl(r.id, i), loading: "lazy", alt: "" }), label ? h("span", { class: "small" }, label) : null);
          return b;
        }));
        box.replaceChildren(h("b", {}, r.name), n ? h("p", { class: "muted small" }, `${n} face${n === 1 ? "" : "s"}: pick one.`) : h("p", { class: "muted small" }, "No faces found."), big, strip);
      }).catch(err => box.replaceChildren(h("b", {}, r.name), h("p", { class: "muted small" }, err.message)));
      return box;
    },
  });
  return got && got.code ? got : null;
}

async function pickBackground() {
  const cat = await sceneCatalog();
  const got = await scenePicker("Pick a background", cat.backgrounds, {
    grid: true, help: "The game's story backgrounds and pictures, most used first.",
    thumb: (r) => h("img", { src: bgUrl(r.id), loading: "lazy", alt: "" }),
  });
  return got ? got.id : null;
}

function listenButton(kind, id) {
  const audio = h("audio", { preload: "none", src: soundUrl(kind, id) });
  const b = h("button", { class: "small", title: "Listen" }, "▶");
  b.addEventListener("click", (ev) => {
    ev.stopPropagation();
    document.querySelectorAll("audio.sc-playing").forEach(a => { if (a !== audio) { a.pause(); a.classList.remove("sc-playing"); } });
    if (audio.paused) {
      audio.classList.add("sc-playing");
      b.textContent = "…";
      audio.play().then(() => { b.textContent = "■"; }).catch(() => { b.textContent = "▶"; toast("Can't play this here. Listening needs ffmpeg: add its bin folder to PATH, or unzip it into a folder named ffmpeg in the app folder.", 7000); });
    } else { audio.pause(); b.textContent = "▶"; }
  });
  audio.addEventListener("ended", () => { b.textContent = "▶"; });
  audio.addEventListener("pause", () => { b.textContent = "▶"; });
  return h("span", { class: "sc-listen" }, b, audio);
}

async function pickSound(kind) {
  const cat = await sceneCatalog();
  const items = cat[kind].map(r => Object.assign({}, r, { name: r.loop ? `${r.name} (loops)` : r.name }));
  const got = await scenePicker(kind === "music" ? "Pick music" : "Pick a sound", items, {
    help: (kind === "music" ? "Music keeps playing on the next lines until you change it." : "A sound played once when the line starts (sounds marked loops keep going until stopped).")
      + (cat.listen ? " Press ▶ to listen." : " To listen here, install ffmpeg (on PATH, or unzipped into a folder named ffmpeg in the app folder)."),
    thumb: (r) => cat.listen && !r.nofile ? listenButton(kind, r.id) : null,
  });
  document.querySelectorAll("audio.sc-playing").forEach(a => a.pause());
  return got ? got.id : null;
}

/** Short words for a list of effects or marks. */
function effectWords(cat, list, marks) {
  const names = Object.fromEntries((marks ? cat.marks : cat.effects).map(f => [f.id, f.name]));
  const code = (x) => (x.value && x.value.pairs || []).find(p => p[0] === "code")?.[1];
  return (list || []).map(x => {
    const id = effId(x), c = typeof x === "object" && ["effect", "effect_clear"].includes(id) && code(x);
    let v = typeof x === "object" && typeof x.value === "string" && x.value ? ` ${x.value}` : "";
    if (c) v = `: ${((cat.fx_codes || []).find(f => f.id === c) || {}).name || c}`;
    if (id === "credits2" && x.value) v = `: ${((cat.credits || []).find(f => f.id === x.value) || {}).name || x.value}`;
    return id === "other" ? `<${x.tag}>${v}` : (names[id] || id) + v;
  });
}

// ------------------------------------------------------------------ the stage (preview)

/** What is showing at line i: the background and music carried over from earlier lines. */
function stateAt(e, i) {
  let bg = null, music = null, looks = new Set();
  for (let k = 0; k <= i; k++) {
    const l = e.lines[k];
    if (l.locked !== undefined) continue;
    if (l.background) bg = l.background;
    if (l.music !== null && l.music !== undefined) music = l.music;
    const fx = (l.effects || []).map(effId);
    if (fx.includes("tint_off")) looks.clear();
    for (const x of ["night", "memory"]) if (fx.includes(x)) looks.add(x);
  }
  return { bg, music, looks, effects: typeof startedBefore === "function" ? startedBefore(e, i + 1) : [] };
}

/** Animated effects still running on a line, faintly over its picture. */
function fxOverlay(codes) {
  if (!codes || !codes.length) return null;
  const img = h("img", { class: "sc-fx-run", src: fxUrl(codes[codes.length - 1]), alt: "", title: "An animated effect running on this line (started here or earlier)" });
  img.onerror = () => img.remove();
  return img;
}

function stageView(e, i, opts = {}) {
  const l = e.lines[i], st = stateAt(e, i);
  const chars = (l.stage || []).filter(s => s && s.code);
  const fxs = (l.effects || []).map(effId);
  const lit = chars.length && l.speaking >= 0 && l.speaking < chars.length ? l.speaking : -1;
  const parts = [[]];
  for (const r of l.text || []) { if (r.pause) parts.push([]); else parts[parts.length - 1].push(r); }
  const firstText = parts[Math.min(opts.part || 0, parts.length - 1)];
  const stage = h("div", { class: "sc-stage" + (opts.big ? " sc-big" : "") },
    st.bg ? h("img", { class: "sc-bg", src: bgUrl(st.bg), alt: "", loading: "lazy" }) : h("div", { class: "sc-bg sc-none" }),
    h("div", { class: "sc-chars n" + Math.min(chars.length, 3) }, chars.map((c, k) => charNode(c, k, l, fxs, { count: chars.length }))),
    fxOverlay(st.effects),
    fxs.includes("hide_box") ? null : h("div", { class: "sc-box" + (fxs.includes("frame") ? " framed" : "") + (fxs.includes("narrator") ? " narrator" : "") },
      l.name ? h("div", { class: "sc-who" }, l.name) : null,
      h("div", { class: "sc-words" }, runsToNodes(firstText, false)),
      opts.part === undefined || opts.part >= parts.length - 1 ? (l.choices || []).map((c, n) => h("div", { class: "sc-choice" }, `${n + 1}. ${c.replace(/<[^<>]*>/g, "").replace(/\+/g, " ")}`)) : null));
  for (const fx of st.looks) stage.classList.add("fx-" + fx);
  if (opts.play && !opts.part) sceneCatalog().then(cat => playOn(stage, (l.effects || []).filter(x => !["night", "memory"].includes(effId(x))), cat,
    { speaking: lit, started: startedBefore(e, i), sound: false }));
  return stage;
}

async function playScene(e) {
  const lines = e.lines.filter(l => l.locked === undefined);
  e = Object.assign({}, e, { lines });
  let i = 0, part = 0, close;
  const parts = (k) => 1 + (e.lines[k].text || []).filter(r => r.pause).length;
  const music = h("audio", { loop: true }), sfx = h("audio", {});
  const holder = h("div", {});
  let nowMusic = null;
  const show = () => {
    const l = e.lines[i], st = stateAt(e, i);
    holder.replaceChildren(stageView(e, i, { big: true, play: true, part }), h("p", { class: "muted small" }, `Line ${i + 1} of ${e.lines.length}`
      + (parts(i) > 1 ? `, part ${part + 1} of ${parts(i)} (each pause waits for a click)` : "")));
    if (part) return;
    if (st.music !== nowMusic) {
      nowMusic = st.music;
      music.pause();
      if (nowMusic) { music.src = soundUrl("music", nowMusic); music.play().catch(() => {}); }
    }
    if (l.sound && l.sound !== "Stop_AVG_loop") { sfx.src = soundUrl("sounds", l.sound); sfx.play().catch(() => {}); }
  };
  const stop = () => { music.pause(); sfx.pause(); close(); };
  close = openWide(h("h3", {}, e.title || "Scene"), holder,
    h("div", { class: "row" }, h("button", { onclick: () => { if (part > 0) part--; else if (i > 0) { i--; part = parts(i) - 1; } show(); } }, "← Back"),
      h("button", { class: "primary", onclick: () => { if (part < parts(i) - 1) part++; else if (i < e.lines.length - 1) { i++; part = 0; } else return stop(); show(); } }, "Next →"),
      h("button", { onclick: stop }, "Close"), music, sfx));
  show();
}

// ------------------------------------------------------------------ the editor

function sceneEditor(e) {
  const root = h("div", {});
  const draw = async () => {
    const cat = await sceneCatalog();
    root.replaceChildren(sceneHead(e, cat), linesCard(e, cat));
  };
  draw();
  return root;
}

/** Export the scene to a file: the game's script, or clean text. */
function exportDialog(e) {
  const o = { how: "text", notes: true };
  let close;
  const go = async () => {
    try {
      const got = await api("scene-export", { scene: e, how: o.how, notes: o.notes });
      const a = h("a", { href: URL.createObjectURL(new Blob([got.text], { type: "text/plain;charset=utf-8" })), download: got.name });
      document.body.append(a); a.click(); a.remove();
      close();
    } catch (err) { toast(err.message); }
  };
  const box = h("input", { type: "checkbox", checked: true });
  box.addEventListener("change", () => { o.notes = box.checked; });      // an export option: the scene isn't changed
  const notes = h("label", { class: "check" }, box, " With stage notes: background, music, sounds, who is on stage, effects, branches");
  const pick = (how, label, help) => {
    const r = h("input", { type: "radio", name: "sc-export", value: how });
    r.checked = o.how === how;
    r.addEventListener("change", () => { o.how = how; notes.style.display = how === "text" ? "" : "none"; });
    return h("label", { class: "check sc-export-opt" }, r, " ", h("b", {}, label), h("div", { class: "muted small" }, help));
  };
  close = openDialog(h("h3", {}, "Export the scene"),
    pick("text", "Clean text", "Easy to read and share: each line as Name: what they say, choices listed under it."), notes,
    pick("game", "Game script", "Exactly what the game reads (its story syntax), e.g. to put in another mod by hand."),
    h("div", { class: "row" }, h("button", { class: "primary", onclick: go }, "Export"), h("button", { onclick: () => close() }, "Cancel")));
}

function sceneHead(e, cat) {
  const play = h("div", { class: "row" }, h("button", { onclick: () => playScene(e) }, "▶ Play the scene"),
    h("button", { title: "Save the scene as a text file", onclick: () => exportDialog(e) }, "Export…"),
    cat.listen ? null : h("span", { class: "muted small" }, "Music can't be played here: install ffmpeg to listen (on PATH, or unzipped into a folder named ffmpeg in the app folder)."));
  const problems = e.problems && e.problems.length ? h("ul", { class: "problems" }, e.problems.map(p => h("li", {}, p))) : null;
  if (e.source === "game") {
    return card("Scene", problems,
      h("p", {}, e.title ? h("b", {}, e.title) : null, e.title ? " · " : null, h("span", { class: "muted" }, `the game's story file ${e.id}`)),
      h("p", { class: "muted small" }, "This is one of the game's own scenes; it plays where the game plays it. Saving keeps your version in this mod, ",
        "and lines you don't touch stay exactly as the game wrote them. Undo changes puts the game's own back."),
      play);
  }
  const plays = e.plays || (e.plays = []);
  const has = (m, w) => plays.some(p => p.map === m && p.when === w);
  const toggle = (m, w, on) => {
    e.plays = plays.filter(p => !(p.map === m && p.when === w));
    if (on) e.plays.push({ map: m, when: w });
    dirty();
  };
  const maps = cat.maps.length ? h("table", { class: "grid" },
    h("thead", {}, h("tr", {}, h("th", {}, "Map"), ...Object.values(WHEN_LABELS).map(l => h("th", {}, l)))),
    h("tbody", {}, cat.maps.map(m => h("tr", {}, h("td", {}, m.name),
      ...Object.keys(WHEN_LABELS).map(w => {
        const box = h("input", { type: "checkbox" });
        box.checked = has(m.id, w);
        box.addEventListener("change", () => toggle(m.id, w, box.checked));
        return h("td", {}, box);
      })))))
    : h("p", { class: "muted small" }, "This mod has no maps of its own yet. Make one under Maps, then tick when this scene plays.");
  return card("Scene", problems,
    h("div", { class: "fields" }, field("Title", textInput(e, "title", { placeholder: "e.g. Before the ambush", onChange: () => { e.name = e.title; } }),
      "Only for you, to find it in the list.")),
    field("When it plays", maps, "Before the battle plays when the map opens; after winning plays the first time the map is won (later wins only with story replay on). Each map can have one scene for each moment."),
    play);
}

const PAGE = 25;

function linesCard(e, cat) {
  const list = h("div", { class: "sc-lines" });
  let page = 0;
  const blank = () => ({ stage: [], speaking: -1, name: "", radio: false, shake: false, background: null, music: null, sound: "", effects: [], text: [] });
  const pager = () => {
    const pages = Math.ceil(e.lines.length / PAGE);
    if (pages < 2) return null;
    return h("div", { class: "row wrap sc-pager" }, h("span", { class: "muted small" }, "Lines:"),
      ...Array.from({ length: pages }, (_, n) => h("button", { class: "small" + (n === page ? " primary" : ""),
        onclick: () => { page = n; render(); list.scrollIntoView({ block: "start" }); } }, `${n * PAGE + 1}–${Math.min(e.lines.length, (n + 1) * PAGE)}`)));
  };
  const render = () => {
    page = Math.min(page, Math.max(0, Math.ceil(e.lines.length / PAGE) - 1));
    const from = page * PAGE, shown = e.lines.slice(from, from + PAGE);
    list.replaceChildren(...[pager(), ...shown.map((l, k) => lineCard(e, from + k, cat, render)),
      from + PAGE >= e.lines.length ? h("button", { onclick: () => {
        const prev = [...e.lines].reverse().find(l => l.locked === undefined);
        e.lines.push(Object.assign(blank(), prev ? { stage: JSON.parse(JSON.stringify(prev.stage || [])), speaking: prev.speaking, name: prev.name } : {}));
        dirty(); render();
      } }, "+ Add a line") : null, pager()].filter(Boolean));
  };
  render();
  const help = h("p", { class: "muted small" }, "Each card is one text box in the game (＋ Next box, or typing +, adds another box the player clicks to, with the same speaker and settings; Enter breaks the line). Type in the box; click the name to choose who is on stage and who speaks. ",
    "The buttons beside a card set its background, music, sound, effects and choices (lit up when set). The background, music, night and flashback carry on from earlier lines until changed.");
  const body = h("div", {}, list);
  const asText = h("button", { class: "small", title: "See and edit the scene as the game's story file" }, "Edit as text");
  asText.onclick = async () => {
    if (body.firstChild !== list) { body.replaceChildren(list); asText.textContent = "Edit as text"; return; }
    let got;
    try { got = await api("scene-text", { scene: e }); } catch (err) { return toast(err.message); }
    body.replaceChildren(textView(e, got.text, () => { render(); body.replaceChildren(list); asText.textContent = "Edit as text"; }));
    asText.textContent = "Back to cards";
  };
  const fromFile = h("button", { class: "small", title: "Open a story .txt file made elsewhere and check it before it replaces these lines" }, "Import a .txt…");
  fromFile.onclick = () => {
    const pick = h("input", { type: "file", accept: ".txt,text/plain" });
    pick.onchange = async () => {
      const f = pick.files[0];
      if (!f) return;
      const bytes = new Uint8Array(await f.arrayBuffer());
      const utf16 = bytes[0] === 0xFF && bytes[1] === 0xFE;
      const text = new TextDecoder(utf16 ? "utf-16le" : "utf-8").decode(bytes).replace(/^\uFEFF/, "");
      body.replaceChildren(textView(e, text, () => { render(); body.replaceChildren(list); asText.textContent = "Edit as text"; }));
      asText.textContent = "Back to cards";
      toast(`${f.name} opened. Check it, then Apply.`);
    };
    pick.click();
  };
  return card("Lines", h("div", { class: "row wrap" }, help, asText, fromFile), body);
}

/** The scene as the game's story file, one line per text box. Apply checks it and turns it back into cards. */
function textView(e, text, done) {
  const area = h("textarea", { class: "sc-raw", spellcheck: "false", wrap: "off" });
  area.value = text;
  const note = h("div", { class: "sc-warn small" });
  const apply = async (anyway) => {
    let got;
    try { got = await api("scene-parse", { text: area.value }); } catch (err) { return toast(err.message); }
    if (!got.lines.length) return toast("There are no lines");
    if (got.problems.length && !anyway) {
      note.replaceChildren(h("b", {}, "The game may have trouble with this:"), h("ul", {}, ...got.problems.slice(0, 20).map(p => h("li", {}, p))),
        h("button", { class: "small", onclick: () => apply(true) }, "Use it anyway"));
      return;
    }
    e.lines = got.lines;
    dirty();
    toast(`${got.lines.length} lines. Save to keep them.`);
    done();
  };
  return h("div", {}, h("p", { class: "muted small" }, "One line per text box: who is on stage || effects : text. In the text, + starts the next box on a click and //n breaks the line. ",
      "Apply turns it back into cards (it checks it first); Save as usual afterwards."),
    area, note, h("div", { class: "row" }, h("button", { class: "primary small", onclick: () => apply(false) }, "Apply"),
      h("button", { class: "small", onclick: done }, "Cancel")));
}

function nameOf(cat, code) {
  const r = cat.portraits.find(p => p.id === code);
  return r ? r.name : code;
}

/** Give c the place the game's lines usually give its portrait (fairies sit higher), dropping the old one's. */
function liftFor(cat, c, oldCode) {
  const lift = (code) => (cat.portraits.find(p => p.id === code) || {}).lift || "";
  const before = oldCode ? lift(oldCode) : "", now = lift(c.code);
  c.marks = (c.marks || []).filter(m => !(before && m && m.id === "move" && m.value === before));
  if (now && !c.marks.some(m => m && (m.id === "move" || m.id === "move_small"))) c.marks.push({ id: "move", value: now });
}

/** Across, up and size fields for one character on stage (its Moved and Size looks); changed() after each edit. */
function placeFields(cat, c, changed) {
  const mark = (id) => (c.marks || []).find(m => m && m.id === id);
  const put = (id, value, plain) => {
    c.marks = (c.marks || []).filter(m => !(m && m.id === id));
    if (value !== plain) c.marks.push({ id, value });
    changed();
  };
  const xy = () => String((mark("move") || mark("move_small") || {}).value || "0,0").split(",").map(v => +v || 0);
  const num = (value, step, title, onset) => {
    const n = h("input", { type: "number", step, class: "sc-num", title });
    n.value = value;
    n.addEventListener("input", () => onset(n.value));
    return n;
  };
  const setXY = (k) => (v) => {
    const p = xy(); p[k] = Math.round(+v || 0);
    c.marks = (c.marks || []).filter(m => !(m && m.id === "move_small"));
    put("move", `${p[0]},${p[1]}`, "0,0");
  };
  const [x0, y0] = xy();
  const fields = h("div", { class: "sc-place small" },
    h("label", {}, "Across ", num(x0, 10, "Game pixels to the right (left if below 0)", setXY(0))),
    h("label", {}, "Up ", num(y0, 10, "Game pixels up (down if below 0)", setXY(1))),
    h("label", {}, "Size ", num((mark("scale") || {}).value || "1", 0.05, "1 is normal, 1.3 a third bigger", (v) => put("scale", String(+v || 1), "1"))),
    h("button", { class: "small", title: "Back to the place the game's lines usually give this picture, normal size", onclick: () => {
      c.marks = (c.marks || []).filter(m => !(m && ["move", "move_small", "scale"].includes(m.id)));
      liftFor(cat, c);
      changed();
      fields.replaceWith(placeFields(cat, c, changed));
    } }, "Reset"));
  return fields;
}

/** Who is on stage (left to right, their faces and looks), who speaks and the name shown. Edits l; done() after. */
function speakerDialog(e, i, cat, done) {
  const l = e.lines[i];
  let close;
  const group = "sp" + Math.random().toString(36).slice(2);
  const body = h("div", { class: "sc-speaker" });
  const changed = () => { delete l.fixed_chars; dirty(); };
  const draw = () => {
    l.stage = (l.stage || []).filter(Boolean);
    const n = l.stage.length;
    const label = (k) => n < 2 ? "On stage" : k === 0 ? "Left" : k === n - 1 ? "Right" : "Middle";
    const speaks = (k) => {
      const r = h("input", { type: "radio", name: group });
      r.checked = l.speaking === k;
      r.addEventListener("change", () => {
        const before = l.stage[l.speaking], c = l.stage[k];
        if (k >= 0 && c && (!l.name || (before && l.name === nameOf(cat, before.code)))) l.name = nameOf(cat, c.code);
        setSpeaking(l, k); changed(); draw();
      });
      return r;
    };
    const slot = (c, k) => h("div", { class: "sc-slot" + (l.speaking === k ? " speaking" : "") }, h("div", { class: "muted small" }, label(k)),
      h("img", { src: faceUrl(c.code, c.face), alt: "", loading: "lazy" }), h("div", { class: "small" }, nameOf(cat, c.code)),
      looksOf(l, k).length ? h("div", { class: "muted small" }, effectWords(cat, looksOf(l, k), true).join(", ")) : null,
      h("label", { class: "check small" }, speaks(k), " speaks"),
      placeFields(cat, c, changed),
      h("div", { class: "row wrap" },
        h("button", { class: "small", title: "Another character or face", onclick: async () => {
          const got = await pickPortrait(c);
          if (!got) return;
          if (l.speaking === k && (!l.name || l.name === nameOf(cat, c.code))) l.name = got.name;
          const old = c.code;
          Object.assign(c, { code: got.code, face: got.face }); liftFor(cat, c, old); changed(); draw();
        } }, "Change…"),
        h("button", { class: "small", title: "Position, size, darker, grey, radio box, shaking, fading", onclick: () => {
          lookDialog(e, i, k, (ok) => { if (ok) { changed(); draw(); } });
        } }, "Look…"),
        h("button", { class: "small", title: "Take off the stage", onclick: () => {
          if (l.speaking === k) setSpeaking(l, -1);
          l.stage.splice(k, 1);
          if (l.speaking > k) l.speaking--;
          changed(); draw();
        } }, "✕")));
    const add = n < 3 ? h("button", { class: "sc-slot sc-add", onclick: async () => {
      const got = await pickPortrait(null);
      if (!got) return;
      l.stage.push({ code: got.code, face: got.face, marks: [] });
      liftFor(cat, l.stage[l.stage.length - 1]);
      if (l.speaking < 0 && !l.name) { setSpeaking(l, l.stage.length - 1); l.name = got.name; }
      changed(); draw();
    } }, n ? "+ Add a character" : "+ Put someone on stage") : null;
    const swap = n > 1 ? h("button", { class: "small", title: "Swap left and right", onclick: () => {
      l.stage.reverse();
      if (l.speaking >= 0) l.speaking = n - 1 - l.speaking;
      changed(); draw();
    } }, "⇄ Swap sides") : null;
    const narr = h("label", { class: "check" }, speaks(-1), " ", n ? "Nobody on stage speaks (narration, or someone not shown; everyone is dimmed)" : "Narration, or someone not shown");
    body.replaceChildren(...[h("div", { class: "row wrap sc-slots" }, ...l.stage.map(slot), add), swap, narr,
      field("Name shown", textInput(l, "name", { placeholder: "leave empty for narration", onChange: changed }),
        "Across, Up and Size under each character move and resize it (in game pixels; Reset goes back to the place the game usually gives that picture). Radio box, shaking, darker and fading: Look….")].filter(Boolean));
  };
  draw();
  close = openWide(h("h3", {}, "Who is on this line"), body,
    h("div", { class: "row" }, h("button", { class: "primary", onclick: () => { close(); done(); } }, "Done")));
}

/** The player's choices at the end of this line, and whether the line is shown only after one. */
function choicesDialog(l, cat, done) {
  let close;
  const body = h("div", {});
  const draw = () => {
    l.choices ||= [];
    if (l.choices.length && !l.choice_style) l.choice_style = "c";
    if (l.branch === undefined) l.branch = null;
    const branchChoices = { "": "Always" };
    for (let k = 1; k <= 4; k++) branchChoices[k] = `Only after the player picked choice ${k}`;
    body.replaceChildren(
      field("Choices at the end of this line", h("div", {}, ...l.choices.map((c, k) => {
        const inp = h("input", { type: "text", class: "wide" });
        inp.value = c;
        inp.addEventListener("input", () => { l.choices[k] = inp.value; dirty(); });
        return h("div", { class: "row" }, h("span", { class: "muted small" }, `${k + 1}.`), inp,
          h("button", { class: "small", onclick: () => { l.choices.splice(k, 1); dirty(); draw(); } }, "✕"));
      }), h("div", { class: "row wrap" },
        h("button", { class: "small", onclick: () => { l.choices.push(""); dirty(); draw(); body.querySelectorAll("input[type=text]")[l.choices.length - 1]?.focus(); } }, "+ Add a choice"),
        l.choices.length ? h("span", { class: "muted small" }, "Shown as") : null,
        l.choices.length ? selectInput(l, "choice_style", cat.choice_styles, { text: true, onChange: draw }) : null,
        l.choices.length && l.choice_style === "r" ? h("span", { class: "muted small" }, "Right answer") : null,
        l.choices.length && l.choice_style === "r" ? selectInput(l, "correct", Object.fromEntries(l.choices.map((_, k) => [k + 1, String(k + 1)]))) : null)),
        "The player picks one. Later lines set to “only after choice n” play for that answer."),
      field("This line is shown", selectInput(l, "branch", branchChoices, { onChange: () => { if (l.branch === "") l.branch = null; } }),
        "“Only after choice n” refers to the last choices shown before this line."));
  };
  draw();
  close = openWide(h("h3", {}, "Choices and branches"), body,
    h("div", { class: "row" }, h("button", { class: "primary", onclick: () => { if (!l.choices.length) delete l.choices; close(); done(); } }, "Done")));
}

/** A small dialog with a current value and buttons; each button's act() may be async. */
function settingDialog(title, current, buttons, done) {
  let close;
  document.activeElement?.blur?.();
  close = openDialog(h("h3", {}, title), h("div", { class: "row" }, current),
    h("div", { class: "row wrap" }, ...buttons.map(([label, act, cls]) => h("button", { class: cls || "", onclick: async () => {
      const ok = await act();
      if (ok !== false) { close(); done(); }
    } }, label)), h("button", { onclick: () => close() }, "Cancel")));
}

/** The line as the game shows it, with the text typed straight into its box. */
function editStage(e, i, cat, redraw) {
  const l = e.lines[i], st = stateAt(e, i);
  const chars = (l.stage || []).filter(s => s && s.code), fxs = (l.effects || []).map(effId);
  const lit = chars.length && l.speaking >= 0 && l.speaking < chars.length ? l.speaking : -1;
  const speakers = () => speakerDialog(e, i, cat, redraw);
  const choices = () => choicesDialog(l, cat, redraw);
  const text = richText(l.text, (runs) => { l.text = runs; dirty(); },
    [h("button", { class: "small", title: "Choices for the player, and branches", onmousedown: (ev) => { ev.preventDefault(); choices(); } }, "⑂ Choices")]);
  const who = h("button", { class: "sc-who-btn", title: "Who is on stage and who speaks", onclick: speakers },
    l.name || h("span", { class: "sc-who-none" }, chars.length && lit < 0 ? "(someone not shown)" : "Narration"), " ✎");
  const stage = h("div", { class: "sc-stage sc-edit" },
    st.bg ? h("img", { class: "sc-bg", src: bgUrl(st.bg), alt: "", loading: "lazy" }) : h("div", { class: "sc-bg sc-none" }),
    h("div", { class: "sc-chars n" + Math.min(chars.length, 3) }, chars.map((c, k) => {
      return charNode(c, k, l, fxs, { count: chars.length, title: `${nameOf(cat, c.code)}: click to change who is on stage`, onclick: speakers });
    })),
    fxOverlay(st.effects),
    chars.length ? null : h("button", { class: "sc-stage-add", title: "Put someone on stage", onclick: speakers }, "+ Character"),
    l.branch ? h("button", { class: "sc-badge", onclick: choices, title: "Shown only after this choice" }, `⑂ after choice ${l.branch}`) : null,
    h("div", { class: "sc-box" + (fxs.includes("frame") ? " framed" : "") + (fxs.includes("narrator") ? " narrator" : "") + (fxs.includes("hide_box") ? " hidden-box" : "") }, who, text,
      (l.choices || []).length ? h("div", { class: "sc-choices", title: "Edit the choices", onclick: choices },
        l.choices.map((c, n) => h("span", { class: "sc-choice" }, `${n + 1}. ${c.replace(/<[^<>]*>/g, "").replace(/\+/g, " ") || "…"}`))) : null));
  for (const fx of st.looks) stage.classList.add("fx-" + fx);
  return stage;
}

/** The icon buttons beside a card; lit when the line sets that thing. */
function lineIcons(e, i, cat, redraw, stage) {
  const l = e.lines[i];
  const icon = (sym, label, on, summary, act) => h("button", { class: "sc-icon" + (on ? " on" : ""), title: label + (summary ? `: ${summary}` : ""), onclick: act },
    h("span", { class: "sc-icon-sym" }, sym), h("span", { class: "sc-icon-label" }, label));
  const fxWords = effectWords(cat, l.effects);
  const bg = icon("🖼", "Background", !!l.background, l.background || "same as before", () => settingDialog("Background",
    l.background ? h("span", { class: "sc-chip" }, h("img", { src: bgUrl(l.background), alt: "" }), l.background) : h("span", { class: "muted" }, "Same as the line before"),
    [["Pick…", async () => { const v = await pickBackground(); if (!v) return false; l.background = v; dirty(); }, "primary"],
     ["Same as before", () => { l.background = null; dirty(); }]], redraw));
  const musicNow = l.music === null || l.music === undefined ? "keeps playing" : l.music === "" ? "silence" : l.music;
  const music = icon("♪", "Music", l.music !== null && l.music !== undefined, musicNow, () => settingDialog("Music",
    h("span", { class: "sc-chip" }, l.music && cat.listen ? listenButton("music", l.music) : null, musicNow),
    [["Pick…", async () => { const v = await pickSound("music"); if (!v) return false; l.music = v; dirty(); }, "primary"],
     ["Silence", () => { l.music = ""; dirty(); }], ["Keep playing", () => { l.music = null; dirty(); }]], redraw));
  const soundNow = !l.sound ? "none" : l.sound === "Stop_AVG_loop" ? "stop a looping sound" : l.sound;
  const sound = icon("🔊", "Sound", !!l.sound, soundNow, () => settingDialog("Sound",
    h("span", { class: "sc-chip" }, l.sound && l.sound !== "Stop_AVG_loop" && cat.listen ? listenButton("sounds", l.sound) : null, soundNow,
      h("span", { class: "muted small" }, " (more sounds at once: Effects → Sound)")),
    [["Pick…", async () => { const v = await pickSound("sounds"); if (!v) return false; l.sound = v; dirty(); }, "primary"],
     ["Stop a looping sound", () => { l.sound = "Stop_AVG_loop"; dirty(); }], ["None", () => { l.sound = ""; dirty(); }]], redraw));
  const fx = icon("✨", "Effects", fxWords.length, fxWords.join(", ") || "none", async () => {
    const st = stateAt(e, i);
    const v = await pickEffects(l.effects, { line: l, bg: st.bg, looks: [...st.looks], started: startedBefore(e, i) });
    if (v) { l.effects = v; dirty(); redraw(); }
  });
  const ch = icon("⑂", "Choices", (l.choices || []).length || l.branch, (l.choices || []).length ? `${l.choices.length} choices` : l.branch ? `after choice ${l.branch}` : "none",
    () => choicesDialog(l, cat, redraw));
  const play = icon("▶", "Play", false, "show this line's effects and sound", () => {
    playOn(stage, (l.effects || []).filter(x => !["night", "memory"].includes(effId(x))), cat, { speaking: l.speaking, started: startedBefore(e, i) });
    stage.querySelectorAll(".sc-chars > *").forEach((n, k) => playOn(stage, looksOf(l, k), cat, { char: k }));
    if (l.sound && l.sound !== "Stop_AVG_loop" && cat.listen) new Audio(soundUrl("sounds", l.sound)).play().catch(() => {});
  });
  return h("div", { class: "sc-icons" }, bg, music, sound, fx, ch, play);
}

function lineCard(e, i, cat, rerender) {
  const l = e.lines[i];
  const move = (d) => { const j = i + d; if (j < 0 || j >= e.lines.length) return; [e.lines[i], e.lines[j]] = [e.lines[j], e.lines[i]]; dirty(); rerender(); };
  const head = h("div", { class: "sc-line-head" }, h("b", {}, `Line ${i + 1}`),
    l.fixed_chars !== undefined ? h("span", { class: "pill warn", title: "Who is on this line is written in a way the editor doesn't show (a name with no picture, or a typo). It's kept as written unless you change who is on stage or speaking." }, "kept as the game wrote it") : null,
    h("div", { class: "row" },
      h("button", { class: "small", title: "Move up", onclick: () => move(-1) }, "↑"),
      h("button", { class: "small", title: "Move down", onclick: () => move(1) }, "↓"),
      h("button", { class: "small", title: "Copy this line below", onclick: () => { e.lines.splice(i + 1, 0, JSON.parse(JSON.stringify(l))); dirty(); rerender(); } }, "Duplicate"),
      h("button", { class: "small danger", title: "Delete this line", onclick: () => { if (e.lines.length > 1) { e.lines.splice(i, 1); dirty(); rerender(); } else toast("A scene needs at least one line"); } }, "✕")));
  if (l.locked !== undefined) {
    return h("div", { class: "sc-line sc-locked" }, head,
      h("p", { class: "muted small" }, "The game wrote this line in a way the editor can't read (it has no cues, likely a stray line break). It's kept as it is."),
      h("pre", {}, l.locked));
  }
  l.stage ||= []; l.effects ||= []; l.text ||= [];
  const redraw = () => { dirty(); rerender(); };
  const stage = editStage(e, i, cat, redraw);
  return h("div", { class: "sc-line" }, head,
    h("div", { class: "sc-line-body" }, stage, lineIcons(e, i, cat, redraw, stage)),
    l.original ? h("div", { class: "muted small sc-orig-line" }, "The game's text: ", h("span", { class: "sc-orig" }, l.original)) : null);
}

window.sceneEditor = sceneEditor;
