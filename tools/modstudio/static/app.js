/* Mod Studio front end: shell, shared widgets, and the T-Doll / Coalition / enemy / team editors.
   map.js adds the map editor, skills.js the skill editor. Talks to studio.py (/api/...). */
"use strict";

const $ = (sel, el = document) => el.querySelector(sel);
const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false)
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  return el;
};

async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch("/api/" + path, opt);
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || r.statusText);
  if (body !== undefined && path !== "build-state") refreshBuildState();
  return data;
}

/** Saved changes newer than the last build: the note under Build mods says the game doesn't have them yet. */
async function refreshBuildState() {
  clearTimeout(refreshBuildState._t);
  refreshBuildState._t = setTimeout(async () => {
    const note = $("#build-stale");
    if (!note) return;
    try { note.classList.toggle("hidden", !(await api("build-state")).stale); } catch (e) { /* the studio still works without it */ }
  }, 300);
}

function toast(msg, ms = 3500) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), ms);
}

const S = { meta: null, L: null, mod: null, summary: null, ent: null, catalogs: {}, names: {}, dirty: false };

const KINDS = {
  unit: { label: "T-Dolls", catalog: "gun", one: "T-Doll" },
  equip: { label: "Exclusive equipment", catalog: "equip", one: "equipment item" },
  fairy: { label: "Fairies", catalog: "fairy", one: "fairy" },
  hoc: { label: "HOCs (Heavy Ordnance Corps)", catalog: "hoc", one: "HOC" },
  sangvis: { label: "Coalition units", catalog: "sangvis", one: "Coalition unit" },
  enemy: { label: "Enemies", catalog: "enemy", one: "enemy" },
  team: { label: "Enemy teams", catalog: "team", one: "enemy team" },
  map: { label: "Maps", catalog: "mission", one: "map" },
  skill: { label: "Skills", catalog: "skill", one: "skill" },
  story: { label: "Story", one: "story scene" },
  event: { label: "Event listings", one: "event" },
  text: { label: "Game text (names, descriptions)", one: "text" },
  config: { label: "Game screen settings", one: "setting" },
  ally: { label: "Allied forces", catalog: "ally_team", one: "allied force" },
  building: { label: "Buildings", catalog: "building", one: "building" },
  environment: { label: "Battle environment", catalog: "env_skill", one: "environment skill" },
  assets: { label: "Pictures and music", one: "picture or track" },
  row: { label: "Other game data (advanced)", one: "entry" },
};
const NAME_TABLE = { skill: "skill", enemy: "enemy_character_type", team: "enemy_team", gun: "gun", sangvis: "sangvis", mission: "mission" };
const dirty = () => { S.dirty = true; };

/** Inner workings (guard.py): without Advanced editing, el's controls are disabled, with a note saying why
    (`why` "" = not locked; quiet: no note). Controls added later (lists drawn after a lookup) are disabled too. */
function lockIf(el, why, opts = {}) {
  if (!why || S.advanced || !el) return el;
  el.classList.add("locked");
  const off = () => el.querySelectorAll("input, select, textarea, button").forEach(x => { if (!x.closest(".keep") && !x.disabled) x.disabled = true; });
  if (!opts.quiet) el.prepend(h("div", { class: "lock-note" }, `Locked: ${why} Turn on Advanced editing to change it.`));
  off();
  new MutationObserver(off).observe(el, { childList: true, subtree: true });
  return el;
}
const num = (v) => (v === "" || v === null || v === undefined || isNaN(+v)) ? 0 : +v;

// ------------------------------------------------------------------ data helpers

async function catalog(kind) {
  // the promise is kept, so calls made while it loads share one request
  if (!S.catalogs[kind]) {
    S.catalogs[kind] = kind.startsWith("models_") ? api("models/" + kind.slice(7)) : api("catalog/" + kind);
    S.catalogs[kind].catch(() => { delete S.catalogs[kind]; });
  }
  return S.catalogs[kind];
}

async function lookupNames(kind, ids) {
  const table = NAME_TABLE[kind] || kind;
  const cache = (S.names[table] ||= {});
  const need = [...new Set(ids.map(String))].filter(i => i && i !== "0" && !(i in cache));
  if (need.length) Object.assign(cache, await api(`names?table=${table}&ids=${need.join(",")}`));
  return cache;
}

// ------------------------------------------------------------------ widgets

/** A labelled control with an optional help line. */
function field(label, control, help) {
  return h("div", { class: "field" }, h("label", {}, label), control, help ? h("div", { class: "doc" }, help) : null);
}

function numberInput(obj, key, opts = {}) {
  const el = h("input", { type: "number", step: opts.step || "1", min: opts.min, max: opts.max });
  el.value = obj[key] ?? "";
  el.addEventListener("input", () => { obj[key] = el.value === "" ? 0 : (opts.step === "any" ? parseFloat(el.value) : parseInt(el.value, 10)); dirty(); opts.onChange && opts.onChange(); });
  return el;
}

function textInput(obj, key, opts = {}) {
  const el = opts.area ? h("textarea", { rows: opts.rows || 3, placeholder: opts.placeholder || "" }) : h("input", { type: "text", placeholder: opts.placeholder || "" });
  el.value = obj[key] ?? "";
  el.addEventListener("input", () => { obj[key] = el.value; dirty(); opts.onChange && opts.onChange(); });
  return el;
}

function selectInput(obj, key, choices, opts = {}) {
  // values that mean the same thing (two "Always") are offered once, as the one in use if it is one of them
  const cur = String(obj[key] ?? ""), all = Object.entries(choices), seen = new Set();
  const el = h("select", {}, all.filter(([v, label]) => !(v !== cur && all.some(([v2, l2]) => v2 === cur && l2 === label)))
    .filter(([, label]) => !seen.has(label) && seen.add(label)).map(([v, label]) => h("option", { value: v }, label)));
  el.value = String(obj[key] ?? "");
  if (el.value !== String(obj[key] ?? "") && obj[key] !== undefined) { el.append(h("option", { value: obj[key] }, opts.other ? opts.other(obj[key]) : `${obj[key]} (kept as it is)`)); el.value = String(obj[key]); }
  el.addEventListener("change", () => { const v = el.value; obj[key] = /^-?\d+$/.test(v) && !opts.text ? parseInt(v, 10) : v; dirty(); opts.onChange && opts.onChange(); });
  return el;
}

function checkbox(obj, key, label, opts = {}) {
  const el = h("input", { type: "checkbox" });
  el.checked = !!obj[key];
  el.addEventListener("change", () => { obj[key] = el.checked; dirty(); opts.onChange && opts.onChange(); });
  return h("label", { class: "check" }, el, " " + label);
}

function card(title, ...kids) {
  return h("div", { class: "card" }, title ? h("h3", {}, title) : null, ...kids);
}

/** What a skill (group) does, from the skill list; "" when unknown. */
async function skillDesc(id) {
  const list = await catalog("skill");
  S.skillIndex ||= Object.fromEntries(list.map(r => [String(r.id), r]));
  return (S.skillIndex[String(id)] || {}).desc || "";
}

/** One skill slot: shows the skill's name and what it does, pick / open / clear. */
function skillSlot(obj, key, label, help) {
  const name = h("span", { class: "ref" });
  const about = h("div", { class: "doc" });
  const show = async () => {
    const id = obj[key];
    about.textContent = "";
    if (!id) { name.textContent = "none"; return; }
    const n = await lookupNames("skill", [id]);
    name.textContent = `${n[id] || "(unnamed)"} · ${id}`;
    about.textContent = await skillDesc(id);
  };
  show();
  return field(label, h("div", {}, h("div", { class: "row" }, name,
    h("button", { class: "small", onclick: async () => { const id = await pickDialog("skill", `Pick ${label.toLowerCase()}`); if (id !== null) { obj[key] = Number(id); dirty(); show(); } } }, "Pick…"),
    h("button", { class: "small", title: "Open this skill in the skill editor", onclick: () => obj[key] && openEntity("skill", obj[key], { from: true }) }, "Open"),
    h("button", { class: "small", onclick: () => { obj[key] = 0; dirty(); show(); } }, "Clear")), about), help);
}

/** A list of skills (passives). */
function skillList(obj, key, label, help) {
  const box = h("div", { class: "row" });
  const render = async () => {
    const ids = obj[key] || [];
    const n = await lookupNames("skill", ids);
    const descs = await Promise.all(ids.map(skillDesc));
    const helpers = (S.ent && S.ent.helpers) || {};
    const open = (id) => h("button", { class: "small", title: "Open this skill in the skill editor", onclick: () => openEntity("skill", id, { from: true }) }, "Open");
    box.replaceChildren(...ids.map((id, i) => helpers[id] && !S.advanced
      ? h("span", { class: "pill", title: `Part of the unit's inner workings: ${helpers[id]} Turn on Advanced editing to remove it.` }, `${n[id] || "(unnamed)"} · ${id} · inner workings `, open(id))
      : h("span", { class: "pill", title: descs[i] }, `${n[id] || "(unnamed)"} · ${id} `, open(id),
        h("button", { class: "small", title: "Remove", onclick: () => { obj[key].splice(i, 1); dirty(); render(); } }, "✕"))),
      h("button", { class: "small", onclick: async () => { const id = await pickDialog("skill", `Add to ${label.toLowerCase()}`); if (id !== null) { (obj[key] ||= []).push(Number(id)); dirty(); render(); } } }, "+ Add"));
  };
  render();
  return field(label, box, help);
}

/** Model / art: one code shared by every unit drawn with it. */
function modelSlot(obj, kind) {
  const own = kind === "gun" && /^Mod\d+$/.test(obj.model || "");
  const name = h("span", { class: "ref" }, own ? "own pictures" : obj.model ? "…" : "none");
  const show = async () => {     // named after a unit that uses it, not its file code
    if (own || !obj.model) return;
    const r = (await catalog("models_" + kind)).find(x => x.id === obj.model);
    name.textContent = r ? `${r.name}'s art` : obj.model;
  };
  show();
  return field("Model / art", h("div", { class: "row" }, name,
    h("button", { class: "small", onclick: async () => { const code = await pickDialog("models_" + kind, "Pick a model (art, animations and voice come with it)"); if (code !== null) { obj.model = code; show(); dirty(); if (kind === "gun") renderEditor(); } } }, "Pick…")),
    kind === "gun" ? "Uses the art of an existing T-Doll. To give it pictures of its own, see Own pictures at the bottom."
                   : "Uses the art of an existing unit.");
}

const readAsDataURL = (file) => new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = fail; r.readAsDataURL(file); });

