/* Accounts page: edit a save (resources, T-Dolls, equipment, fairies, HOCs, Coalition units, items). Not part of any
   mod: studio.py account_page / gfserver/save_editor.py read and write the save in the server's saves folder. */
"use strict";

const ACCOUNT_SECTIONS = {
  dolls: ["T-Dolls", "T-Doll", "Level 100, 5 dummy links, skills at 10",
    "Levels above 100 need a Neural Upgrade. Affection goes up to 100%, 150% with the Oath, 200% with the Oath and a Neural Upgrade."],
  equipment: ["Equipment", "equipment", "Top level, full calibration", ""],
  fairies: ["Fairies", "fairy", "Level 100, 5 stars, skill 10", ""],
  hocs: ["HOCs", "HOC", "Level 100, 5 stars, research, skills and chips at their highest", "An account has one of each HOC."],
  coalition: ["Coalition units", "Coalition unit", "Level 100, 5 stars, skills at their highest", ""],
  items: ["Items", "item", "", "Contracts, tokens, tickets and the rest. Items at 0 aren't listed; add them again with Add."],
};
const ACCOUNT_KINDS = { perfect: "maxed account", new: "new account", own: "your own account", sample: "sample account" };
const SHOWN = 100;

async function openAccounts() {
  if (S.dirty && !(await confirmDialog("Discard unsaved changes?"))) return;
  S.ent = null; S.dirty = false;
  renderSide();
  const list = await api("accounts");
  $("#editor").replaceChildren(h("h2", {}, "Accounts"),
    h("p", { class: "muted" }, "Change what an account has: resources, T-Dolls, equipment, fairies, HOCs, Coalition units and items. " +
      "Close the game before saving: it keeps its own copy until the next login, and the server reads the change then. " +
      "Each save keeps a copy of the account as it was, so you can go back."),
    card("Accounts", list.length
      ? list.map(a => h("button", { class: "ent", onclick: () => openAccount(a.uid) },
          `${a.name || "Commander"} · level ${a.level}`, h("span", { class: "muted small" }, ` · ${ACCOUNT_KINDS[a.kind] || a.kind}`)))
      : h("p", { class: "muted" }, "No accounts yet: play once to make one.")));
}

