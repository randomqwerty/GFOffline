/* Formula help for Mod Studio: the words a formula can use, a check for mistakes, and the panel next to a
   formula field that inserts them. */
"use strict";

function fxStats() {
  return [
    ["pow", "Firepower"], ["hit", "Accuracy"], ["dodge", "Evasion"], ["rate", "Rate of fire"], ["armor", "Armor"],
    ["critical", "Crit rate"], ["criticalhurt", "Crit damage"], ["life", "HP now"], ["maxlife", "Max HP"],
    ["formation", "Dummy links alive (1-5)"], ["def", "Force Shield now"], ["maxdef", "Max Force Shield"],
    ["defbreak", "Shield break"], ["ap", "Armor penetration"], ["shield", "HP shield"], ["speed", "Movement speed"],
    ["capacity", "Magazine size"], ["ammo", "Ammo left"], ["distance", "Distance between the two"],
    ["distancex", "Left-right distance"], ["location", "Formation slot"], ["leader", "Echelon leader (1 yes, 0 no)"],
    ["gunnumber", "Dummy links"], ["gunid", "Unit id (doll number)"],
    ["career", "Class: 1 HG, 2 SMG, 3 RF, 4 AR, 5 MG, 6 SG"],
    ["enemytype", "Kind: 1 boss or doll, 2 machine, 3 human, 4 armored machine, 5 armored human"],
  ];
}

/** [word, what goes in the brackets, meaning] */
function fxFunctions() {
  return [
    ["sbuffidtier", "effect", "Stacks of an effect on the user"],
    ["tbuffidtier", "effect", "Stacks of an effect on the target"],
    ["sbuffidnumber", "effect", "An effect's current value on the user"],
    ["sbuffidtime", "effect", "Frames left of an effect on the user (30 frames = 1 second)"],
    ["sbufftypetier", "effect type", "Stacks of every effect of one type on the user"],
    ["tbufftypetier", "effect type", "Stacks of every effect of one type on the target"],
    ["sbufftypenumber", "effect type", "Combined value of every effect of one type on the user"],
    ["tbufftypenumber", "effect type", "Combined value of every effect of one type on the target"],
    ["GetChance", "percent", "True that percent of the time"],
    ["SAliveCount", "", "Units alive on the user's side"],
    ["TAliveCount", "", "Units alive on the other side"],
    ["enemyinrange", "units", "Enemies in the user's range"],
    ["enemyinfront", "units", "Enemies in front of the user"],
  ];
}

/** [symbol, meaning], highest priority first */
function fxOperators() {
  return [
    ["( )", "Brackets: worked out first"],
    ["*  /  %", "Times, divided by, remainder"],
    ["+  -", "Plus, minus"],
    [">  <  >=  <=", "Greater, less, at least, at most (1 true, 0 false)"],
    ["=", "Equal"],
    ["&", "And"],
    ["|", "Or"],
    ["a ? b : c", "If a then b, else c. Put brackets around one inside the \"then\" part: a?(b?c:d):e"],
  ];
}