/** A T-Doll's own pictures: templates come from its model, uploads are converted on the server (art.py). */
function artCard(e) {
  const box = h("div", { class: "art-slots" }, h("p", { class: "muted small" }, "Loading…"));
  let look = 0;
  const render = async () => {
    if (!S.mod) { box.replaceChildren(h("p", { class: "muted small" }, "Pick a mod first.")); return; }
    let a;
    try { a = await api(`art?mod=${encodeURIComponent(S.mod)}&id=${e.id}&model=${encodeURIComponent(e.model || "")}&skin=${look}`); }
    catch (err) { box.replaceChildren(h("p", { class: "muted small" }, err.message)); return; }
    if (!a.slots.length) { box.replaceChildren(h("p", { class: "muted small" }, `The pictures of ${a.from || "this model"} aren't on this computer, so there is nothing to start from. Pick another model.`)); return; }
    const t = Date.now(), q = `mod=${encodeURIComponent(S.mod)}&code=${encodeURIComponent(a.code)}`;
    const send = async (slot, file) => {
      if (!file) return;
      toast("Converting the picture…", 20000);
      try {
        const res = await api(`mod/${encodeURIComponent(S.mod)}/art-upload`, { id: e.id, model: e.model, slot, skin: a.skin, data: await readAsDataURL(file) });
        if (e.model !== res.code) { e.model = res.code; dirty(); toast("Picture added. Save the T-Doll to use its own pictures.", 6000); renderEditor(); return; }
        toast("Picture added");
      } catch (err) { toast(err.message, 9000); }
      render();
    };
    const rows = a.slots.map(s => {
      const file = h("input", { type: "file", accept: "image/*", class: "hidden", onchange: () => send(s.slot, file.files[0]) });
      const sheet = ["chibi", "dorm"].includes(s.slot);
      const portrait = a.slots.some(x => x.slot === "portrait" && x.uploaded);
      const instead = portrait && s.slot === "damaged" ? "uses the portrait" : portrait && s.slot === "card" ? "made from the portrait" : "the model's own";
      const thumb = s.uploaded ? h("img", { src: `/api/art-image?${q}&slot=${s.slot}&t=${t}`, alt: s.label })
                               : h("span", { class: "muted small" }, instead);
      return h("div", { class: "art-slot" },
        h("div", { class: "art-thumb" }, thumb),
        h("div", { class: "art-text" }, h("b", {}, s.label), h("div", { class: "doc" }, `${s.help} Size: ${s.size[0]} × ${s.size[1]}.`),
          h("div", { class: "row" },
            h("button", { class: "small", title: `${a.from}'s own picture, to paint over`, onclick: () => { location.href = `/api/art-template?from=${encodeURIComponent(a.template)}&slot=${s.slot}`; } }, "Download template"),
            h("button", { class: "small", onclick: () => file.click() }, sheet ? "Upload painted template…" : s.uploaded ? "Replace…" : "Upload…"),
            s.uploaded ? h("button", { class: "small", onclick: async () => { await api(`mod/${encodeURIComponent(S.mod)}/art-remove`, { id: e.id, model: a.code, slot: s.slot }); render(); } }, "Remove") : null),
          file));
    });
    const chibi = a.slots.find(s => s.slot === "chibi" && s.uploaded)
      ? h("div", { class: "art-slot" }, h("div", { class: "art-thumb" }, h("img", { src: `/api/art-image?${q}&slot=chibi_preview&t=${t}`, alt: "Battle chibi" })),
          h("div", { class: "art-text" }, h("b", {}, "Battle chibi preview"), h("div", { class: "doc" }, "A still of the chibi drawn with your sheet. Parts that look cut or shifted are painted outside their place on the template.")))
      : null;
    const state = !a.custom ? h("p", { class: "muted small" }, `Starts from ${a.from}. Portraits: upload any picture; it is converted to the game's format (plain background removed, sized and placed like ${a.from}'s). Chibi sheets: paint over the template.`)
      : !a.in_use ? h("p", { class: "pill warn" }, "Not used yet: save the T-Doll to switch it to these pictures.")
      : h("p", { class: "muted small" }, `Own pictures, built on ${a.from}'s poses and animations. They reach the game when you build mods.`);
    const useModel = (res, saved) => {
      const model = res.custom ? res.code : res.from;
      if (e.model !== model) { e.model = model; dirty(); toast(saved, 6000); renderEditor(); } else render();
    };
    const reset = a.custom && a.slots.some(s => s.uploaded) ? h("button", { class: "small danger", onclick: async () => {
      if (!(await confirmDialog(a.base ? "Remove all of this T-Doll's own pictures? It keeps the default look picked above."
                                       : "Remove all of this T-Doll's own pictures? It goes back to its model's art."))) return;
      const res = await api(`mod/${encodeURIComponent(S.mod)}/art-remove`, { id: e.id, model: a.code, slot: "all" });
      useModel(res, "Pictures removed. Save the T-Doll.");
    } }, a.base ? "Remove all my pictures" : "Remove all and use the model's art") : null;
    const base = a.bases.length > 1 ? h("div", { class: "field" }, h("label", {}, "Default look"),
      h("select", { onchange: async ev => {
        const v = Number(ev.target.value);
        if (a.slots.some(s => s.uploaded) && !(await confirmDialog("Your pictures were made for the current look and will be removed. Change the default look?"))) { render(); return; }
        try {
          const res = await api(`mod/${encodeURIComponent(S.mod)}/art-base`, { id: e.id, model: e.model, base: v });
          useModel(res, "Default look changed. Save the T-Doll to use it.");
        } catch (err) { toast(err.message, 9000); render(); }
      } }, a.bases.map(l => h("option", { value: l.skin, selected: l.skin === a.base ? "" : null },
                                   l.skin ? l.name : `${a.from}'s own look`))),
      h("div", { class: "doc" }, "Pick a skin to make it this T-Doll's normal look, for example a skin that belongs to another doll. "
        + "The skin's portraits, chibi and Live2D are used. The T-Doll then has no other skins.")) : null;
    look = a.skin;
    const pick = a.looks.length > 1 ? h("div", { class: "field" }, h("label", {}, "Which look these pictures replace"),
      h("select", { onchange: async ev => {
        look = Number(ev.target.value);
        if (a.custom) {
          try { await api(`mod/${encodeURIComponent(S.mod)}/art-look`, { id: e.id, model: a.code, skin: look }); toast("Look changed"); }
          catch (err) { toast(err.message, 9000); }
        }
        render();
      } }, a.looks.map(l => h("option", { value: l.skin, selected: l.skin === a.skin ? "" : null }, l.name))),
      h("div", { class: "doc" }, "Your pictures replace this look only. The doll's other looks keep their own art.")) : null;
    box.replaceChildren(state, base, pick, ...rows, chibi, reset);
  };
  render();
  return card("Own pictures", box);
}

// ------------------------------------------------------------------ game options

async function openAllMods() {
  if (S.dirty && !(await confirmDialog("Discard unsaved changes?"))) return;
  S.ent = null; S.dirty = false;
  renderSide();
  const list = await api("mods");
  $("#editor").replaceChildren(h("h2", {}, "Turn mods on or off"),
    h("p", { class: "muted" }, "Each mod is separate, so people can use any mix of them. After changing these, press Build mods and restart the server: the game downloads the new data at the next login."),
    h("p", { class: "muted" }, "To add a mod someone shared with you, use Add a mod on the launcher's Tools tab. To share one of yours, pick it and press Export to share."),
    card("", list.map(m => {
      const on = h("input", { type: "checkbox" });
      on.checked = m.enabled !== false;
      on.addEventListener("change", async () => {
        await api(`mod/${m.dir}/settings`, { enabled: on.checked });
        toast(`${m.name} is ${on.checked ? "on" : "off"}. Press Build mods when you're done.`);
        loadMods(S.mod);
      });
      return h("div", { class: "field" }, h("label", { class: "check" }, on, " " + m.name), m.description || m._comment ? h("div", { class: "doc" }, m.description || m._comment) : null);
    })));
}

// ------------------------------------------------------------------ event listings, game text, story files

function eventEditor(e) {
  const banner = h("span", { class: "ref" }, e.image || "none");
  const mapName = h("span", { class: "ref" }, e.first_map || "none");
  const showMap = async () => {
    if (!e.first_map) return;
    const m = (await catalog("mission")).find(r => String(r.id) === String(e.first_map));
    mapName.textContent = m ? `${m.name} · ${m.id} · campaign ${m.campaign}` : e.first_map;
  };
  showMap();
  return card("",
    h("p", { class: "muted small" }, "Lists an event's maps in the campaign menu, and can put it on the home screen. For maps in event campaigns (negative numbers), such as ones the game carries but doesn't list. Maps made here already appear in their mod's own chapter."),
    h("div", { class: "fields" },
      field("Event name", textInput(e, "name"), "Shown in the campaign menu."),
      field("Short name in the list", textInput(e, "list_name", { placeholder: "same as the event name" })),
      field("Description", textInput(e, "description", { area: true })),
      field("First map", h("div", { class: "row" }, mapName, h("button", { class: "small", onclick: async () => { const id = await pickDialog("mission", "Pick the event's first map"); if (id !== null) { e.first_map = Number(id); dirty(); showMap(); } } }, "Pick…"))),
      field("Banner picture", h("div", { class: "row" }, banner, h("button", { class: "small", onclick: async () => { const id = await pickDialog("event_image", "Pick a picture"); if (id !== null) { e.image = id; banner.textContent = id; dirty(); } } }, "Pick…")),
        "New pictures can't be added yet, so this uses one the game has."),
      field("Group in the list", textInput(e, "group"), "Events with the same group are listed together, four to a page."),
      field("Group number", numberInput(e, "group_number", { min: 0 })),
      field("Place in the list", numberInput(e, "order", { min: 0 }), "Lower comes first."),
      field("", checkbox(e, "on_home", "Show on the home screen's banner bar")),
      field("", checkbox(e, "open_first_map", "Open the first map for the player"))));
}

function textEditor(e) {
  const list = h("tbody", {});
  const render = () => list.replaceChildren(...e.rows.map((r, i) => {
    const value = h("textarea", { rows: 2 });
    value.value = r.value;
    value.addEventListener("input", () => { r.value = value.value; dirty(); });
    return h("tr", {}, h("td", { class: "story-original" }, r.original || h("span", { class: "muted" }, "new text")), h("td", {}, value),
      h("td", {}, h("button", { class: "small", onclick: () => { e.rows.splice(i, 1); dirty(); render(); } }, "✕")));
  }));
  const search = h("input", { type: "search", placeholder: "Search the game's text, e.g. a doll's name…" });
  const found = h("div", { class: "pick-list" });
  search.addEventListener("input", async () => {
    const hits = search.value.trim().length < 2 ? [] : await api("text-search?q=" + encodeURIComponent(search.value.trim()));
    found.replaceChildren(...hits.map(t => h("button", { onclick: () => {
      if (!e.rows.some(r => r.key === t.key)) { e.rows.push({ key: t.key, original: t.text, value: t.text }); dirty(); render(); }
    } }, h("span", {}, t.text.slice(0, 120)))));
  });
  render();
  return h("div", {}, card("Change some of the game's text", search, found),
    card("", h("table", { class: "story" }, h("thead", {}, h("tr", {}, h("th", {}, "The game's text"), h("th", {}, "This mod's text"), h("th", {}, ""))), list)));
}

// Lines of the game's own screen settings (its config files): turning on an entry the game hides, and the like
const CONFIG_MODES = { on: "Switch on a hidden entry", off: "Switch off an entry", change: "Change a line" };
const configMode = (r) => r.to && r.from === "//" + r.to ? "on" : r.from && r.to === "//" + r.from ? "off" : "change";