async function openAccount(uid) {
  const e = await api("account/" + uid);
  const view = { search: {}, adds: {} };
  for (const k of Object.keys(e.sections)) { view.search[k] = ""; view.adds[k] = []; }
  const draw = () => renderEditor();

  const save = async () => {
    const body = { commander: Object.fromEntries(e.commander.map(f => [f.key, f.value])), sections: {} };
    for (const [kind, sec] of Object.entries(e.sections))
      body.sections[kind] = { rows: sec.rows.filter(r => !r._gone), add: view.adds[kind] };
    try {
      await reload(await api("account/" + uid, body));
      toast("Saved. The game shows it at the next login.");
    } catch (err) { toast("Not saved: " + err.message, 8000); }
  };
  const undo = async () => {
    if (!(await confirmDialog("Put the account back as it was before the last save here? Changes made in the game since then are lost too."))) return;
    try { await reload(await api(`account/${uid}/restore`, {})); toast("Back to the copy from before the last save."); }
    catch (err) { toast(err.message, 8000); }
  };
  const reload = async (fresh) => {
    Object.keys(e).forEach(k => k !== "render" && delete e[k]);
    Object.assign(e, fresh);
    for (const k of Object.keys(e.sections)) view.adds[k] = [];
    S.dirty = false;
    draw();
  };

  const limit = (r, c) => (r.limits && r.limits[c.key]) || [c.min, c.max];
  const cell = (r, c) => {
    const [lo, hi] = limit(r, c);
    if (r._gone) return h("td", { class: "muted" }, r[c.key]);
    if (lo === hi) return h("td", { class: "muted" }, "—");
    if (c.check) {
      const el = h("input", { type: "checkbox" });
      el.checked = !!r[c.key];
      el.addEventListener("change", () => { r[c.key] = el.checked ? 1 : 0; dirty(); });
      return h("td", {}, el);
    }
    const el = numberInput(r, c.key, { min: lo, max: hi });
    el.addEventListener("change", () => { const n = Math.max(lo, Math.min(hi, num(el.value))); r[c.key] = n; el.value = n; });
    return h("td", {}, el);
  };

  const addDialog = async (kind) => {
    const [, one, maxed] = ACCOUNT_SECTIONS[kind];
    const id = await pickDialog(e.sections[kind].catalog, `Add a ${one}`);
    if (id === null) return;
    const opt = { id, count: 1, max: !!maxed };
    let close;
    const name = ((await catalog(e.sections[kind].catalog)).find(r => String(r.id) === String(id)) || {}).name || `#${id}`;
    close = openDialog(h("h3", {}, `Add ${name}`),
      kind === "hocs" ? null : field(kind === "items" ? "How many" : "Copies", numberInput(opt, "count", { min: 1, max: kind === "items" ? 99999999 : 99 })),
      maxed ? checkbox(opt, "max", maxed) : null,
      h("div", { class: "row" },
        h("button", { class: "primary", onclick: () => { close(); view.adds[kind].push({ ...opt, name }); dirty(); draw(); } }, "Add"),
        h("button", { onclick: () => close() }, "Cancel")));
  };

  const section = (kind) => {
    const sec = e.sections[kind], [title, , maxed, note] = ACCOUNT_SECTIONS[kind];
    const q = view.search[kind].trim().toLowerCase();
    const hits = sec.rows.filter(r => !q || (r.name || "").toLowerCase().includes(q) || String(r.id) === q);
    const search = h("input", { type: "search", placeholder: `Search ${title.toLowerCase()} by name…`, value: view.search[kind] });
    search.addEventListener("change", () => { view.search[kind] = search.value; draw(); });
    const table = h("table", { class: "grid" },
      h("tr", {}, h("th", {}, "Name"), ...sec.columns.map(c => h("th", {}, c.label)), sec.removable ? h("th", {}, "") : null),
      ...hits.slice(0, SHOWN).map(r => h("tr", { class: r._gone ? "muted" : "" },
        h("td", {}, r._gone ? h("s", {}, r.name) : r.name),
        ...sec.columns.map(c => cell(r, c)),
        sec.removable ? h("td", {}, r.busy ? h("span", { class: "muted small", title: "Take it out in the game first" }, r.busy)
          : h("button", { class: "small", onclick: () => { r._gone = !r._gone; dirty(); draw(); } }, r._gone ? "Keep" : "Remove")) : null)));
    const pending = view.adds[kind];
    return card(`${title} (${sec.rows.length})`,
      note ? h("p", { class: "muted small" }, note) : null,
      h("div", { class: "row" }, search, h("button", { onclick: () => addDialog(kind) }, `Add…`)),
      pending.length ? h("ul", {}, pending.map((a, i) => h("li", {}, `To add: ${a.name}${a.count > 1 ? ` ×${a.count}` : ""}${a.max && maxed ? " (maxed)" : ""} `,
        h("button", { class: "small", onclick: () => { pending.splice(i, 1); draw(); } }, "Don't add")))) : null,
      hits.length ? table : h("p", { class: "muted" }, q ? "Nothing matches." : "None."),
      hits.length > SHOWN ? h("p", { class: "muted small" }, `Showing ${SHOWN} of ${hits.length}: search to find the rest.`) : null);
  };

  e.render = () => h("div", {},
    h("div", { class: "head" },
      h("div", {}, h("h2", {}, e.name || "Commander"), h("span", { class: "muted small" }, `level ${e.level} · your save, not a mod`)),
      h("div", { class: "row" },
        h("button", { onclick: openAccounts }, "Back"),
        e.backups ? h("button", { onclick: undo, title: "Each save here keeps a copy of the account as it was (the last 10)" }, "Undo last save") : null,
        h("button", { class: "primary", onclick: save }, "Save"))),
    h("p", { class: "muted small" }, "Close the game before saving. The server reads the change at once, but the game keeps its own copy until the next login."),
    card("Resources and storage", h("div", { class: "fields" }, ...e.commander.map(f => {
      const el = numberInput(f, "value", { min: f.min, max: f.max });
      el.addEventListener("change", () => { f.value = Math.max(f.min, Math.min(f.max, num(el.value))); el.value = f.value; });
      return field(f.label, el, `${f.min} to ${f.max}`);
    }))),
    ...Object.keys(ACCOUNT_SECTIONS).filter(k => e.sections[k]).map(section));
  S.ent = e; S.dirty = false;
  renderSide();
  draw();
}