function fxTokens(src) {
  const out = [];
  const s = String(src);
  let i = 0, m;
  while (i < s.length) {
    const rest = s.slice(i);
    if (/^\s/.test(rest)) { i++; continue; }
    if ((m = /^\d+(\.\d+)?/.exec(rest))) out.push({ t: "num", v: m[0] });
    else if ((m = /^[@#]([A-Za-z]\w*)/.exec(rest))) out.push({ t: "var", side: m[0][0], v: m[1].toLowerCase(), raw: m[0] });
    else if ((m = /^\$\d+/.exec(rest))) out.push({ t: "num", v: m[0] });
    else if ((m = /^[A-Za-z_]\w*/.exec(rest))) out.push({ t: "id", v: m[0].toLowerCase(), raw: m[0] });
    else if ((m = /^(>=|<=|[-+*/%()<>=&|?:,])/.exec(rest))) out.push({ t: "op", v: m[0] });
    else { m = [rest[0]]; out.push({ t: "bad", v: rest[0] }); }
    i += m[0].length;
  }
  return out;
}

/** Plain-language problems in a formula; [] when it reads fine. `words`: every name the game's own formulas use
   (the server refuses others); without it only the names listed here count. */
function fxProblems(src, words) {
  if (!String(src).trim()) return ["The formula is empty."];
  const game = words ? new Set(words) : null;
  const stats = game || new Set(fxStats().map(s => s[0]));
  const funcs = game || new Set(fxFunctions().map(f => f[0].toLowerCase()));
  const toks = fxTokens(src);
  const out = [];
  for (const k of toks) {
    if (k.t === "bad") out.push(`"${k.v}" can't be used in a formula.`);
    else if (k.t === "var" && k.side === "@" && k.v === "career") out.push("@career doesn't work: use #career or @gunid.");
    else if (k.t === "var" && !stats.has(k.v) && !/^buff\d+$/.test(k.v)) out.push(`"${k.raw}" isn't a stat formulas know.`);
  }
  toks.forEach((k, j) => {
    if (k.t !== "id") return;
    const call = toks[j + 1] && toks[j + 1].v === "(";
    if (k.v === "true" || k.v === "false") return;
    if (!funcs.has(k.v)) out.push(`"${k.raw}" isn't a word formulas know.`);
    else if (!call) out.push(`${k.raw} needs brackets after it, like ${k.raw}(...).`);
  });
  if (out.length) return out;
  let i = 0;
  const peek = () => toks[i];
  const isOp = v => peek() && peek().t === "op" && peek().v === v;
  const LEVELS = [["|"], ["&"], ["="], ["<", "<=", ">", ">="], ["+", "-"], ["*", "/", "%"]];
  const fail = msg => { throw new Error(msg); };
  const after = () => (i ? ` after "${toks[i - 1].raw || toks[i - 1].v}"` : " at the start");
  function primary() {
    const k = toks[i];
    if (!k) fail("Something is missing at the end.");
    i++;
    if (k.t === "num" || k.t === "var") return;
    if (k.t === "id") {
      if (!isOp("(")) return;
      i++;
      if (!isOp(")")) { ternary(); while (isOp(",")) { i++; ternary(); } }
      if (!isOp(")")) fail(`A closing bracket is missing for ${k.raw}(.`);
      i++;
      return;
    }
    if (k.v === "(") { ternary(); if (!isOp(")")) fail("A closing bracket is missing."); i++; return; }
    if (k.v === "-") return primary();
    i--;
    fail(`"${k.v}" can't come${after()}.`);
  }
  function level(n) {
    if (n >= LEVELS.length) return primary();
    level(n + 1);
    while (peek() && peek().t === "op" && LEVELS[n].includes(peek().v)) { i++; level(n + 1); }
  }
  function ternary(inThen) {
    level(0);
    if (!isOp("?")) return;
    if (inThen) fail('Put brackets around an "if" inside a "then" part: a?(b?c:d):e');
    i++; ternary(true);
    if (!isOp(":")) fail('"?" needs a ":" for the else part.');
    i++; ternary(false);
  }
  try {
    ternary();
    if (i < toks.length) fail(toks[i].v === ")" ? "There is a closing bracket too many." : `"${toks[i].raw || toks[i].v}" can't come${after()}.`);
  } catch (err) { return [err.message]; }
  return [];
}

/** The formula in words, for a formula that reads fine. `effects`: {id: name} for effect ids. Returns
   { text, ids } (ids: effect ids it mentions). */
function fxPlain(src, effects = {}) {
  const toks = fxTokens(src);
  const stat = Object.fromEntries(fxStats().map(([w, l]) => [w, l.replace(/ \(.*\)$/, "")]));
  const who = { "@": "the user's", "#": "the target's" };
  const ids = new Set();
  const eff = (v) => { ids.add(v); return effects[v] ? `"${effects[v]}"` : `effect ${v}`; };
  const typeName = (v) => typeof buffLabel === "function" ? `"${buffLabel(Number(v))}" effects` : `effects of type ${v}`;
  const call = {
    sbuffidtier: a => `stacks of ${eff(a)} on the user`, tbuffidtier: a => `stacks of ${eff(a)} on the target`,
    sbuffidnumber: a => `value of ${eff(a)} on the user`, tbuffidnumber: a => `value of ${eff(a)} on the target`,
    sbuffidtime: a => `seconds×30 left of ${eff(a)} on the user`, tbuffidtime: a => `seconds×30 left of ${eff(a)} on the target`,
    sbufftypetier: a => `stacks of all ${typeName(a)} on the user`, tbufftypetier: a => `stacks of all ${typeName(a)} on the target`,
    sbufftypenumber: a => `total of all ${typeName(a)} on the user`, tbufftypenumber: a => `total of all ${typeName(a)} on the target`,
    getchance: a => `a ${a}% chance`, salivecount: () => "units alive on the user's side", talivecount: () => "units alive on the other side",
    enemyinrange: a => `enemies in range${a ? ` (${a})` : ""}`, enemyinfront: a => `enemies in front${a ? ` (${a})` : ""}`,
  };
  const words = { "|": "or", "&": "and", "=": "is", "<": "is under", "<=": "is at most", ">": "is over", ">=": "is at least",
                  "+": "+", "-": "−", "*": "×", "/": "÷", "%": "remainder" };
  const LEVELS = [["|"], ["&"], ["="], ["<", "<=", ">", ">="], ["+", "-"], ["*", "/", "%"]];
  let i = 0;
  const isOp = v => toks[i] && toks[i].t === "op" && toks[i].v === v;
  function primary() {
    const k = toks[i++];
    if (k.t === "num") return /^\$/.test(k.v) ? (k.v === "$1" ? "the base value" : `value ${k.v}`) : k.v;
    if (k.t === "var" && /^buff\d+$/.test(k.v)) return `stacks of ${eff(k.v.slice(4))} on ${k.side === "@" ? "the user" : "the target"}`;
    if (k.t === "var") return `${who[k.side]} ${stat[k.v] || k.v}`;
    if (k.t === "id") {
      if (!isOp("(")) return k.v === "true" ? "yes" : k.v === "false" ? "no" : k.raw;
      i++;
      const args = [];
      if (!isOp(")")) { args.push(ternary()); while (isOp(",")) { i++; args.push(ternary()); } }
      i++;
      return call[k.v] ? call[k.v](...args) : `${k.raw}(${args.join(", ")})`;
    }
    if (k.v === "(") { const x = ternary(); i++; return `(${x})`; }
    if (k.v === "-") return "−" + primary();
    return k.v;
  }
  function level(n) {
    if (n >= LEVELS.length) return primary();
    let x = level(n + 1);
    while (toks[i] && toks[i].t === "op" && LEVELS[n].includes(toks[i].v)) { const op = toks[i++].v; x = `${x} ${words[op]} ${level(n + 1)}`; }
    return x;
  }
  function ternary() {
    const c = level(0);
    if (!isOp("?")) return c;
    i++; const a = ternary(); i++; const b = ternary();
    return `if ${c} then ${a}, otherwise ${b}`;
  }
  try { return { text: ternary(), ids: [...ids] }; } catch (err) { return { text: "", ids: [] }; }
}

/** The reference shown under "All words": who is who, stats, functions, operators. */
function fxReference() {
  const table = (head, rows) => h("table", { class: "grid fx-ref" },
    h("tr", {}, ...head.map(x => h("th", {}, x))), ...rows.map(r => h("tr", {}, ...r.map((x, j) => h("td", {}, j ? x : h("code", {}, x))))));
  return h("div", {},
    table(["Write", "Means"], [
      ["@stat", "A stat of the skill's user (in a hit: the attacker)"],
      ["#stat", "A stat of the unit receiving it: the target, the unit hit, or the unit a filter is checking"],
      ["$1", "The base value passed in (in a damage formula: the damage)"],
      ["s... / t...", "Functions starting with s are about the user, with t about the target"]]),
    h("p", { class: "muted small" }, "In an effect that changes the damage its holder takes, @ is the holder and # the attacker. Numbers, true and false can be used as they are."),
    table(["Stat", "Means"], fxStats().map(([w, l]) => [w, l])),
    table(["Function", "Gives"], fxFunctions().map(([w, a, l]) => [`${w}(${a})`, l])),
    table(["Operator", "Means"], fxOperators()),
    h("p", { class: "muted small" }, "Examples: #life/#maxlife<0.5 (target under half HP) · tbuffidtier(459)=0?$1*1.2:$1 (20% more damage, not on elites or bosses) · GetChance(30)&@formation>=3"));
}

/** Insert panel and live check for one formula input. */
function formulaHelp(inp, ownEffects) {
  const status = h("div", { class: "doc fx-status" });
  const names = Object.fromEntries(ownEffects || []), asked = new Set();
  const show = () => {
    const probs = fxProblems(inp.value, typeof S !== "undefined" && S.meta ? S.meta.formula_words : null);
    status.className = "doc fx-status" + (probs.length ? " warn-text" : "");
    if (probs.length) { status.textContent = probs.join(" "); return; }
    const plain = fxPlain(inp.value, names);
    status.textContent = "Means: " + plain.text;
    const need = plain.ids.filter(id => !(id in names) && !asked.has(id));
    need.forEach(id => asked.add(id));
    if (need.length && typeof api === "function") api(`buffinfo?ids=${need.join(",")}`).then(res => {
      for (const id of need) {
        const r = res[id] || {};
        const from = [...new Set((r.givers || []).map(g => g.name).filter(Boolean))][0];
        names[id] = r.type !== undefined && r.type !== null ? buffLabel(r.type) + (from ? ` from ${from}` : "") : `effect ${id}`;
      }
      show();
    }).catch(() => {});
  };
  inp.addEventListener("input", show);
  show();
  const put = (text, back = 0) => {
    const a = inp.selectionStart ?? inp.value.length, b = inp.selectionEnd ?? a;
    inp.setRangeText(text, a, b, "end");
    if (back) inp.setSelectionRange(inp.selectionStart - back, inp.selectionStart - back);
    inp.focus();
    inp.dispatchEvent(new Event("input"));
  };
  let panel = null;
  const build = () => {
    const who = h("select", {}, h("option", { value: "#" }, "the unit receiving it"), h("option", { value: "@" }, "the user"));
    const stat = h("select", {}, ...fxStats().map(([w, l]) => h("option", { value: w }, l)));
    const fn = h("select", {}, ...fxFunctions().filter(f => f[1].startsWith("effect")).map(([w, , l]) => h("option", { value: w }, l)));
    const listId = "fx-effects-" + Math.random().toString(36).slice(2);
    const eff = h("input", { type: "text", list: listId, placeholder: "number", style: "width:120px" });
    const effects = h("datalist", { id: listId }, ...(ownEffects || []).map(([id, label]) => h("option", { value: id }, label)));
    const chance = h("input", { type: "number", min: "0", max: "100", value: "50", style: "width:64px" });
    const ops = [["+", "+"], ["-", "−"], ["*", "×"], ["/", "÷"], [">", ">"], ["<", "<"], [">=", "≥"], ["<=", "≤"], ["=", "="], ["&", "and"], ["|", "or"]];
    panel = h("div", { class: "fx-panel" },
      h("div", { class: "row" }, h("strong", {}, "Stat of"), who, stat, h("button", { class: "small", onclick: () => put(who.value + stat.value) }, "Insert")),
      h("div", { class: "row" }, h("strong", {}, "Effect"), fn, eff, effects,
        h("button", { class: "small", onclick: () => put(`${fn.value}(${eff.value.trim() || "0"})`) }, "Insert")),
      h("div", { class: "row" }, h("strong", {}, "Chance"), chance, "%",
        h("button", { class: "small", onclick: () => put(`GetChance(${chance.value || 0})`) }, "Insert")),
      h("div", { class: "row" }, h("strong", {}, "Join"),
        ...ops.map(([v, l]) => h("button", { class: "small", title: v, onclick: () => put(v) }, l)),
        h("button", { class: "small", onclick: () => put("()", 1) }, "( )"),
        h("button", { class: "small", title: "condition ? then : else", onclick: () => put("?:", 1) }, "if … then … else"),
        h("button", { class: "small", title: "$1", onclick: () => put("$1") }, "base value")),
      h("details", {}, h("summary", {}, "All words and rules"), fxReference()));
    status.after(panel);
  };
  const toggle = h("button", { class: "small", title: "Words a formula can use, and buttons to insert them", onclick: () => {
    if (!panel) build(); else panel.hidden = !panel.hidden;
  } }, "Help");
  return { toggle, status };
}