function configEditor(e) {
  const list = h("div");
  const draw = () => list.replaceChildren(...e.rows.map((r, i) => {
    const mode = { v: configMode(r) };
    const line = h("input", { type: "text", class: "wide", placeholder: "The line as the game has it" });
    line.value = mode.v === "on" ? r.to : r.from;
    const to = h("input", { type: "text", class: "wide", placeholder: "The new line" });
    to.value = r.to;
    const write = () => {
      if (mode.v === "on") { r.to = line.value.replace(/^\/\//, ""); r.from = "//" + r.to; }
      else if (mode.v === "off") { r.from = line.value; r.to = "//" + line.value; }
      else { r.from = line.value; r.to = to.value; }
      dirty();
    };
    line.addEventListener("input", write);
    to.addEventListener("input", write);
    const file = h("input", { type: "text", placeholder: "e.g. opspanel/campion-74.txt" });
    file.value = r.file;
    file.addEventListener("input", () => { r.file = file.value; dirty(); });
    return h("div", { class: "mech" },
      h("div", { class: "row wrap" }, selectInput(mode, "v", CONFIG_MODES, { text: true, onChange: () => { write(); draw(); } }),
        h("span", { class: "muted small" }, "in the file"), file,
        h("button", { class: "small danger", title: "Remove", onclick: () => { e.rows.splice(i, 1); dirty(); draw(); } }, "✕")),
      field(mode.v === "on" ? "Entry (without the // the game puts before it)" : "Line", line),
      mode.v === "change" ? field("Becomes", to) : null);
  }), e.rows.length ? "" : h("p", { class: "muted small" }, "None."));
  draw();
  return card("Game screen settings",
    h("p", { class: "muted small" }, "The game keeps some screens and buttons in its own settings files, and hides some by putting // before them. ",
      "Each change here edits one whole line; Build mods says if the line isn't found."),
    list,
    h("button", { class: "small", onclick: () => { e.rows.push({ file: "", from: "", to: "" }); dirty(); draw(); } }, "+ Change"));
}

async function newStoryDialog() {
  const input = h("input", { type: "file", accept: ".txt", multiple: true });
  let close;
  input.addEventListener("change", async () => {
    try {
      const files = await Promise.all([...input.files].map(async f => ({ name: f.name, text: await f.text() })));
      const res = await api(`mod/${S.mod}/story-import`, { files });
      close();
      S.summary = await api("mod/" + S.mod);
      renderSide();
      const issues = Object.entries(res.problems);
      const added = res.scenes || [];
      openDialog(h("h3", {}, `Added ${res.count} story file(s)`),
        issues.length ? h("ul", { class: "problems" }, issues.flatMap(([n, ps]) => ps.map(p => h("li", {}, `${n}: ${p}`)))) : h("p", {}, "No problems found."),
        added.length ? h("p", {}, "New scenes (open one to choose the map it plays on): ",
          ...added.map(s => h("button", { class: "small", onclick: () => { $("#dialog").classList.add("hidden"); openEntity("story", s.id); } }, s.title))) : null,
        h("div", { class: "row" }, h("button", { onclick: () => $("#dialog").classList.add("hidden") }, "Close")));
    } catch (err) { toast(err.message, 8000); }
  });
  close = openDialog(h("h3", {}, "Add a story scene"),
    h("p", { class: "muted" }, "Write a new scene for this mod's maps, or change (or translate) one of the game's own."),
    h("div", { class: "row" }, h("button", { class: "primary", onclick: async () => {
      close();
      showEditor(await api("newdesign/story"));
    } }, "Write a new scene"),
    h("button", { onclick: async () => {
      close();
      const name = await pickDialog("story", "Pick one of the game's story scenes");
      if (name !== null) showEditor(await api(`newdesign/story?from=${encodeURIComponent(name)}`));
    } }, "Change one of the game's scenes…")),
    field("Or add story files you already have", input, "Any name. A file named like one of the game's, such as -14-1-1.txt, replaces it (for example a translation); any other becomes a new scene of this mod."),
    h("div", { class: "row" }, h("button", { onclick: () => close() }, "Cancel")));
}

async function copyFromCnDialog() {
  const tables = Object.keys(S.meta.tables).sort();
  const sel = h("select", {}, tables.map(t => h("option", { value: t }, t)));
  sel.value = "mission";
  const ids = h("input", { type: "text", placeholder: "ids, separated by commas" });
  let close;
  close = openDialog(h("h3", {}, "Copy rows from the Chinese client (advanced)"),
    h("p", { class: "muted" }, "Some content is only in the Chinese client's tables, though this client still has its art and story. This copies whole rows into the mod; check them afterwards."),
    h("div", { class: "row" }, sel, ids),
    h("div", { class: "row" }, h("button", { class: "primary", onclick: async () => {
      try {
        const res = await api(`mod/${S.mod}/copy-cn`, { table: sel.value, ids: ids.value.split(",") });
        close();
        S.summary = await api("mod/" + S.mod);
        renderSide();
        toast(`Copied ${res.copied.length} row(s)` + (res.missing.length ? `; not found: ${res.missing.join(", ")}` : ""), 8000);
      } catch (err) { toast(err.message, 8000); }
    } }, "Copy"), h("button", { onclick: () => close() }, "Cancel")));
}

// ------------------------------------------------------------------ dialogs

function openDialog(...content) {
  content = content.filter(x => x !== null && x !== undefined && x !== false);
  const d = $("#dialog"), body = $("#dialog-body");
  if (!d.classList.contains("hidden")) {
    // one open already (a picker from inside a dialog): stack another over it
    const top = h("div", { class: "dialog stacked" }, h("div", { class: "dialog-box" }, h("div", { class: "dialog-body" }, ...content)));
    document.body.append(top);
    return () => top.remove();
  }
  body.replaceChildren(...content);
  d.classList.remove("hidden");
  return () => d.classList.add("hidden");
}

function pickDialog(kind, title, opts = {}) {
  return new Promise(async (resolve) => {
    const list = opts.list || await catalog(kind);
    const search = h("input", { type: "search", placeholder: "Search by name, description, id or code…" });
    const box = h("div", { class: "pick-list" });
    let close;
    const done = (v) => { close(); resolve(v); };
    const render = () => {
      const q = search.value.trim().toLowerCase();
      const hits = list.filter(r => !q || String(r.id).toLowerCase().includes(q) || (r.name || "").toLowerCase().includes(q)
                                         || (r.code || "").toLowerCase().includes(q) || (r.desc || "").toLowerCase().includes(q)).slice(0, 300);
      box.replaceChildren(...hits.map(r => h("button", { class: r.desc ? "has-desc" : "", onclick: () => done(r.id) },
        h("span", { class: "id" }, r.id), h("span", {}, r.name || r.code || ""), h("span", { class: "sub" }, subLabel(kind, r)),
        r.desc ? h("span", { class: "desc" }, r.desc) : null)));
      if (!hits.length) box.append(h("div", { class: "empty" }, "Nothing found"));
    };
    search.addEventListener("input", render);
    close = openDialog(h("h3", {}, title), search, box, h("div", { class: "row" }, h("button", { onclick: () => done(null) }, "Cancel")));
    render();
    search.focus();
  });
}

function subLabel(kind, r) {
  const T = { 1: "HG", 2: "SMG", 3: "RF", 4: "AR", 5: "MG", 6: "SG" };
  if (kind === "gun") return `${T[r.type] || r.type} ${r.rank}★ · ${r.code}`;
  if (kind === "sangvis" || kind === "enemy") return r.code;
  if (kind === "team") return `${r.members} enemies`;
  if (kind === "mission") return `${r.campaign}-${r.sub}` + (r.kind == 3 ? " night" : r.kind == 1 ? " emergency" : "");
  if (kind === "skill") return r.code;
  if (kind === "equip") return `${r.rank}★ · ${r.code}`;
  if (kind === "fairy" || kind === "hoc") return r.desc || r.code;
  if (kind.startsWith("models_")) return r.code;
  return "";
}

function confirmDialog(msg) {
  return new Promise(resolve => {
    let close;
    const done = v => { close(); resolve(v); };
    close = openDialog(h("p", {}, msg), h("div", { class: "row" },
      h("button", { class: "primary", onclick: () => done(true) }, "OK"), h("button", { onclick: () => done(false) }, "Cancel")));
  });
}

async function newEntityDialog(kind) {
  if (!S.mod) return toast("Create or pick a mod first");
  if (kind === "row") return newRowDialog();
  if (kind === "assets") return openAssets();
  if (kind === "story") return newStoryDialog();
  if (kind === "event") return showEditor(await api("newdesign/event"));
  if (kind === "text") return showEditor(await api(`design/text/all?mod=${S.mod}`));
  if (kind === "config") return showEditor(await api(`design/config/all?mod=${S.mod}`));
  const k = KINDS[kind];
  let close;
  const go = async (from, extra = "") => {
    close();
    const d = await api(`newdesign/${kind}?` + (from !== null && from !== undefined ? `from=${from}` : "") + extra);
    showEditor(d);
  };
  const fromTemplate = h("button", { class: "primary", onclick: async () => { const id = await pickDialog(k.catalog, `Copy which ${k.one}?`); if (id !== null) go(id); } }, `Copy an existing ${k.one}…`);
  const original = ["unit", "equip", "fairy", "hoc", "sangvis", "enemy", "team", "map", "skill", "ally", "building", "environment"].includes(kind)
    ? h("div", { class: "row" }, h("button", { onclick: async () => {
        const id = await pickDialog(k.catalog, `Change which ${k.one}?`);
        if (id !== null) { close(); openEntity(kind, id); }
      } }, `Change a game ${k.one}…`),
      h("span", { class: "muted small" }, "Rebalance: your changes replace it everywhere in the game while this mod is on."))
    : null;
  let scratch;
  if (kind === "unit") {
    scratch = h("div", { class: "row" }, h("span", { class: "muted" }, "New from scratch:"),
      ...Object.entries(S.L.gun_types).map(([t, label]) => h("button", { onclick: () => go(null, `&type=${t}`) }, label)));
  } else if (kind === "equip") {
    scratch = h("div", { class: "row" }, h("span", { class: "muted" }, "New from scratch:"),
      ...[[18, "Special accessory"], [19, "Special ammo"], [20, "Special doll gear"]].map(([t, label]) => h("button", { onclick: () => go(null, `&type=${t}`) }, label)));
  } else if (kind === "fairy") {
    scratch = h("div", { class: "row" }, h("span", { class: "muted" }, "New from scratch:"),
      ...[[1, "Battle fairy"], [2, "Strategy fairy (map skill)"]].map(([t, label]) => h("button", { onclick: () => go(null, `&type=${t}`) }, label)));
  } else if (kind === "hoc") {
    scratch = h("div", { class: "row" }, h("span", { class: "muted" }, "New from scratch:"),
      ...Object.entries(S.L.hoc_types).map(([t, label]) => h("button", { onclick: () => go(null, `&type=${t}`) }, label)));
  } else if (kind === "skill") {
    scratch = h("div", { class: "presets" }, ...S.L.skill_presets.map(p => h("button", { class: "preset", onclick: () => go(p.id || null) },
      h("strong", {}, p.name), h("span", { class: "muted small" }, p.about))));
  } else {
    scratch = h("button", { onclick: () => go(null) }, "Start from scratch");
  }
  close = openDialog(h("h3", {}, `New ${k.one}`),
    h("p", { class: "muted" }, kind === "skill" ? "Start from a common kind of skill, or copy any skill in the game and change it." :
      "Copy an existing one (then change what you like), or start from scratch."),
    h("div", { class: "row" }, fromTemplate), scratch, original, h("div", { class: "row" }, h("button", { onclick: () => close() }, "Cancel")));
}

function newRowDialog() {
  const tables = Object.keys(S.meta.tables).sort();
  const sel = h("select", {}, tables.map(t => h("option", { value: t }, t)));
  sel.value = "battle_buff";
  const key = h("input", { type: "text", placeholder: "copy this key (optional)" });
  let close;
  close = openDialog(h("h3", {}, "New row in any table (advanced)"),
    h("p", { class: "muted" }, "Raw table rows for things without their own editor. Each field has a short note."),
    h("div", { class: "row" }, sel, key),
    S.cnData ? h("div", { class: "row" }, h("button", { onclick: () => { close(); copyFromCnDialog(); } }, "Copy from the Chinese client instead…")) : null,
    h("div", { class: "row" },
      h("button", { class: "primary", onclick: async () => {
        close();
        const tk = key.value.trim();
        const e = tk ? await api(`new/row?from=${encodeURIComponent(sel.value + ":" + tk)}`) : { kind: "row", table: sel.value, row: await blankRow(sel.value), copy: null };
        showEditor(e);
      } }, "Create"), h("button", { onclick: () => close() }, "Cancel")));
}

async function blankRow(table) {
  const row = {};
  for (const [f, t] of S.meta.tables[table]) row[f] = t === "string" ? "" : 0;
  row[S.meta.tables[table][0][0]] = (await api(`free/${table}`))[0];
  return row;
}

// ------------------------------------------------------------------ sidebar

async function loadMods(select) {
  const mods = await api("mods");
  const sel = $("#mod-select");
  sel.replaceChildren(h("option", { value: "" }, "— pick a mod —"), ...mods.map(m => h("option", { value: m.dir }, `${m.name}${m.enabled === false ? " (off)" : ""}`)));
  sel.value = select ?? S.mod ?? "";
  if (sel.value) await openMod(sel.value); else renderSide();
}

async function openMod(name) {
  S.mod = name || null;
  S.summary = name ? await api("mod/" + name) : null;
  renderSide();
}

function renderSide() {
  const box = $("#mod-settings"), list = $("#entity-list");
  if (!S.summary) { box.replaceChildren(h("span", { class: "muted" }, "No mod selected")); list.replaceChildren(); return; }
  const m = S.summary.meta, ch = S.summary.campaign || {};
  const save = (body) => api(`mod/${S.mod}/settings`, body).then(r => { S.summary = r; });
  const enabled = h("input", { type: "checkbox" });
  enabled.checked = m.enabled !== false;
  enabled.addEventListener("change", async () => { await save({ enabled: enabled.checked }); loadMods(S.mod); });
  const chName = h("input", { type: "text", placeholder: "Name in the Campaign tab" });
  chName.value = ch.name || m.name || "";
  chName.addEventListener("change", () => save({ campaign_name: chName.value }).then(renderSide));
  const chDesc = h("textarea", { rows: 2, placeholder: "Description (shown in the Campaign tab)" });
  chDesc.value = ch.description || "";
  chDesc.addEventListener("change", () => save({ campaign_description: chDesc.value }));
  const share = h("button", { class: "small", onclick: () => { window.location.href = `/api/mod/${encodeURIComponent(S.mod)}/export`; toast("Saved as a .zip in your downloads. Others add it with Add a mod in the launcher."); } }, "Export to share");
  box.replaceChildren(h("label", { class: "check" }, enabled, " Mod enabled"),
    field("Campaign tab entry", chName), chDesc,
    h("div", { class: "row" }, share, h("span", { class: "muted small" }, "One file to send to others")));
  list.replaceChildren();
  for (const [kind, k] of Object.entries(KINDS)) {
    const items = S.summary.entities[kind] || [];
    if (kind === "row" && !items.length && !S.advanced) continue;
    list.append(h("div", { class: "kind-head" }, k.label, h("button", { class: "small", onclick: () => newEntityDialog(kind) }, "+ New")));
    for (const it of items) {
      const active = S.ent && S.ent.kind === kind && String(entId(S.ent)) === String(it.id);
      list.append(h("button", { class: "ent" + (active ? " active" : ""), onclick: () => openEntity(kind, it.id) },
        h("span", { class: "id" }, it.show ?? it.id), it.name || ""));
    }
    if (!items.length) list.append(h("div", { class: "muted small", style: "padding:2px 8px" }, "none"));
  }
}

function entId(e) {
  if (!e) return null;
  if (e.kind === "skill") return e.group || e.id;
  if (e.kind === "row") return `${e.table}:${e.row[S.meta.tables[e.table][0][0]]}`;
  return e.id;
}

async function openEntity(kind, id, opts = {}) {
  if (kind === "assets") return openAssets(id);
  if (S.dirty && !(await confirmDialog("Discard unsaved changes?"))) return;
  const e = kind === "row" ? await api(`entity/row/${encodeURIComponent(id)}?mod=${S.mod || ""}`)
                           : await api(`design/${kind}/${encodeURIComponent(id)}?mod=${S.mod || ""}`);
  // a skill opened from a unit gets a way back to it
  e.back = opts.from && S.ent && S.ent.kind !== "skill" && S.ent.kind !== "row" && entId(S.ent)
    ? { kind: S.ent.kind, id: entId(S.ent), name: S.ent.name || entId(S.ent) } : null;
  showEditor(e);
}

// ------------------------------------------------------------------ editor frame

function showEditor(e) {
  S.ent = e;
  S.dirty = false;
  renderSide();
  renderEditor();
}

function renderEditor() {
  const e = S.ent, root = $("#editor");
  if (!e) { root.replaceChildren(h("div", { class: "empty" }, "Nothing open")); return; }
  if (e.render) { const y = window.scrollY; root.replaceChildren(e.render()); window.scrollTo(0, y); return; }   // a page of its own (mapconfig.js)
  const editors = { unit: dollEditor, equip: equipEditor, fairy: fairyEditor, hoc: hocEditor, sangvis: sangvisEditor, enemy: enemyEditor, team: teamEditor, map: window.mapEditor,
                    skill: window.skillEditor, row: rowEditor, story: window.sceneEditor, event: eventEditor, text: textEditor, config: configEditor, ally: allyEditor, building: buildingEditor, environment: envEditor };
  const y = window.scrollY;
  root.replaceChildren(editorHead(e), editors[e.kind](e));
  window.scrollTo(0, y);
}

function editorHead(e) {
  const k = KINDS[e.kind];
  const title = e.kind === "skill" ? (e.texts && e.texts.name) || "New skill" : e.kind === "row" ? entId(e)
    : (e.name || (e.in_mod || e.in_base ? `${k.one[0].toUpperCase()}${k.one.slice(1)} ${entId(e)}` : `New ${k.one}`));
  const tag = e.in_mod && e.in_base ? h("span", { class: "pill warn" }, "game original, changed by this mod")
    : e.in_mod ? h("span", { class: "pill" }, "in this mod")
    : e.in_base ? h("span", { class: "pill warn" }, "game original: saving changes it everywhere in the game (while this mod is on)")
    : h("span", { class: "pill warn" }, "not saved yet");
  return h("div", { class: "head" },
    h("div", {}, h("h2", {}, title), h("div", {}, h("span", { class: "muted small" }, `${k.one} ${entId(e) || ""} `), tag),
      h("div", { id: "problems" })),
    h("div", { class: "row" },
      e.back ? h("button", { title: "Open it again (save this skill first to keep changes)", onclick: () => openEntity(e.back.kind, e.back.id) }, `← Back to ${e.back.name}`) : null,
      e.history && e.history.saves ? h("button", { title: `Puts back what the last save (${e.history.last}) changed`, onclick: () => restoreCurrent("previous") }, "Undo last save") : null,
      e.history && e.history.original ? h("button", { title: e.kind === "unit" ? "Back to how it was before its first save here, with its skills" : "Back to how it was before its first save here", onclick: () => restoreCurrent("original") }, "Restore original") : null,
      e.in_mod ? h("button", { class: "danger", onclick: deleteCurrent }, e.in_base ? "Undo changes" : "Delete") : null,
      h("button", { class: "primary", onclick: saveCurrent }, "Save to mod")));
}

/** A save the server put back because of problems: show them; Save anyway saves regardless. */
function blockedDialog(problems) {
  return new Promise(resolve => {
    let close;
    const done = v => { close(); resolve(v); };
    close = openDialog(h("h3", {}, "Not saved: this change would break something"),
      h("ul", { class: "problems" }, problems.map(p => h("li", {}, p))),
      h("p", { class: "muted small" }, "Nothing was changed. Go back and fix it, or save anyway if you meant it (Undo last save puts it back)."),
      h("div", { class: "row" }, h("button", { class: "primary", onclick: () => done(false) }, "Go back"),
        h("button", { class: "danger", onclick: () => done(true) }, "Save anyway")));
  });
}

async function restoreCurrent(which) {
  const e = S.ent, id = e.kind === "skill" ? e.group : entId(e);
  const what = which === "original" ? (e.kind === "unit" ? "how it was before its first save here, skills included" : "how it was before its first save here")
                                    : `how it was before the last save (${e.history.last})`;
  if (S.dirty && !(await confirmDialog("Discard unsaved changes?"))) return;
  if (!(await confirmDialog(`Put this ${KINDS[e.kind].one} back to ${what}?`))) return;
  try {
    const res = await api(`mod/${S.mod}/restore`, { kind: e.kind, id, which });
    S.dirty = false; S.catalogs = {}; S.names = {}; S.skillIndex = null;
    S.summary = await api("mod/" + S.mod);
    let fresh = null;
    try { fresh = await api(`design/${e.kind}/${encodeURIComponent(id)}?mod=${S.mod}`); } catch (_) { /* restored to not existing */ }
    if (fresh) showEditor(fresh); else { S.ent = null; renderSide(); $("#editor").replaceChildren(h("div", { class: "empty" }, "Restored: it is no longer in this mod.")); }
    showProblems(res);
    toast("Restored");
  } catch (err) {
    toast("Not restored: " + err.message, 8000);
  }
}

async function saveCurrent() {
  if (!S.mod) return toast("Pick a mod first");
  const e = S.ent;
  try {
    let res, id;
    if (e.kind === "row") { res = await api(`mod/${S.mod}/save`, e); id = entId(e); }
    else {
      res = await api(`mod/${S.mod}/save-design`, { kind: e.kind, design: e });
      if (res.blocked) {
        if (!(await blockedDialog(res.problems))) return;
        res = await api(`mod/${S.mod}/save-design`, { kind: e.kind, design: e, force: true });
      }
      id = res.id;
    }
    S.dirty = false; S.catalogs = {}; S.names = {}; S.skillIndex = null;
    S.summary = await api("mod/" + S.mod);
    const fresh = e.kind === "row" ? await api(`entity/row/${encodeURIComponent(id)}?mod=${S.mod}`) : await api(`design/${e.kind}/${encodeURIComponent(id)}?mod=${S.mod}`);
    showEditor(fresh);
    showProblems(res);
    toast(res.ok ? (res.problems.length ? "Saved, with warnings" : "Saved") : "Saved, but the mod does not build");
  } catch (err) {
    toast("Not saved: " + err.message, 8000);
  }
}

function showProblems(res) {
  const box = $("#problems");
  if (box && res && res.problems && res.problems.length) box.replaceChildren(h("ul", { class: "problems" }, res.problems.map(p => h("li", {}, p))));
}

async function deleteCurrent() {
  const e = S.ent;
  if (!(await confirmDialog(e.in_base ? `Undo this mod's changes to this ${KINDS[e.kind].one}? The game's own version comes back.`
                                       : `Remove this ${KINDS[e.kind].one} from mod ${S.mod}?`))) return;
  const res = e.kind === "row" ? await api(`mod/${S.mod}/delete`, { kind: "row", id: entId(e) })
                               : await api(`mod/${S.mod}/delete-design`, { kind: e.kind, id: entId(e) });
  S.ent = null; S.dirty = false; S.catalogs = {}; S.skillIndex = null;
  S.summary = await api("mod/" + S.mod);
  renderSide();
  $("#editor").replaceChildren(h("div", { class: "empty" }, "Deleted."));
  if (res.problems && res.problems.length) toast(res.problems.join("\n"), 8000);
}

/** Stat grid with "in game" values from the server's solver. */
function statsCard(e, rows, kind, note) {
  const out = {};
  const grid = h("div", { class: "fields" });
  for (const [key, label, help, show] of rows) {
    if (show && !show()) continue;
    const got = h("span", { class: "ingame" });
    out[key] = got;
    grid.append(field(label, h("div", { class: "row" }, numberInput(e.stats, key, { onChange: () => preview() }), got), help));
  }
  let timer;
  const preview = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        const p = await api("preview/" + kind, e);
        for (const [key, el] of Object.entries(out)) {
          const v = p.stats[key];
          if (v === undefined) continue;
          const same = num(v) === num(e.stats[key]);
          el.textContent = same ? "✓" : `in game: ${v}`;
          el.className = "ingame" + (same ? " ok" : " off");
          el.title = same ? "The game will show exactly this" : "The closest value the game's formula can produce";
        }
      } catch (err) { /* incomplete input */ }
    }, 250);
  };
  preview();
  return card("Final stats", note ? h("p", { class: "muted small" }, note) : null, grid);
}

// ------------------------------------------------------------------ T-Doll

function dollEditor(e) {
  const L = S.L, wrap = h("div");
  wrap.append(card("Basics", h("div", { class: "fields" },
    field("Name", textInput(e, "name")),
    field("Weapon class", selectInput(e, "type", L.gun_types, { onChange: renderEditor })),
    field("Rarity (stars)", selectInput(e, "rarity", { 2: "2★", 3: "3★", 4: "4★", 5: "5★", 6: "6★ (special)", 7: "Collab (purple frame)" })),
    modelSlot(e, "gun"),
    field("Credits (illustrator, voice)", textInput(e, "credits")),
    field("Weapon sheet", textInput(e, "intro", { area: true }))),
    checkbox(e, "give", "Give this T-Doll to the player (level 100, 5 dummy links, skills at level 10, fully enhanced)")));

  const isSG = Number(e.type) === 6, hasMag = [5, 6].includes(Number(e.type));
  wrap.append(statsCard(e, [
    ["hp", "HP (5 dummy links)"], ["firepower", "Firepower"], ["rate", "Rate of fire"], ["accuracy", "Accuracy"],
    ["evasion", "Evasion"], ["armor", "Armor", "Only shotguns have armor.", () => isSG], ["speed", "Movement speed"],
    ["crit", "Critical rate %"], ["armor_pen", "Armor penetration"], ["magazine", "Rounds per magazine", "Machine guns and shotguns.", () => hasMag],
    ["rof_cap", "Rate-of-fire cap", "Highest rate of fire buffs can reach (usually 120; MG 1000, SG 60)."],
  ], "unit", "Level 100, fully enhanced, before affection and equipment. The game rounds its formula, so a few values may land one or two points off; the closest value is shown."));

  wrap.append(tileCard(e));
  wrap.append(equipCard(e));
  wrap.append(card("Skills",
    h("div", { class: "fields" },
      skillSlot(e.skills, "skill1", "Skill", "The skill shown on the doll (level 10)."),
      skillSlot(e.skills, "skill2", "Second skill", "Optional; normally the Neural Upgrade skill."),
      skillSlot(e.skills, "normal_attack", "Normal attack", "Usually the class's standard attack."),
      skillList(e.skills, "passive", "Passive skills", "Always active."),
      skillList(e.skills, "dynamic", "Battle-start passives", "Added at the start of each battle; can scale with the skill level.")),
    h("p", { class: "muted small" }, "Make new skills under Skills on the left, then pick them here. Or have Claude write them: ",
      h("button", { class: "small", onclick: () => claudeDialog(e) }, "Skills from Claude…"), " ",
      h("button", { class: "small", onclick: () => battleReportDialog() }, "Battle report for Claude…"))));
  wrap.append(upgradeCard(e));
  wrap.append(comboCard(e));
  wrap.append(artCard(e));
  return wrap;
}

/** Skills written by Claude from the doll guide: paste its answer, the studio makes the rows and fills the slots. */
function claudeDialog(e) {
  const text = h("textarea", { rows: 14, placeholder: "Paste Claude's whole answer here (or just the part between ```json and ```)." });
  const msg = h("div", { class: "doc" });
  let close;
  const use = async () => {
    const raw = text.value;
    const m = raw.match(/```(?:json)?\s*([\s\S]*?)```/);
    let pack;
    try { pack = JSON.parse(m ? m[1] : raw); }
    catch (err) { msg.textContent = "That isn't a skill pack Claude wrote with the guide (the part in ```json ... ``` couldn't be read). Ask Claude to send the whole pack again in one ```json block."; return; }
    try {
      const res = await api(`mod/${encodeURIComponent(S.mod)}/skill-pack`, { pack });
      // skills of an earlier import (ids from 9300001) are replaced; the doll's other passives stay
      const fill = (sk, slots) => {
        for (const [k, v] of Object.entries(slots || {})) {
          if (Array.isArray(v)) sk[k] = (sk[k] || []).filter(x => !(x >= 9300001 && x < 9400000)).concat(v);
          else sk[k] = v;
        }
      };
      fill(e.skills, res.slots);
      if (res.upgrade_slots && e.upgrade) fill(e.upgrade.skills, res.upgrade_slots);
      S.catalogs = {}; S.names = {}; S.skillIndex = null;
      dirty(); close(); renderEditor();
      toast(`Added ${res.skills.length} skills. Save the T-Doll to keep them in its slots.` +
            (res.problems && res.problems.length ? ` The check found: ${res.problems.slice(0, 3).join("; ")}` : ""), 8000);
    } catch (err) { msg.textContent = "The pack couldn't be used: " + err.message + ". Paste this message to Claude and ask it to fix the pack."; }
  };
  close = openDialog(h("h3", {}, "Skills from Claude"),
    h("ol", { class: "small" },
      h("li", {}, "Save the T-Doll first (name, class, art, stats, tiles)."),
      h("li", {}, "Download ", h("a", { href: "/claude-doll-guide.md", download: "GF-Offline doll guide for Claude.md" }, "the guide for Claude"),
        " and attach it to a new chat with Claude. It is written for Claude; you don't need to read it."),
      h("li", {}, "Copy the Starter message below, fill in the brackets and send it. Answer Claude's questions in plain words."),
      h("li", {}, "Paste Claude's whole answer here and press Use these skills, then Save the T-Doll."),
      h("li", {}, "Try the doll in a battle. If something is off, send one of the messages below.")),
    claudePrompts(),
    text, msg,
    h("div", { class: "row" }, h("button", { class: "primary", onclick: use }, "Use these skills"), h("button", { onclick: () => close() }, "Cancel")));
  text.focus();
}

// Messages to send Claude, each with a Copy button
const CLAUDE_PROMPTS = [
  ["Starter", ["I've attached the GF-Offline T-Doll skill guide. Please follow it to write the battle skills for my T-Doll.",
    "Class: [HG / SMG / RF / AR / MG / SG]. Name: [name].",
    "Skill: [the skill as you'd write it on the doll's card, with numbers: cooldown, initial cooldown, damage, duration].",
    "Other passives or effects: [anything else, or \"none\"].",
    "Neural Upgrade: [no / yes, with its second skill described].",
    "Ask me anything you need, in plain words, then send the whole skill pack."].join("\n")],
  ["Based on a game doll", "Make it work like [game doll]'s skill [skill name], but [what's different]. Here's that skill's text from the game: [paste the in-game description]."],
  ["Fix an error", "Mod Studio said: \"[paste the message]\". Please fix the pack and send all of it again."],
  ["Didn't work", "In battle, [what happened]. I wanted [what should happen]. Here's the battle report from Mod Studio: [paste it]. Please find the cause in the report and send the whole pack again."],
  ["Battle froze", "The battle [stayed on the loading screen / started but nobody moved]. Mod Studio showed these problems: \"[paste them, or none]\". battle_load.txt says: [paste the lines]. Please find the cause and send the whole pack again."],
  ["Change something", "In battle, [what happened]. I wanted [what should happen]. Please change the pack and send all of it again."],
  ["Neural Upgrade later", "The doll now has a Neural Upgrade. Add its second skill: [description]. Keep the first skill as it is and send the whole pack again."],
];

function claudePrompts() {
  const copy = async (t) => {
    try { await navigator.clipboard.writeText(t); toast("Copied. Fill in the brackets before sending."); }
    catch (err) { toast("Copying isn't allowed here; select the text and press Ctrl+C."); }
  };
  return h("details", {}, h("summary", {}, "Messages to send Claude"),
    h("p", { class: "muted small" }, "Battle report: turn on \"Save a full battle log of every fight\" once in the launcher's Battle tools and restart the game. " +
      "After a battle with the T-Doll, press Battle report for Claude… on its Skills card and paste the report with the Didn't work message. " +
      "If a battle froze: open the GF-Offline folder, then game, then battle_load.txt, and copy the lines starting with ! (or the last 30 lines)."),
    ...CLAUDE_PROMPTS.map(([name, t]) => h("div", { style: "margin: 6px 0" },
      h("button", { class: "small", onclick: () => copy(t) }, "Copy"), " ", h("b", {}, name),
      h("div", { class: "muted small" }, t.split("\n")[0]))));
}

// The newest battle log cut to this mod's rows, for Claude to check what the skills really did
async function battleReportDialog() {
  let res;
  try { res = await api(`mod/${encodeURIComponent(S.mod)}/battle-report`); }
  catch (err) { toast("The battle report couldn't be made: " + err.message, 8000); return; }
  if (res.error) {
    const shut = openDialog(h("h3", {}, "Battle report for Claude"), h("p", {}, res.error),
      h("div", { class: "row" }, h("button", { onclick: () => shut() }, "Close")));
    return;
  }
  const text = h("textarea", { rows: 18, readonly: true, style: "width:100%" });
  text.value = res.text;
  const copy = async () => {
    try { await navigator.clipboard.writeText(text.value); toast("Copied. Paste it to Claude with the \"Didn't work\" prompt."); }
    catch (err) { text.select(); toast("Press Ctrl+C to copy."); }
  };
  let close;
  close = openDialog(h("h3", {}, "Battle report for Claude"),
    h("p", {}, `What this mod's skills did in your last battle (${res.file}). Copy it and paste it to Claude with the "Didn't work" prompt from the doll guide.`),
    text,
    h("div", { class: "row" }, h("button", { class: "primary", onclick: copy }, "Copy"), h("button", { onclick: () => close() }, "Close")));
}

// Neural Upgrade: a second version of the doll (the game's row id + 20000), used once the first upgrade step is done
function upgradeCard(e) {
  const body = h("div");
  const on = h("input", { type: "checkbox" });
  on.checked = !!e.upgrade;
  const draw = () => {
    if (!e.upgrade) { body.replaceChildren(h("p", { class: "muted small" }, "None. Tick the box to add one: the doll can then be upgraded in the Neural Upgrade screen with cores and Memory Fragments, and is given fully upgraded.")); return; }
    const up = e.upgrade;
    // the editors below take a doll-like object: the class is the doll's, the rest the upgrade's own
    const view = { get type() { return e.type; }, get rarity() { return up.rarity; }, model: e.model, name: e.name, id: e.id, copy: e.copy,
                   level: 120, stats: up.stats, tile: up.tile, skills: up.skills };
    const isSG = Number(e.type) === 6, hasMag = [5, 6].includes(Number(e.type));
    body.replaceChildren(
      h("div", { class: "fields" },
        field("Rarity after the upgrade", selectInput(up, "rarity", { 4: "4★", 5: "5★", 6: "6★ (special)" })),
        field("Weapon sheet after the upgrade (empty = same)", textInput(up, "intro", { area: true }))),
      statsCard(view, [
        ["hp", "HP (5 dummy links)"], ["firepower", "Firepower"], ["rate", "Rate of fire"], ["accuracy", "Accuracy"],
        ["evasion", "Evasion"], ["armor", "Armor", "Only shotguns have armor.", () => isSG], ["speed", "Movement speed"],
        ["crit", "Critical rate %"], ["armor_pen", "Armor penetration"], ["magazine", "Rounds per magazine", "Machine guns and shotguns.", () => hasMag],
        ["rof_cap", "Rate-of-fire cap", "Usually 120; MG 1000, SG 60."],
      ], "unit", "Level 120, fully enhanced."),
      tileCard(view),
      card("Skills after the upgrade",
        h("div", { class: "fields" },
          skillSlot(up.skills, "skill1", "Skill", "Usually a stronger version of the doll's skill."),
          skillSlot(up.skills, "skill2", "Second skill", "Unlocked by the first upgrade step."),
          skillSlot(up.skills, "normal_attack", "Normal attack"),
          skillList(up.skills, "passive", "Passive skills", "Always active."),
          skillList(up.skills, "dynamic", "Battle-start passives", "Added at the start of each battle."))));
  };
  on.addEventListener("change", () => {
    const copy = (v) => JSON.parse(JSON.stringify(v));
    e.upgrade = on.checked ? {
      rarity: Math.max(4, Math.min(6, Number(e.rarity) + 1)), intro: "", stats: copy(e.stats),
      tile: copy(e.tile || { center: 13, cells: [], targets: [], buffs: [] }), skills: copy(e.skills),
    } : null;
    dirty(); draw();
  });
  draw();
  return card("Neural Upgrade", h("label", { class: "check" }, on, " This doll has a Neural Upgrade"), body);
}

// ------------------------------------------------------------------ exclusive equipment

function equipEditor(e) {
  const L = S.L, wrap = h("div");
  const slots = Object.fromEntries(L.equip_types.map(t => [t.type, `${t.name} (${L.equip_categories[t.category]})`]));
  const icon = h("span", { class: "ref" }, e.icon ? "…" : "none");
  const iconName = async () => {     // named after an item that uses it, not its file code
    const r = (await catalog("models_equip")).find(x => x.id === e.icon);
    icon.textContent = r ? `${r.name}'s icon` : (e.icon || "none");
  };
  iconName();
  wrap.append(card("Basics", h("div", { class: "fields" },
    field("Name", textInput(e, "name")),
    field("Rarity (stars)", selectInput(e, "rarity", { 2: "2★", 3: "3★", 4: "4★", 5: "5★" })),
    field("Slot", selectInput(e, "slot", slots), "Exclusive items normally use the Special types. The doll needs a slot that takes this type."),
    field("Icon", h("div", { class: "row" }, icon, h("button", { class: "small", onclick: async () => {
      const code = await pickDialog("models_equip", "Pick an icon (from an existing item)");
      if (code !== null) { e.icon = code; iconName(); dirty(); } } }, "Pick…"))),
    field("Description", textInput(e, "intro", { area: true })),
    field("Give the player", h("div", { class: "row" }, numberInput(e, "give", { min: 0, max: 99 }), h("span", { class: "muted small" }, "copies (0 = none)")),
      "Given once, when the mod is first played; raising the number later adds the extra copies."))));

  e.stats ||= [];
  const stats = h("div");
  const drawStats = () => {
    stats.replaceChildren(...e.stats.map((s, i) => h("div", { class: "row" },
      selectInput(s, "stat", L.equip_stats, { text: true }), numberInput(s, "value"),
      h("button", { class: "small danger", onclick: () => { e.stats.splice(i, 1); dirty(); drawStats(); } }, "✕"))),
      h("button", { class: "small", onclick: () => { e.stats.push({ stat: "pow", value: 10 }); dirty(); drawStats(); } }, "+ Stat"));
  };
  drawStats();
  wrap.append(card("Stats", h("p", { class: "muted small" }, "At +10, fully calibrated. Bonuses grow with enhancement (about half at +0); penalties (negative numbers) stay the same."), stats));

  wrap.append(card("Who can use it", catalogIdList(e, "dolls", "gun", "Exclusive to which T-Doll?"),
    h("p", { class: "muted small" }, "None = any doll whose slot takes this type. A doll's Neural Upgrade can use it too.")));
  wrap.append(card("Special effect", h("div", { class: "fields" },
    skillList(e, "effects", "Skills it gives", "Passive skills the wearer gets, like a doll's passives. The first one's description is shown on the item."))));
  return wrap;
}

// ------------------------------------------------------------------ fairy

function fairyEditor(e) {
  const L = S.L, wrap = h("div");
  wrap.append(card("Basics", h("div", { class: "fields" },
    field("Name", textInput(e, "name")), modelSlot(e, "fairy"),
    field("Type", selectInput(e, "role", L.fairy_roles), "The label shown on the fairy and used by the filter."),
    field("Line when obtained", textInput(e, "quote", { area: true, rows: 2 })),
    field("Description", textInput(e, "intro", { area: true }))),
    checkbox(e, "give", "Give this fairy to the player (level 100, 5 stars, skill level 10)")));
  wrap.append(statsCard(e, Object.entries(L.fairy_stats).map(([k, label]) => [k, label]), "fairy",
    "Bonuses to the echelon at level 100 and 5 stars, before talents."));

  const sk = h("div", { class: "fields" }, field("Skill", selectInput(e, "skill_kind", L.fairy_skill_kinds, { text: true, onChange: renderEditor })));
  if (e.skill_kind === "battle") {
    sk.append(skillSlot(e, "battle_skill", "Battle skill", "Used in battle while the fairy's skill is switched on. Make new ones under Skills."));
  } else if (e.skill_kind === "game_map") {
    const about = h("div", { class: "doc" });
    const show = () => { const x = L.fairy_map_skills.find(m => m.id === e.map_skill); about.textContent = x ? `${x.desc} (cooldown ${x.cooldown} turns, ${x.cost} Fairy Command)` : ""; };
    sk.append(field("Map skill", h("div", {}, selectInput(e, "map_skill", Object.fromEntries(L.fairy_map_skills.map(x => [x.id, x.name])), { onChange: show }), about)));
    show();
  } else {
    const m = (e.map ||= {});
    sk.append(field("Skill name", textInput(m, "name")),
      field("What it says it does", textInput(m, "description", { area: true }), "Shown on the skill button. Write it yourself: it is not made from the settings below."),
      field("Cooldown (turns)", numberInput(m, "cooldown", { min: 0 })),
      field("Fairy Command cost", numberInput(m, "cost", { min: 0 })),
      field("Lasts (turns)", numberInput(m, "turns", { min: 1 }), "The effect is on the fairy's echelon."),
      field("Free moves", numberInput(m, "free_moves", { min: 0 }), "Moves that cost no action points while it lasts (0 = none)."),
      skillSlot(m, "battle_skill", "In battles while it lasts", "A battle skill the echelon has in its fights, e.g. a damage or evasion buff made under Skills."),
      field("Extra night vision (nodes)", numberInput(m, "vision", { min: 0 }), "How much farther the echelon sees on night maps."));
  }
  wrap.append(card("Skill", h("p", { class: "muted small" }, "The skill does the same at every skill level."), sk));
  return wrap;
}

// ------------------------------------------------------------------ HOC

function hocEditor(e) {
  const L = S.L, wrap = h("div");
  wrap.append(card("Basics", h("div", { class: "fields" },
    field("Name", textInput(e, "name")), modelSlot(e, "hoc"),
    field("Type", selectInput(e, "type", L.hoc_types, { onChange: () => renderEditor() }), "The type sets how support fire works and scales the stats."),
    field("Description", textInput(e, "intro", { area: true }))),
    checkbox(e, "give", "Give this HOC to the player (level 100, 5 stars, research and skills maxed, all its chips at +20)")));
  wrap.append(statsCard(e, Object.entries(L.hoc_stats).map(([k, label]) => [k, label]), "hoc",
    "Level 100, before chips and research. A new HOC gets copies of the chips of the HOC it was copied from."));
  const sk = e.skills;
  wrap.append(card("Skills", h("div", { class: "fields" },
    skillSlot(sk, "skill1", "Skill 1", "The one that is trained."), skillSlot(sk, "skill2", "Skill 2"), skillSlot(sk, "skill3", "Skill 3"),
    skillList(sk, "passive", "Passive skills", "Includes its support-fire behaviour; keep the ones it was copied with unless you know you want a change."))));
  return wrap;
}

// Conditional skills (combos.py on the server builds the hidden counters and watchers)
const COMBO_EVENTS = { hit: "lands a hit", hurt: "takes damage", skill: "uses its skill" };
const COMBO_IF = { "": "always", hp_below: "only while its HP is at or below", hp_above: "only while its HP is at or above", chance: "with a chance of" };

function comboCard(e) {
  e.combos ||= [];
  const list = h("div");
  const draw = () => {
    list.replaceChildren(...e.combos.map((c, i) => {
      c.only_if ||= { kind: "", value: 50 };
      const desc = h("div", { class: "doc" });
      skillDesc(c.skill).then(t => { desc.textContent = t; });
      const name = h("span", { class: "ref" }, c.skill ? String(c.skill) : "pick a skill…");
      if (c.skill) lookupNames("skill", [c.skill]).then(n => { name.textContent = `${n[c.skill] || "skill"} · ${c.skill}`; });
      return h("div", { class: "mech combo" },
        h("div", { class: "row wrap" }, h("strong", {}, "After it"), selectInput(c, "event", COMBO_EVENTS, { text: true }),
          numberInput(c, "count", { min: 1 }), h("span", {}, "time(s), use"), name,
          h("button", { class: "small", onclick: async () => { const id = await pickDialog("skill", "Skill to use"); if (id !== null) { c.skill = Number(id); dirty(); draw(); } } }, "Pick…"),
          h("button", { class: "small danger", title: "Remove this rule", onclick: () => { e.combos.splice(i, 1); dirty(); draw(); } }, "✕")),
        desc,
        h("div", { class: "row wrap" }, h("span", { class: "muted small" }, "Condition:"), selectInput(c.only_if, "kind", COMBO_IF, { text: true, onChange: draw }),
          c.only_if.kind ? numberInput(c.only_if, "value", { min: 0, max: 100 }) : null, c.only_if.kind ? h("span", { class: "muted small" }, "%") : null),
        h("div", { class: "row wrap" },
          checkbox(c, "repeat", "Count again after each use (else only once per battle)")));
    }), e.combos.length ? "" : h("p", { class: "muted small" }, "None."));
  };
  draw();
  return card("Conditional skills",
    h("p", { class: "muted small" }, "Make a skill go off after something happens a number of times, like the game's marker skills: ",
      "“after it lands 5 hits, use Overload”. The skill used is a copy of the one you pick that waits for the count; the original is not changed."),
    list,
    h("button", { class: "small", onclick: () => { e.combos.push({ event: "hit", count: 3, skill: 0, repeat: true, only_if: { kind: "", value: 50 } }); dirty(); draw(); } }, "+ Conditional skill"));
}

// Tiles: the game data is a 5×5 grid, numbered column by column from the back, each column bottom to top
// (1–5 is the back column, 1 at the bottom; 16–20 is the column in front of the doll), with the doll always
// on the middle cell, 13. The game shows a 3×3 part of it; its middle cell is "center" (effect_grid_center).
const TILE_DOLL = 13;
const tileCell = (row, col) => col * 5 + (4 - row) + 1;    // shown at (row, col), 0–4, row 0 at the top
const tileWindow = (center) => [1, 0, -1].flatMap(r => [-5, 0, 5].map(c => center + r + c));

function tileCard(e) {
  const t = e.tile ||= { center: TILE_DOLL, cells: [], targets: [], buffs: [] };
  t.cells = (t.cells || []).filter(c => c !== TILE_DOLL);
  if (![7, 8, 9, 12, 13, 14, 17, 18, 19].includes(Number(t.center))) t.center = TILE_DOLL;
  let mode = "buff";
  const grid = h("div", { class: "tilegrid three" });
  const note = h("div", { class: "doc" });
  const modes = h("div", { class: "row" });
  const draw = () => {
    const win = tileWindow(Number(t.center));       // the 3×3 the game shows, top row first
    grid.replaceChildren(...win.map((c, i) => {
      const me = c === TILE_DOLL, on = t.cells.includes(c);
      const click = mode === "doll"
        ? () => { const r = Math.floor(i / 3), col = i % 3; t.center = TILE_DOLL + (r - 1) + (1 - col) * 5; dirty(); mode = "buff"; draw(); }
        : () => { if (me) return; if (on) t.cells.splice(t.cells.indexOf(c), 1); else t.cells.push(c); dirty(); draw(); };
      return h("button", { class: ["tile", me ? "me" : on ? "on" : "", mode === "doll" ? "pickable" : ""].join(" "),
        title: mode === "doll" ? "Put the doll here" : me ? "The doll" : on ? "Buffed (click to remove)" : "Click to buff", onclick: click },
        me ? "DOLL" : on ? "★" : "");
    }));
    modes.replaceChildren(
      h("button", { class: "small" + (mode === "doll" ? " primary" : ""), onclick: () => { mode = mode === "doll" ? "buff" : "doll"; draw(); } },
        mode === "doll" ? "Now click where the doll stands" : "Move the doll"));
    // a buffed cell outside the 3×3 freezes the game's stat page, so moving the doll drops those
    const n = t.cells.filter(c => !win.includes(c)).length;
    if (n) { t.cells = t.cells.filter(c => win.includes(c)); dirty(); }
    note.replaceChildren(n ? `${n} buffed cell${n > 1 ? "s" : ""} outside the new 3×3 removed: the game can only buff cells it shows.` : "");
  };
  draw();
  const buffs = h("div");
  const drawBuffs = () => {
    buffs.replaceChildren(...t.buffs.map((b, i) => h("div", { class: "row" },
      selectInput(b, "stat", S.L.tile_stats), numberInput(b, "value"), h("span", { class: "muted small" }, b.stat == 6 ? "% shorter cooldowns" : "%"),
      h("button", { class: "small danger", onclick: () => { t.buffs.splice(i, 1); dirty(); drawBuffs(); } }, "✕"))),
      h("button", { class: "small", onclick: () => { t.buffs.push({ stat: 1, value: 10 }); dirty(); drawBuffs(); } }, "+ Buff"));
  };
  drawBuffs();
  const targets = h("div", { class: "row" }, ...Object.entries(S.L.gun_types).map(([v, label]) => {
    const cb = h("input", { type: "checkbox" });
    cb.checked = t.targets.includes(Number(v));
    cb.addEventListener("change", () => { const n = Number(v); t.targets = t.targets.filter(x => x !== n); if (cb.checked) t.targets.push(n); dirty(); });
    return h("label", { class: "check" }, cb, " " + label.split(" (")[1].replace(")", ""));
  }));
  return card("Tiles",
    h("div", { class: "tilewrap" },
      h("div", {}, h("div", { class: "subhead" }, "Tiles, as shown in game"), grid, modes,
        h("div", { class: "muted small", style: "max-width:250px" }, "Click a cell to buff the doll standing there. Right is the front."), note),
      h("div", { class: "grow" }, field("Buffs given to dolls on the starred cells", buffs),
        field("Which classes get the buff (none ticked = all)", targets))));
}

function equipCard(e) {
  const slots = e.equipment ||= [{ category: 0, types: [] }, { category: 0, types: [] }, { category: 0, types: [] }];
  const wrap = h("div");
  slots.forEach((slot, i) => {
    const types = h("div", { class: "row" });
    const drawTypes = () => types.replaceChildren(...S.L.equip_types.filter(t => t.category === Number(slot.category)).map(t => {
      const cb = h("input", { type: "checkbox" });
      cb.checked = slot.types.includes(t.type);
      cb.addEventListener("change", () => { slot.types = slot.types.filter(x => x !== t.type); if (cb.checked) slot.types.push(t.type); dirty(); });
      const fits = t.fits.includes(0) || t.fits.includes(Number(e.type));
      return h("label", { class: "check" + (fits ? "" : " muted"), title: fits ? "" : "Not normally used by this class" }, cb, " " + t.name);
    }));
    drawTypes();
    wrap.append(h("div", { class: "slot" }, h("strong", {}, `Slot ${i + 1}`),
      selectInput(slot, "category", Object.assign({ 0: "(no slot)" }, S.L.equip_categories), { onChange: () => { slot.types = []; drawTypes(); } }), types));
  });
  return card("Equipment slots", wrap, h("p", { class: "muted small" }, "Greyed types are not normally used by this class."));
}

// ------------------------------------------------------------------ Coalition

function sangvisEditor(e) {
  const L = S.L, wrap = h("div");
  wrap.append(card("Basics", h("div", { class: "fields" },
    field("Name", textInput(e, "name")), modelSlot(e, "sangvis"),
    field("Faction", selectInput(e, "faction", L.factions)),
    field("Class", selectInput(e, "class", L.sangvis_classes, { onChange: renderEditor }), "Only bosses have chip slots."),
    field("Rarity (stars)", selectInput(e, "rarity", { 3: "3★", 4: "4★", 5: "5★" })),
    field("Formation", selectInput(e, "linkable", { false: "Single unit", true: "Linkable (up to 5 models)" }, { text: true, onChange: () => { e.linkable = e.linkable === true || e.linkable === "true"; renderEditor(); } })),
    field("Introduction", textInput(e, "intro", { area: true }))),
    checkbox(e, "give", "Give this unit to the player (level 100, 5 stars, max size and resolution, skills maxed)")));
  const per = e.linkable === true || e.linkable === "true" ? " (per model)" : "";
  wrap.append(statsCard(e, [
    ["hp", "HP (whole unit)"], ["damage", "Damage" + per], ["rate", "Rate of fire"], ["accuracy", "Accuracy"], ["evasion", "Evasion"],
    ["armor", "Armor"], ["crit", "Critical rate %"], ["crit_dmg", "Critical damage %"], ["armor_pen", "Armor penetration"],
    ["speed", "Movement speed"], ["range", "Attack range"],
  ], "sangvis", "Level 100, 5 stars, largest size, max resolution, before affection. These are exact."));
  const sk = e.skills;
  wrap.append(card("Skills", h("div", { class: "fields" },
    skillSlot(sk, "skill1", "Skill 1"), skillSlot(sk, "skill2", "Skill 2"),
    field("Skill 2 kind", selectInput(sk, "skill2_kind", L.skill2_kinds), "Map and support skills come from other tables; battle skills are made under Skills."),
    skillSlot(sk, "skill3", "Skill 3"), skillSlot(sk, "skill_advance", "Advanced skill", "Unlocked at 4 stars."),
    skillSlot(sk, "normal_attack", "Normal attack"),
    skillList(sk, "passive", "Passive skills"), skillList(sk, "dynamic", "Battle-start passives"))));
  return wrap;
}

// ------------------------------------------------------------------ enemy

function enemyEditor(e) {
  const L = S.L, wrap = h("div");
  wrap.append(card("Basics", h("div", { class: "fields" },
    field("Name", textInput(e, "name")), modelSlot(e, "enemy"), field("Type", selectInput(e, "type", L.enemy_types)))));
  const grid = h("div", { class: "fields" }, ...L.enemy_stats.map(([key, label]) => field(label, numberInput(e.stats, key))));
  wrap.append(card("Stats at level 100", h("p", { class: "muted small" },
    "Enemies placed at other levels in a team scale from these numbers like the game's own enemies."), grid));
  wrap.append(card("Skills", h("div", { class: "fields" },
    skillSlot(e.skills, "normal_attack", "Normal attack"), skillList(e.skills, "passive", "Passive skills"))));
  wrap.append(indexCard(e));
  return wrap;
}

function indexCard(e) {
  const ix = e.index = e.index || { intro: "", tips: "", skills: [] };
  const list = h("div");
  const draw = () => list.replaceChildren(...ix.skills.map((s, i) => h("div", { class: "fields" },
    field(`Skill ${i + 1} name`, h("div", { class: "row" }, textInput(s, "name"),
      h("button", { class: "small danger", onclick: () => { ix.skills.splice(i, 1); dirty(); draw(); } }, "✕"))),
    field("What it does", textInput(s, "text", { area: true })))),
    h("button", { class: "small", onclick: () => { ix.skills.push({ name: "", text: "" }); dirty(); draw(); } }, "+ Skill"));
  draw();
  return card("Enemy Index", h("p", { class: "muted small" },
    "What the game's Enemy Index shows for this enemy. Changing it gives the enemy its own entry."),
    h("div", { class: "fields" }, field("Description", textInput(ix, "intro", { area: true })),
      field("How to fight it", textInput(ix, "tips", { area: true }))), field("Skills", list));
}

// ------------------------------------------------------------------ enemy team

function teamEditor(e) {
  const L = S.L, wrap = h("div");
  const ai = L.team_ai[e.ai] || {};
  const leaderChoices = {};
  e.members.forEach((m, i) => { leaderChoices[i] = `#${i + 1} (enemy ${m.enemy})`; });
  lookupNames("enemy", e.members.map(m => m.enemy)).then(n => {
    const sel = $("#leader-select");
    if (sel) [...sel.options].forEach((o, i) => { const m = e.members[i]; if (m) o.textContent = `#${i + 1} ${n[m.enemy] || m.enemy}`; });
  });
  const leader = selectInput(e, "leader", leaderChoices);
  leader.id = "leader-select";
  const aiChoices = {};
  for (const [k, v] of Object.entries(L.team_ai)) aiChoices[k] = v.label;
  wrap.append(card("Team", h("div", { class: "fields" },
    field("Leader (shown on the map)", leader),
    field("Movement AI", selectInput(e, "ai", aiChoices, { text: true, onChange: renderEditor })),
    ai.param ? field(ai.param, textInput(e, "ai_param", { placeholder: e.ai === "patrol" ? "e.g. 8000002,8000003,8000006" : "e.g. 2" })) : null,
    field("Fixed combat effectiveness", numberInput(e, "fixed_ce", { onChange: () => showTeamCe(e) }),
      "Shown in game in place of the CE worked out from the members (0 = none). The battle itself always uses the members' stats."),
    field("Warning tags", h("div", { class: "row" }, ...Object.entries(L.team_tags).map(([v, label]) => {
      const cb = h("input", { type: "checkbox" });
      cb.checked = e.tags.includes(Number(v));
      cb.addEventListener("change", () => { e.tags = e.tags.filter(x => x !== Number(v)); if (cb.checked) e.tags.push(Number(v)); dirty(); });
      return h("label", { class: "check" }, cb, " " + label);
    }))))));
  const cb = e.correction_belong;
  const belong = h("div", { class: "fields" }, ...["on a Griffin node", "on an enemy node", "on a neutral node", "anywhere else"].map((label, i) => {
    const o = { v: cb[i] || 0 };
    return field(`Levels ${label}`, numberInput(o, "v", { onChange: () => { cb[i] = o.v; } }));
  }));
  const turns = h("div");
  const drawTurns = () => turns.replaceChildren(...e.correction_turn.map((t, i) => h("div", { class: "row" },
    h("span", {}, "From turn"), numberInput(t, "turn", { min: 1 }), h("span", {}, "add"), numberInput(t, "levels"), h("span", {}, "levels"),
    h("button", { class: "small danger", onclick: () => { e.correction_turn.splice(i, 1); dirty(); drawTurns(); } }, "✕"))),
    h("button", { class: "small", onclick: () => { e.correction_turn.push({ turn: 2, levels: 1 }); dirty(); drawTurns(); } }, "+ Turn step"));
  drawTurns();
  wrap.append(card("Level corrections", h("p", { class: "muted small" }, "Extra levels for every member, by where the team stands and by turn."),
    belong, field("By turn", turns)));
  wrap.append(card("Members", h("div", { class: "row" }, h("button", { class: "small", onclick: async () => {
      const id = await pickDialog("enemy", "Add which enemy?");
      if (id === null) return;
      e.members.push({ id: null, enemy: Number(id), x: 13, y: 4, level: 100, links: 5, shield_pct: 0, wave: 0, advance: true });
      dirty(); renderEditor();
    } }, "+ Add enemy")),
    h("div", { id: "team-ce", class: "small" }),
    battlefield(e), h("div", { class: "tablewrap" }, memberTable(e)),
    h("p", { class: "muted small" }, "Drag the dots to place enemies. The squares on the left are the 9 Griffin positions; dashed lines show where enemies of range 2 and 3 reach the front column. Links multiply HP; wave 2+ arrives later. When targets tie, the enemy listed first is chosen.")));
  return wrap;
}

/** The team's CE: each member's (memberTable fills m._ce), their sum, and what the game shows with a fixed CE. */
function showTeamCe(e) {
  const box = $("#team-ce");
  if (!box) return;
  const total = e.members.reduce((t, m) => t + (m._ce || 0), 0), rec = Number(e.fixed_ce || 0);
  box.replaceChildren(h("div", {}, h("strong", {}, `Combat effectiveness ${total.toLocaleString()}`),
    h("span", { class: "muted" }, " (the members' CE added up, at their levels here; level corrections on a map add to it)"),
    rec > 0 ? h("div", {}, `The game shows CE ${rec.toLocaleString()} instead (fixed).`) : null));
}

function memberTable(e) {
  const tbl = h("table", { class: "grid" }, h("tr", {}, ["#", "Enemy", "Level", "Links", "Force Shield at start %", "Wave", "x", "y", "Walks forward", ""].map(c => h("th", {}, c))));
  e.members.forEach((m, i) => {
    const nameSpan = h("span", { class: "muted small" });
    const about = h("div", { class: "muted small" });
    const final = h("div", { class: "small" });
    catalog("enemy").then(rows => {
      const r = rows.find(x => String(x.id) === String(m.enemy));
      nameSpan.textContent = r ? r.name : "";
      about.textContent = r && r.desc ? "Original: " + r.desc : "";
    });
    const showFinal = () => api(`enemy-at?id=${m.enemy}&level=${m.level}&links=${m.links}&pct=${m.shield_pct || 0}`).then(r => {
      final.textContent = r.line + (r.ce ? ` · CE ${r.ce.toLocaleString()}` : "");
      Object.defineProperty(m, "_ce", { value: r.ce || 0, writable: true, configurable: true, enumerable: false }); showTeamCe(e);
    }).catch(() => {});
    showFinal();
    const enemyCell = h("div", {}, h("div", { class: "row" }, h("button", { class: "small", onclick: async () => {
      const id = await pickDialog("enemy", "Change enemy"); if (id !== null) { m.enemy = Number(id); dirty(); renderEditor(); } } }, String(m.enemy)), nameSpan), final, about);
    const tr = h("tr", {}, h("td", {}, i + 1 + (e.leader === i ? " ★" : "")), h("td", {}, enemyCell));
    for (const k of ["level", "links", "shield_pct", "wave", "x", "y"]) tr.append(h("td", {}, numberInput(m, k, { onChange: () => k === "x" || k === "y" ? drawBattlefield(e) : k === "level" || k === "links" || k === "shield_pct" ? showFinal() : null })));
    if (m.advance === undefined) m.advance = true;
    tr.append(h("td", { title: "Off: it stands still until one of yours is in its range, like a turret" }, checkbox(m, "advance", "")));
    tr.append(h("td", {}, h("span", { class: "row small" },
      h("button", { title: "Duplicate this enemy", onclick: () => { e.members.splice(i + 1, 0, Object.assign({}, m, { id: null, y: m.y + 2 })); dirty(); renderEditor(); } }, "Duplicate"),
      h("button", { title: "Move up", onclick: () => { if (i) { [e.members[i - 1], e.members[i]] = [e.members[i], e.members[i - 1]]; if (e.leader === i) e.leader = i - 1; else if (e.leader === i - 1) e.leader = i; dirty(); renderEditor(); } } }, "↑"),
      h("button", { class: "danger", onclick: () => { e.members.splice(i, 1); if (e.leader >= e.members.length) e.leader = 0; dirty(); renderEditor(); } }, "✕"))));
    tbl.append(tr);
  });
  if (!e.members.length) tbl.append(h("tr", {}, h("td", { colspan: 10, class: "muted" }, "No enemies yet")));
  return tbl;
}

const BF = { x0: -3, x1: 22, y0: -2, y1: 10 };
// The 9 Griffin positions in enemy coordinates, numbered like a numpad as GFLMaps does (1-3 the bottom row, 3/6/9 the
// front): column c at 2.4c - 1.7, row r at 4.2r - 0.09 (skill-analyzer field.js).
const BF_SLOTS = [1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => [n, -1.7 + ((n - 1) % 3) * 2.4, -0.09 + Math.floor((n - 1) / 3) * 4.2]);
const BF_RANGES = [[8.76, "range 2 moving"], [9.76, "range 2"], [10.76, "range 3 moving"], [11.76, "range 3"]];
function battlefield(e) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `${BF.x0} ${-BF.y1} ${BF.x1 - BF.x0} ${BF.y1 - BF.y0}`);
  svg.setAttribute("id", "bf");
  setTimeout(() => drawBattlefield(e), 0);
  let drag = null;
  const toXY = (ev) => { const pt = svg.createSVGPoint(); pt.x = ev.clientX; pt.y = ev.clientY; const p = pt.matrixTransform(svg.getScreenCTM().inverse()); return [Math.round(p.x), Math.round(-p.y)]; };
  svg.addEventListener("pointerdown", ev => { const i = ev.target.dataset && ev.target.dataset.i; if (i !== undefined) { drag = Number(i); svg.setPointerCapture(ev.pointerId); } });
  svg.addEventListener("pointermove", ev => { if (drag === null) return; const [x, y] = toXY(ev); const m = e.members[drag]; if (m.x !== x || m.y !== y) { m.x = x; m.y = y; dirty(); drawBattlefield(e); } });
  svg.addEventListener("pointerup", () => { if (drag !== null) { drag = null; renderEditor(); } });
  return h("div", { class: "bf" }, svg);
}

function drawBattlefield(e) {
  const svg = $("#bf");
  if (!svg) return;
  const NS = "http://www.w3.org/2000/svg";
  const el = (tag, a) => { const n = document.createElementNS(NS, tag); for (const k in a) n.setAttribute(k, a[k]); return n; };
  svg.replaceChildren();
  for (let x = BF.x0; x <= BF.x1; x++) svg.append(el("line", { x1: x, y1: -BF.y0, x2: x, y2: -BF.y1, stroke: "currentColor", "stroke-opacity": x % 5 ? .08 : .2, "stroke-width": .03 }));
  for (let y = BF.y0; y <= BF.y1; y++) svg.append(el("line", { x1: BF.x0, y1: -y, x2: BF.x1, y2: -y, stroke: "currentColor", "stroke-opacity": y % 5 ? .08 : .2, "stroke-width": .03 }));
  for (const [x, label] of BF_RANGES) {
    svg.append(el("line", { x1: x, y1: -BF.y0, x2: x, y2: -BF.y1, stroke: "var(--griffin)", "stroke-opacity": .35, "stroke-width": .04, "stroke-dasharray": ".2 .2" }));
    // written up the line, so the four labels (1 unit apart) don't overlap
    const r = el("text", { x: x - .08, y: -BF.y0 - .2, "font-size": .3, fill: "var(--muted)", transform: `rotate(-90 ${x - .08} ${-BF.y0 - .2})` }); r.textContent = label; svg.append(r);
  }
  for (const [n, x, y] of BF_SLOTS) {
    svg.append(el("rect", { x: x - .55, y: -y - .55, width: 1.1, height: 1.1, rx: .2, fill: "var(--griffin)", "fill-opacity": .18, stroke: "var(--griffin)", "stroke-opacity": .5, "stroke-width": .05 }));
    const s = el("text", { x, y: -y + .17, "font-size": .45, "text-anchor": "middle", fill: "var(--muted)", "pointer-events": "none" }); s.textContent = n; svg.append(s);
  }
  const lbl = el("text", { x: -2.2, y: -9.4, "font-size": .45, fill: "var(--muted)" }); lbl.textContent = "Griffin positions (3, 6, 9 in front)"; svg.append(lbl);
  e.members.forEach((m, i) => {
    svg.append(el("circle", { cx: m.x, cy: -m.y, r: .42, fill: m.wave > 1 ? "var(--third)" : "var(--enemy)", stroke: e.leader === i ? "var(--text)" : "none", "stroke-width": .08, "data-i": i, style: "cursor:grab" }));
    const t = el("text", { x: m.x, y: -m.y + .17, "font-size": .45, "text-anchor": "middle", fill: "#fff", "pointer-events": "none" });
    t.textContent = i + 1;
    svg.append(t);
  });
}

// ------------------------------------------------------------------ raw rows (advanced)

const fieldsOf = (table) => S.meta.tables[table] || [];
const docOf = (table, f) => ((S.meta.guide[table] || {}).docs || {})[f] || "";

function rawInput(table, f, row) {
  const t = (fieldsOf(table).find(x => x[0] === f) || [])[1] || "string";
  const long = t === "string" && String(row[f] ?? "").length > 60;
  const el = long ? h("textarea", { rows: 3 }) : h("input", { type: t === "string" ? "text" : "number", step: t === "float" ? "any" : "1" });
  el.value = row[f] ?? "";
  el.addEventListener("input", () => { row[f] = t === "string" ? el.value : (t === "float" ? parseFloat(el.value || 0) : parseInt(el.value || 0, 10)); dirty(); });
  return el;
}

function rawGroups(table, row, exclude = []) {
  const all = fieldsOf(table).map(f => f[0]).filter(f => !exclude.includes(f));
  const seen = new Set(), wrap = h("div");
  const groups = [];
  for (const [title, flds] of ((S.meta.guide[table] || {}).groups || [])) {
    const fs = flds.filter(f => all.includes(f) && !seen.has(f));
    fs.forEach(f => seen.add(f));
    if (fs.length) groups.push([title, fs]);
  }
  const rest = all.filter(f => !seen.has(f));
  if (rest.length) groups.push(["Other fields", rest]);
  for (const [title, flds] of groups)
    wrap.append(card(title, h("div", { class: "fields" }, flds.map(f => field(f, rawInput(table, f, row), docOf(table, f))))));
  return wrap;
}

function rowEditor(e) {
  return h("div", {}, h("p", { class: "muted" }, `Raw row of ${e.table}.`), rawGroups(e.table, e.row));
}

// ------------------------------------------------------------------ start

async function init() {
  [S.meta, S.L] = await Promise.all([api("meta"), api("lookups")]);
  $("#mod-select").addEventListener("change", async (ev) => {
    if (S.dirty && !(await confirmDialog("Discard unsaved changes?"))) { ev.target.value = S.mod || ""; return; }
    S.ent = null; S.dirty = false;
    $("#editor").replaceChildren(h("div", { class: "empty" }, "Open or create an entry on the left."));
    openMod(ev.target.value);
  });
  $("#mod-new").addEventListener("click", () => {
    const name = h("input", { type: "text", placeholder: "folder name: letters, digits, - and _" });
    const desc = h("input", { type: "text", placeholder: "description" });
    let close;
    close = openDialog(h("h3", {}, "New mod"), h("p", { class: "muted small" }, "Each mod's maps are listed together as one entry in the game's Campaign tab."), name, desc, h("div", { class: "row" },
      h("button", { class: "primary", onclick: async () => {
        try {
          await api("mod", { name: name.value.trim(), description: desc.value });
          close(); S.ent = null; S.dirty = false;
          $("#editor").replaceChildren(h("div", { class: "empty" }, "Open or create an entry on the left."));
          await loadMods(name.value.trim());
        } catch (err) { toast(err.message); }
      } }, "Create"), h("button", { onclick: () => close() }, "Cancel")));
    name.focus();
  });
  $("#btn-all-mods").addEventListener("click", openAllMods);
  $("#btn-map-config").addEventListener("click", () => openMapConfig());
  $("#btn-accounts").addEventListener("click", () => openAccounts());
  S.cnData = (await api("cn-data")).available;
  $("#btn-check").addEventListener("click", async () => {
    if (!S.mod) return toast("Pick a mod first");
    const res = await api(`mod/${S.mod}/check`, {});
    openDialog(h("h3", {}, res.ok ? (res.problems.length ? "Builds, with warnings" : "All good") : "Does not build"),
      res.problems.length ? h("ul", { class: "problems" }, res.problems.map(p => h("li", {}, p))) : h("p", {}, "No problems found."),
      h("div", { class: "row" }, h("button", { onclick: () => $("#dialog").classList.add("hidden") }, "Close")));
  });
  $("#btn-build").addEventListener("click", async () => {
    const close = openDialog(h("h3", {}, "Building…"), h("p", { class: "muted" }, "Merging the enabled mods into the game data."));
    const res = await api("build", {});
    close();
    openDialog(h("h3", {}, res.ok ? "Built" : "Build failed"), h("pre", { class: "out" }, res.output),
      h("p", { class: "muted small" }, "Restart the server (play.py); the game downloads the new data on the next login."),
      h("div", { class: "row" }, h("button", { onclick: () => $("#dialog").classList.add("hidden") }, "Close")));
  });
  const adv = $("#advanced-toggle");
  if (adv) adv.addEventListener("change", () => { S.advanced = adv.checked; renderSide(); if (S.ent) renderEditor(); });
  window.addEventListener("beforeunload", ev => { if (S.dirty) { ev.preventDefault(); ev.returnValue = ""; } });
  await loadMods();
  refreshBuildState();
  if (new URLSearchParams(location.search).get("page") === "accounts") openAccounts();   // the launcher's Edit accounts
}

init().catch(err => { $("#editor").replaceChildren(h("div", { class: "empty" }, "Could not load: " + err.message)); });

// ------------------------------------------------------------------ allied forces and buildings

const ALLY_SIDES = { 1: "With you (Griffin)", 2: "With the enemy", 0: "Third party (fights everyone)" };

/** A list of map skills (or other catalog rows) by id, each with its name and description. */
function catalogIdList(obj, key, kind, title) {
  obj[key] ||= [];
  const box = h("div");
  const draw = async () => {
    const by = Object.fromEntries((await catalog(kind)).map(r => [String(r.id), r]));
    box.replaceChildren(...obj[key].map((id, i) => {
      const r = by[String(id)] || { name: String(id), desc: "" };
      return h("div", { class: "mech" }, h("div", { class: "row" }, h("strong", {}, r.name || String(id)), h("span", { class: "muted small" }, String(id)),
          h("button", { class: "small danger", onclick: () => { obj[key].splice(i, 1); dirty(); draw(); } }, "✕")),
        r.desc ? h("div", { class: "doc" }, r.desc) : null);
    }), h("button", { class: "small", onclick: async () => {
      const id = await pickDialog(kind, title);
      if (id !== null) { obj[key].push(Number(id)); dirty(); draw(); } } }, "+ Add"));
  };
  draw();
  return box;
}

function allyEditor(e) {
  const wrap = h("div");
  const enemy = h("span", { class: "ref" });
  const showEnemy = async () => { const id = e.fights_as; if (!id) { enemy.textContent = "none"; return; } const n = await lookupNames("team", [id]); enemy.textContent = `${n[id] || ""} · team ${id}`; };
  showEnemy();
  const routeBox = h("input", { type: "text", placeholder: "e.g. 8000001, 8000002, 8000003" });
  routeBox.value = (e.route || []).join(", ");
  routeBox.addEventListener("input", () => { e.route = routeBox.value.split(/[ ,]+/).filter(x => /^\d+$/.test(x)).map(Number); dirty(); });
  wrap.append(card("Allied force", h("div", { class: "fields" },
    field("Name", textInput(e, "name")),
    field("Side", selectInput(e, "side", ALLY_SIDES), "With you: it hunts enemies. With the enemy: it hunts your echelons. Third party: it attacks everyone."),
    field("Orders", selectInput(e, "ai", S.L.ally_ai, { text: true, onChange: renderEditor })),
    e.ai === "patrol" ? field("Route", routeBox, "Node numbers in order, as on the map it's placed on.") : null,
    e.ai === "alert" ? field("Range (nodes)", numberInput(e, "range", { min: 1 })) : null,
    field("Stays for", h("div", { class: "row" }, numberInput(e, "duration", { min: 0 }), h("span", { class: "muted small" }, "turns (0 = the whole mission)"))),
    field("When you fight it", h("div", { class: "row" }, enemy,
      h("button", { class: "small", onclick: async () => { const id = await pickDialog("team", "Which enemy team do you fight?"); if (id !== null) { e.fights_as = Number(id); dirty(); showEnemy(); } } }, "Pick…"),
      h("button", { class: "small", onclick: () => e.fights_as && openEntity("team", e.fights_as) }, "Open")),
      "The enemy team you battle when it is hostile to you."))));
  const list = h("tbody");
  const draw = async () => {
    const n = await lookupNames("gun", e.members.map(m => m.gun));
    list.replaceChildren(...e.members.map((m, i) => h("tr", {}, h("td", {}, `${i + 1}`), h("td", {}, n[m.gun] || `T-Doll ${m.gun}`),
      h("td", {}, numberInput(m, "level", { min: 1, max: 120 })),
      h("td", {}, h("button", { class: "small danger", onclick: () => { e.members.splice(i, 1); dirty(); draw(); } }, "✕")))));
  };
  draw();
  wrap.append(card("T-Dolls in it",
    h("p", { class: "muted small" }, "Shown when it is on your side. Their stats are the dolls' own at that level, with 5 links."),
    h("table", { class: "grid" }, h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "T-Doll"), h("th", {}, "Level"), h("th", {}))), list),
    h("button", { class: "small", onclick: async () => {
      if (e.members.length >= 5) return toast("Five at most");
      const id = await pickDialog("gun", "Which T-Doll?");
      if (id !== null) { e.members.push({ gun: Number(id), level: 100, position: 0 }); dirty(); draw(); } } }, "+ T-Doll")));
  wrap.append(card("", h("p", { class: "muted small" }, "Put it on a map from the map's Layout tab (a node's Mechanics), or make it appear with an allied force spawn.")));
  return wrap;
}

/** A battle environment skill (fight_environment_skill): its battle skill runs on your side in every battle of the
 * maps that list it (a map's Settings, Battlefield card), as the game's Armor Loss or The Damned. */
function envEditor(e) {
  const desc = h("textarea", { rows: 3 });
  desc.value = e.desc || "";
  desc.addEventListener("input", () => { e.desc = desc.value; dirty(); });
  const skill = h("span", { class: "ref" }), icon = h("span", { class: "ref" }, e.icon || "none");
  const showSkill = async () => {
    const r = (await catalog("skill")).find(x => String(x.id) === String(e.skill));
    skill.textContent = e.skill ? `${r && r.name ? r.name : "Skill"} (${e.skill})` : "none";
  };
  showSkill();
  if (e.shown === undefined) e.shown = true;
  return h("div", {},
    card("Environment skill", h("div", { class: "fields" },
      field("Name", textInput(e, "name")),
      field("Description", desc, "Shown under the map's name before a battle."),
      field("Icon", h("div", { class: "row" }, icon, h("button", { class: "small", onclick: async () => {
        const id = await pickDialog("env_icon", "Use the icon of which effect?");
        if (id !== null) { e.icon = id; icon.textContent = id; dirty(); }
      } }, "Pick…"))),
      field("Battle skill", h("div", { class: "row" }, skill, h("button", { class: "small", onclick: async () => {
        const id = await pickDialog("skill", "Which battle skill?");
        if (id !== null) { e.skill = Number(id); dirty(); showSkill(); }
      } }, "Pick…")), "Cast by your side at the start of each battle: aim it at your own units to weaken them, or at enemies. " +
        "Make one under Skills (or Skills from Claude)."),
      checkbox(e, "shown", "Show it with the map's name"))),
    card("", h("p", { class: "muted small" }, "Add it to a map from the map's Settings tab (Battlefield, Environment skills).")));
}

function buildingEditor(e) {
  const sides = S.L.building_sides;
  const look = h("span", { class: "ref" }, e.look || "none");
  const pic = h("img", { class: "build-pic", alt: "" });
  const showPic = (id) => { if (id) { pic.src = `/api/picture?kind=building&id=${id}`; pic.style.display = ""; } else pic.style.display = "none"; };
  showPic(e.in_base || e.in_mod ? e.id : e.copy);
  const desc = h("textarea", { rows: 3 });
  desc.value = e.desc || "";
  desc.addEventListener("input", () => { e.desc = desc.value; dirty(); });
  const tough = { v: Number(e.durability) >= 99999 };
  return h("div", {},
    card("Building", h("div", { class: "fields" },
      field("Name", textInput(e, "name")),
      field("Description", desc),
      field("Looks like", h("div", { class: "row" }, pic, look, h("button", { class: "small", onclick: async () => {
        const id = await pickDialog("building", "Look like which building?");
        if (id === null) return;
        const it = (await catalog("building")).find(r => String(r.id) === String(id));
        if (it && it.code) { e.look = it.code; look.textContent = it.code; showPic(id); dirty(); }
      } }, "Pick…"))),
      field("Starts held by", selectInput(e, "side", sides)),
      field("When destroyed, passes to", selectInput(e, "falls_to", sides)))),
    card("Durability", checkbox(tough, "v", "Can't be destroyed", { onChange: () => { e.durability = tough.v ? 99999 : 50; renderEditor(); } }),
      tough.v ? null : h("div", { class: "fields" },
        field("Durability", numberInput(e, "durability", { min: 1 }), "Only HOCs, Coalition units and vehicles can damage buildings."),
        checkbox(e, "by_attack", "Destroyed by attacking it"),
        checkbox(e, "by_entering", "Destroyed (or used) by moving a unit onto it"))),
    card("Map skills",
      h("p", { class: "muted small" }, "Map skills it uses each turn for whoever holds it, once when the mission starts, and when it is destroyed."),
      ...[1, 2, 3, 0].map(b => { e.turn_skills ||= {}; e.turn_skills[b] ||= []; return field(`Each turn, held by ${sides[b]}`, catalogIdList(e.turn_skills, String(b), "map_skill", "Map skill each turn")); }),
      field("At mission start", catalogIdList(e, "start_skills", "map_skill", "Map skill at the start")),
      field("When destroyed", catalogIdList(e, "death_skills", "map_skill", "Map skill when destroyed"))),
    card("", h("p", { class: "muted small" }, "Put it on a node from a map's Layout tab (the node's Mechanics).")));
}
