/* Mod Studio: story effects (after scenes.js). Previews of every effect and look, pickers for values that are game
   codes (animated effects, credits, montage pictures, the shooting scene), the Look dialog and the radio (call) box. */
"use strict";

const fxUrl = (code) => `/api/scene-effect?code=${encodeURIComponent(code)}`;
const creditsUrl = (name) => `/api/scene-credits?name=${encodeURIComponent(name)}`;
// effects listed only when a line already has them: the same things are set per character in Look, or by the name
const SET_ELSEWHERE = { move: "Look", speaker_shake: "Look", radio_box: "Look", name_cue: "the speaker's name" };
// the game's own values, kept and not shown; the shooting scene's poses and timings belong to its one Live2D character
const FIXED_PARAMS = { password: ["code"], shooting: ["path", "shootingCount", "picturename", "manualCount", "waitMotion", "shootMotion", "gunShootMotion", "gunWaitMotion", "audio", "tween"] };
const START_VALUE = { credits2: (cat) => (cat.credits[0] || {}).id, choice_look: () => "BranchLabel" };   // values that can't be left empty
const pairOf = (x, k) => (x && x.value && x.value.pairs || []).find(p => p[0] === k)?.[1] ?? "";

// ------------------------------------------------------------------ the speaker's looks (radio and shake live on the line)

/** Character k's looks; the speaker's radio box and shake are kept on the line (written next to the name, as the game does). */
function looksOf(l, k) {
  const c = (l.stage || [])[k];
  const marks = (c && c.marks || []).map(m => typeof m === "string" ? { id: m } : m);
  if (k !== l.speaking) return marks;
  return [...(l.radio ? [{ id: "radio" }] : []), ...(l.shake ? [l.shake === true ? { id: "shake" } : { id: "shake", value: String(l.shake) }] : []), ...marks];
}

function setLooks(l, k, marks) {
  const c = l.stage[k];
  if (k === l.speaking) {
    const r = marks.find(m => effId(m) === "radio"), s = marks.find(m => effId(m) === "shake");
    l.radio = !!r;
    l.shake = s ? (s.value ? s.value : true) : false;
    marks = marks.filter(m => m !== r && m !== s);
  }
  c.marks = marks;
}

/** Changes who speaks; radio box and shake stay with the character they were set for. */
function setSpeaking(l, k) {
  const old = l.speaking;
  if (old >= 0 && l.stage[old]) { const m = looksOf(l, old); l.radio = false; l.shake = false; l.speaking = -1; setLooks(l, old, m); }
  else { l.radio = false; l.shake = false; }
  l.speaking = k;
  if (k >= 0 && l.stage[k]) setLooks(l, k, l.stage[k].marks || []);
}

/** A character on the stage: the picture, or the picture inside the radio frame. */
function charNode(c, k, l, fxs, opts = {}) {
  const marks = looksOf(l, k), ids = marks.map(effId);
  const val = (id) => { const m = marks.find(x => effId(x) === id); return m && typeof m.value === "string" ? m.value : ""; };
  const speaker = k === l.speaking;
  const on = (speaker || ids.includes("lit") || ids.includes("lit2")) && !ids.includes("dark") && !fxs.includes("all_dark");
  const radio = ids.includes("radio") || (speaker && fxs.includes("radio_box"));
  const cls = "sc-char" + (on ? " lit" : "") + (ids.includes("grey") ? " grey" : "") + (ids.includes("shake") ? " shake" : "") + (radio ? " sc-radio" : "");
  const img = h("img", { src: faceUrl(c.code, c.face), alt: "", loading: "lazy" });
  img.onerror = () => {                   // a name the game has no picture for (it shows nobody there either)
    const ph = h("div", { class: img.className + " sc-nopic", title: `The game has no picture for ${c.code}` }, c.code);
    ph.style.transform = img.style.transform;
    if (opts.onclick) ph.addEventListener("click", opts.onclick);
    img.replaceWith(ph);
  };
  const node = radio ? h("div", { class: cls, title: opts.title }, h("div", { class: "sc-radio-win" }, img)) : Object.assign(img, { className: cls });
  if (!radio && opts.title) node.title = opts.title;
  if (opts.onclick) node.addEventListener("click", opts.onclick);
  const [x, y] = String(val("move") || val("move_small") || (speaker && fxs.includes("move") ? opts.moveCue : "") || "0,0").split(",").map(Number);
  node.style.transform = `translate(${(x || 0) / 19.2}cqw, ${-(y || 0) / 19.2}cqw) scale(${+val("scale") || 1})`;   // game pixels: 1920 across the stage
  if (!radio && opts.count) faceInfo(c.code).then(info => placeChar(node, (info.place || [])[c.face || 0], k, opts.count)).catch(() => {});
  return node;
}

// where the game draws a face (AVGPicController): a square of 1024 x scale game pixels, centred 320 below the
// middle of a 1920 x 1080 screen, at x 0 alone or -271 / 371 for a pair; 1cqw = 19.2 game pixels
const PIC_X = { 1: [0], 2: [-271, 371] }, PIC_Y = -320;
function placeChar(node, p, k, count) {
  if (!p) return;
  const side = 1024 * (p.scale || 1.4), [ox, oy] = p.offset || [0, 0];
  const cx = (PIC_X[count] || [-480, 0, 480])[k] ?? 0, cy = PIC_Y + oy;
  const left = 960 + cx + ox - side / 2 + p.box[0] * side, top = 540 - cy - side / 2 + p.box[1] * side;
  Object.assign(node.style, { position: "absolute", left: left / 19.2 + "cqw", top: top / 19.2 + "cqw",
    width: p.box[2] * side / 19.2 + "cqw", height: p.box[3] * side / 19.2 + "cqw", maxWidth: "none", transformOrigin: "50% 100%" });
  node.classList.add("placed");
}

// ------------------------------------------------------------------ previews

/** A small stage for previews: the line's background and characters (or samples), with these effects. */
function demoStage(cat, ctx, effects) {
  const l = Object.assign({ stage: [], speaking: -1, name: "", text: [] }, ctx.line || {}, { effects });
  const fxs = effects.map(effId);
  const chars = (l.stage || []).filter(c => c && c.code);
  const words = (l.text || []).filter(r => r.t).map(r => r.t).join("").slice(0, 90) || "What the line says…";
  const moveCue = pairless(effects.find(x => effId(x) === "move"));
  const choices = (l.choices || []).length ? l.choices : fxs.some(f => ["tips", "choice_look", "choice_mark"].includes(f)) ? ["First choice", "Second choice"] : [];
  const labels = fxs.includes("choice_look") || fxs.includes("choice_mark") || l.choice_style === "t";
  const tip = effects.find(x => effId(x) === "tips"), name = effects.find(x => effId(x) === "name_cue");
  const stage = h("div", { class: "sc-stage sc-demo" + (ctx.big ? "" : " sc-mid") },
    ctx.bg ? h("img", { class: "sc-bg", src: bgUrl(ctx.bg), alt: "" }) : h("div", { class: "sc-bg sc-demo-bg" }),
    h("div", { class: "sc-chars n" + Math.min(chars.length, 3) }, chars.map((c, k) => charNode(c, k, l, fxs, { moveCue, count: chars.length }))),
    tip && pairless(tip) ? h("div", { class: "sc-tip" }, pairless(tip)) : null,
    h("div", { class: "sc-box" + (fxs.includes("frame") ? " framed" : "") + (fxs.includes("narrator") ? " narrator" : "") + (fxs.includes("hide_box") ? " gone" : "") },
      (name && pairless(name)) || l.name ? h("div", { class: "sc-who" }, (name && pairless(name)) || l.name) : null,
      h("div", { class: "sc-words" }, words),
      choices.map((c, n) => h("div", { class: "sc-choice" + (labels ? " label" : "") }, `${labels ? "" : `${n + 1}. `}${String(c).replace(/<[^<>]*>/g, "").replace(/\+/g, " ")}`))));
  for (const look of ctx.looks || []) stage.classList.add("fx-" + look);
  return stage;
}
const pairless = (x) => x && typeof x.value === "string" ? x.value : "";

/** Plays effects (or one character's looks, with opts.char) on a stage built by demoStage or the card. */
function playOn(stage, effects, cat, opts = {}) {
  stage.querySelectorAll(".sc-ov").forEach(o => o.remove());
  const bg = stage.querySelector(".sc-bg"), box = stage.querySelector(".sc-box"), chars = [...stage.querySelectorAll(".sc-chars > *")];
  const layer = stage.querySelector(".sc-chars");
  const ov = (style, ...kids) => { const o = h("div", { class: "sc-ov" }, ...kids); Object.assign(o.style, style); stage.append(o); return o; };
  const anim = (el, frames, o) => el && el.animate(frames, typeof o === "number" ? { duration: o, fill: "forwards" } : Object.assign({ fill: "forwards" }, o));
  const secs = (v, d, max = 4) => Math.min(max, Math.max(0.2, parseFloat(String(v || "").replace(",", ".")) || d)) * 1000;
  const fade = (colour, frames, ms) => anim(ov({ background: colour }), frames, ms);
  const shake = (el, px, ms, times) => anim(el, [0, 1, 2, 3, 4].map(n => ({ transform: (el.style.transform || "") + (n % 4 ? ` translate(${(n % 2 ? -1 : 1) * px}px, ${(n === 2 ? -1 : 1) * px / 2}px)` : "") })),
    { duration: ms, iterations: times, fill: "none" });
  const note = (text) => ov({ inset: "auto 4% auto auto", top: "4%", padding: "2px 8px", background: "rgba(0,0,0,.7)", borderRadius: "4px", fontSize: "12px" }, text);
  const flash = (img, style) => ov(Object.assign({ background: "none" }, style), img);
  const fxImg = (code, how) => {
    const info = (cat.fx_codes || []).find(f => f.id === code) || {};
    const img = h("img", { class: "sc-fx-ov move-" + (info.motion || "still"), src: fxUrl(code), alt: "" });
    img.onerror = () => img.replaceWith(h("div", { class: "sc-fx-ov none" }, `✨ ${info.name || code}`));
    const o = flash(img, { mixBlendMode: info.motion === "still" ? "normal" : "screen" });
    anim(o, how === "out" ? [{ opacity: 1 }, { opacity: 0 }] : [{ opacity: 0 }, { opacity: info.motion === "still" ? .9 : 1 }], how === "out" ? 1500 : 500);
    return o;
  };
  const speaker = chars[opts.speaking ?? -1];
  for (const x of effects) {
    const id = effId(x), v = pairless(x);
    if (opts.char !== undefined) {           // a character's looks
      const el = chars[opts.char];
      if (!el) continue;
      if (id === "shake") shake(el, 3 + (+v || 2), 300, 3);
      if (id === "fade_in") anim(el, [{ opacity: 0 }, { opacity: 1 }], secs(v, 1));
      if (id === "fade_out") anim(el, [{ opacity: 1 }, { opacity: 0 }], secs(v, 1));
      continue;
    }
    switch (id) {
      case "fade_in_black": case "black": fade("#000", [{ opacity: 1 }, { opacity: 0 }], 1400); break;
      case "through_black": fade("#000", [{ opacity: 0 }, { opacity: 1 }, { opacity: 0 }], 1400); break;
      case "fade_in_white": fade("#fff", [{ opacity: 1 }, { opacity: 0 }], 1400); break;
      case "through_white": case "white3": case "white4": fade("#fff", [{ opacity: 0 }, { opacity: 1 }, { opacity: 0 }], 900); break;
      case "white_flash": anim(ov({ background: "#fff" }), [{ opacity: 0 }, { opacity: 1 }, { opacity: 0 }], { duration: 220, iterations: 2 }); break;
      case "dots_in": case "dots_out": {
        const dots = ov({ background: "radial-gradient(circle, #000 0 45%, transparent 47%) 0 0 / 16px 16px" });
        const full = ov({ background: "#000" });
        const forward = id === "dots_in";
        anim(dots, forward ? [{ opacity: 0 }, { opacity: 1 }, { opacity: 1 }] : [{ opacity: 1 }, { opacity: 1 }, { opacity: 0 }], 1400);
        anim(full, forward ? [{ opacity: 0 }, { opacity: 0, offset: .5 }, { opacity: 1 }] : [{ opacity: 1 }, { opacity: 0, offset: .5 }, { opacity: 0 }], 1400);
        break;
      }
      case "bg_slow": anim(bg, [{ opacity: 0 }, { opacity: 1 }], 2500); break;
      case "wake": case "wake2": anim(ov({ background: "#000" }), [{ clipPath: "inset(0 0 0 0)" }, { clipPath: "inset(30% 0 30% 0)", offset: .5 }, { clipPath: "inset(50% 0 50% 0)" }], 1800); break;
      case "memory": case "night": case "night_small": stage.classList.add(id === "memory" ? "fx-memory" : "fx-night"); break;
      case "tint_off": stage.classList.add("fx-night"); setTimeout(() => stage.classList.remove("fx-night", "fx-memory"), 700); break;
      case "scratch": anim(ov({ background: "repeating-linear-gradient(0deg, rgba(255,255,255,.18) 0 1px, transparent 1px 4px), repeating-linear-gradient(90deg, rgba(0,0,0,.25) 0 2px, transparent 2px 37px)" }),
        [{ opacity: .9, transform: "translateY(0)" }, { opacity: .4, transform: "translateY(3px)" }, { opacity: .9, transform: "translateY(-2px)" }], { duration: 160, iterations: 12 }); break;
      case "stretch": anim(layer, [{ transform: "scaleX(1)" }, { transform: "scaleX(1.3)" }, { transform: "scaleX(1)" }], { duration: 450, fill: "none" });
        anim(bg, [{ transform: "scaleX(1)" }, { transform: "scaleX(1.2)" }, { transform: "scaleX(1)" }], { duration: 450, fill: "none" }); break;
      case "sparks": case "sparks_off": case "sparks_off2": {
        const s = ov({ background: "radial-gradient(circle at 20% 30%, #ffcc66 0 2px, transparent 3px), radial-gradient(circle at 70% 55%, #ffaa33 0 2px, transparent 3px), radial-gradient(circle at 45% 75%, #fff2a8 0 1.5px, transparent 2.5px), radial-gradient(circle at 85% 20%, #ffcc66 0 2px, transparent 3px)" });
        anim(s, [{ opacity: .3, transform: "translateY(0)" }, { opacity: 1, transform: "translateY(-6px)" }], { duration: 300, iterations: 8, direction: "alternate" });
        if (id !== "sparks") anim(s, [{ opacity: 1 }, { opacity: 0 }], { duration: 1500, composite: "add" });
        break;
      }
      case "effect": if (pairOf(x, "code")) fxImg(pairOf(x, "code")); break;
      case "effect_clear": if (pairOf(x, "code")) fxImg(pairOf(x, "code"), "out"); break;
      case "close_effects": fxImg((opts.started || [])[0] || "CJ_rain", "out"); break;
      case "flames_out": fxImg("CJ_fire", "out"); break;
      case "snow": anim(ov({ background: "radial-gradient(circle, #fff 0 1.5px, transparent 2px) 0 0 / 23px 29px, radial-gradient(circle, #fff 0 1px, transparent 1.5px) 7px 11px / 31px 37px" }),
        [{ backgroundPosition: "0 0, 7px 11px" }, { backgroundPosition: "12px 120px, 0 160px" }], { duration: 3000, iterations: 2, easing: "linear" }); break;
      case "montage": {
        const pics = [...String(pairOf(x, "CG")).split(",").filter(n => /^\d+$/.test(n.trim())).map(n => bgUrl((cat.profiles || [])[+n] || "")),
                      ...picGroups(pairOf(x, "Pic")).flat().map(c => faceUrl(c.code, c.face))];
        if (!pics.length) { note("Add story pictures or characters to see them flash past"); break; }
        const img = h("img", { class: "sc-bg", src: pics[0], alt: "" });
        const o = flash(img, { background: "#000" });
        const step = Math.max(150, 1000 / (+pairOf(x, "rate") || 10));
        let n = 0;
        const t = setInterval(() => { n++; if (n * step > Math.min(4000, secs(pairOf(x, "duration"), 5, 6))) { clearInterval(t); o.remove(); return; } img.src = pics[n % pics.length]; }, step);
        break;
      }
      case "pan": anim(bg, [{ transform: "scale(1.15) translateX(4%)" }, { transform: "scale(1.15) translateX(-4%)" }], { duration: 2500, fill: "none" }); break;
      case "run": anim(stage.querySelector(".sc-chars"), [{ transform: "translateY(0)" }, { transform: "translateY(-3%)" }, { transform: "translateY(0)" }], { duration: 300, iterations: 6, fill: "none" });
        anim(bg, [{ transform: "scale(1.05) translateY(0)" }, { transform: "scale(1.05) translateY(-1.5%)" }, { transform: "scale(1.05) translateY(0)" }], { duration: 300, iterations: 6, fill: "none" }); break;
      case "gunfire": for (let k = 0; k < 6; k++) {
        const o = ov({ background: `radial-gradient(circle at ${15 + Math.random() * 70}% ${20 + Math.random() * 50}%, #fff6c0 0 3%, #ffb020aa 6%, transparent 14%)`, opacity: 0 });
        anim(o, [{ opacity: 0 }, { opacity: 1 }, { opacity: 0 }], { duration: 120, delay: k * 180 });
      } break;
      case "shake": case "shake1": shake(stage, 4, 350, 2); break;
      case "shake_strong": shake(stage, 7, 250, 5); break;
      case "shake_custom": shake(stage, Math.max(1, (+pairOf(x, "range") || 8) / 2), 120, Math.ceil(secs(pairOf(x, "duration"), 1) / 120)); break;
      case "zoom": {
        const px = +pairOf(x, "pivot_x") || .5, py = +pairOf(x, "pivot_y") || .5, sc = +pairOf(x, "scale") || 1.2, ms = (+pairOf(x, "duration") || 0) * 1000;
        bg.style.transformOrigin = `${px * 100}% ${(1 - py) * 100}%`;
        anim(bg, [{ transform: "scale(1)" }, { transform: `scale(${sc})` }], Math.max(300, Math.min(4000, ms)));
        break;
      }
      case "pictures_shake": case "pictures_shake2": chars.forEach(el => shake(el, 4, 300, 3)); break;
      case "speaker_shake": if (speaker) shake(speaker, 3 + (+v || 2), 300, 3); else note("Shakes the speaker (nobody speaks here)"); break;
      case "pictures_late": chars.forEach(el => anim(el, [{ opacity: 0 }, { opacity: 0, offset: .6 }, { opacity: 1 }], 900)); break;
      case "pictures_fade": chars.forEach(el => anim(el, [{ opacity: 0 }, { opacity: 1 }], secs(v, 1))); break;
      case "move": if (speaker) anim(speaker, [{ transform: "none" }, { transform: speaker.style.transform }], 600); break;
      case "wait_text": anim(box, [{ opacity: 0 }, { opacity: 0, offset: .95 }, { opacity: 1 }], secs(v, 1)); note(`The text waits ${v || 1} s`); break;
      case "wait": case "wait_typo": {
        const bar = ov({ inset: "0 0 auto 0", height: "4px", background: "#00ccff", transformOrigin: "left" });
        anim(bar, [{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }], secs(v, 1, 6));
        note(id === "wait" ? `Waits ${v || "a moment"}${v ? " s" : ""} before going on` : "Misspelt wait: the game probably ignores it");
        break;
      }
      case "sound_more": case "sound2": case "sound3": case "sound_old":
        note(v ? `♪ ${v}` : "♪ pick a sound");
        if (v && cat.listen && v !== "Stop_AVG_loop" && opts.sound !== false) new Audio(soundUrl("sounds", v)).play().catch(() => {});
        break;
      case "credits": case "credits2": {
        const roll = h("div", { class: "sc-roll" }, ...["Girls' Frontline", "", "Story", "Art", "Music", "", "Thank you for playing"].map(t => h("div", {}, t || " ")));
        const o = ov({ background: "#000", overflow: "hidden" }, roll);
        if (id === "credits2" && v) {
          const vid = h("img", { class: "sc-bg", src: creditsUrl(v), alt: "" });
          vid.onload = () => roll.replaceWith(vid);
        }
        anim(roll, [{ transform: "translateY(100%)" }, { transform: "translateY(-100%)" }], { duration: 4000, fill: "none" });
        anim(o, [{ opacity: 1 }, { opacity: 1, offset: .9 }, { opacity: 0 }], 5000);
        break;
      }
      case "seagulls": {
        const birds = ov({ background: "none", fontSize: "18px", color: "#222" }, h("div", { class: "sc-birds" }, "︶  ︶   ︶"));
        anim(birds.firstChild, [{ transform: "translate(-30%, 40%)" }, { transform: "translate(110%, 10%)" }], { duration: 2500, fill: "none" });
        note("Chapter 0-4's own animation");
        break;
      }
      case "password": ov({ background: "rgba(0,0,0,.55)", display: "flex", alignItems: "center", justifyContent: "center" },
        h("div", { class: "sc-pw" }, h("div", {}, "Enter the password"), h("div", { class: "sc-pw-box" }, "_ _ _ _"), h("div", { class: "muted small" }, "1 2 3 4 5 6 7 8 9 0"))); break;
      case "shooting": {
        const bgn = pairOf(x, "bgnum"), who = pairOf(x, "picturename");
        const o = ov({ background: "#000" }, bgn && (cat.profiles || [])[+bgn] ? h("img", { class: "sc-bg", src: bgUrl(cat.profiles[+bgn]), alt: "" }) : null,
          who ? h("img", { class: "sc-char lit", src: faceUrl(who, 0), alt: "", style: "position:absolute;left:30%;bottom:0;height:90%" }) : null,
          h("div", { class: "sc-sight" }));
        anim(o.lastChild, [{ transform: "translate(-40px, 10px)" }, { transform: "translate(30px, -10px)" }, { transform: "translate(0, 0)" }], 1500);
        break;
      }
      case "other": note(`The game's tag <${x.tag || "?"}>: no preview`); break;
      default: break;                 // shown by how the stage is drawn (darker, radio box, text box styles...)
    }
  }
}

/** Effects started on lines before i and not ended yet (codes of animated effects). */
function startedBefore(e, i) {
  const on = [];
  for (let k = 0; k < Math.min(i, e.lines.length); k++) {
    for (const x of e.lines[k].effects || []) {
      const id = effId(x), code = pairOf(x, "code");
      if (id === "effect" && code) { const base = code.replace(/_destroy$/i, ""); if (base !== code) on.splice(on.indexOf(base) >>> 0, 1); else if (!on.includes(code)) on.push(code); }
      if (id === "effect_clear" && code) on.splice(on.indexOf(code) >>> 0, 1);
      if (id === "close_effects") on.length = 0;
    }
  }
  return on;
}

// ------------------------------------------------------------------ pickers for game codes

function fxThumb(r) {
  const img = h("img", { class: "sc-fx-thumb move-" + (r.motion || "still"), src: fxUrl(r.id), loading: "lazy", alt: "" });
  img.onerror = () => img.replaceWith(h("div", { class: "sc-fx-thumb none" }, "✨"));
  return h("div", { class: "sc-fx-frame" }, img);
}

async function pickFxCode(opts = {}) {
  const cat = await sceneCatalog();
  const started = opts.started || [];
  const items = opts.clear ? [...cat.fx_codes.filter(f => started.includes(f.id)), ...cat.fx_codes.filter(f => !started.includes(f.id))] : cat.fx_codes;
  const got = await scenePicker(opts.clear ? "Pick the animated effect to end" : "Pick an animated effect", items, {
    grid: true, thumb: fxThumb,
    help: opts.clear ? "Effects started on earlier lines come first." : "The game's effect animations, most used first. Moving ones show a few seconds of their video; the others a picture made from their own particles.",
  });
  return got ? got.id : null;
}

async function pickCredits() {
  const cat = await sceneCatalog();
  const got = await scenePicker("Pick the credits or video", cat.credits, {
    grid: true, help: "Credits rolls and videos the game's stories play. Videos show a few seconds of themselves; rolls show a title card.",
    thumb: (r) => { const img = h("img", { class: "sc-fx-thumb", src: creditsUrl(r.id), loading: "lazy", alt: "" });
      img.onerror = () => img.replaceWith(h("div", { class: "sc-fx-thumb none" }, "🎬 credits roll")); return h("div", { class: "sc-fx-frame" }, img); },
  });
  return got ? got.id : null;
}

/** "[A(0)&B(1)],[C(0)]" <-> [[{code, face}...]...] */
function picGroups(s) {
  return [...String(s || "").matchAll(/\[([^\]]*)\]/g)].map(m => m[1].split("&").map(p => /^(.*)\((\d+)\)$/.exec(p.trim())).filter(Boolean).map(m2 => ({ code: m2[1], face: +m2[2] })));
}
const picText = (groups) => groups.filter(g => g.length).map(g => `[${g.map(c => `${c.code}(${c.face})`).join("&")}]`).join(",");

function chosenChip(img, label, change, clear) {
  return h("span", { class: "sc-chosen" }, img, h("span", {}, label), h("button", { class: "small", onclick: change }, "Change…"), clear ? h("button", { class: "small", title: "Remove", onclick: clear }, "✕") : null);
}

/** Editors for values that are game codes: (value, set, cat, ctx, redraw) -> element. */
const CODE_EDITORS = {
  "effect.code": (v, set, cat, ctx, redraw) => fxCodeChip(v, set, cat, redraw, {}),
  "effect_clear.code": (v, set, cat, ctx, redraw) => fxCodeChip(v, set, cat, redraw, { clear: true, started: ctx.started }),
  "montage.CG": (v, set, cat, ctx, redraw) => {
    const nums = String(v || "").split(",").map(n => n.trim()).filter(n => /^\d+$/.test(n));
    return h("span", { class: "row wrap" }, ...nums.map((n, k) => h("span", { class: "sc-chosen" },
      h("img", { src: bgUrl(cat.profiles[+n] || ""), alt: "" }),
      h("button", { class: "small", title: "Remove", onclick: () => { nums.splice(k, 1); set(nums.join(",")); redraw(); } }, "✕"))),
      h("button", { class: "small", onclick: async () => { const b = await pickBackground(); if (!b) return; nums.push(String(cat.profiles.indexOf(b))); set(nums.join(",")); redraw(); } }, "+ Add a picture"));
  },
  "montage.Pic": (v, set, cat, ctx, redraw) => {
    const groups = picGroups(v);
    const save = () => { set(picText(groups)); redraw(); };
    return h("div", {}, ...groups.map((g, k) => h("div", { class: "row wrap" }, h("span", { class: "muted small" }, `Flash ${k + 1}:`),
      ...g.map((c, j) => h("span", { class: "sc-chosen" }, h("img", { src: faceUrl(c.code, c.face), alt: "" }), nameOf(cat, c.code),
        h("button", { class: "small", title: "Remove", onclick: () => { g.splice(j, 1); save(); } }, "✕"))),
      g.length < 4 ? h("button", { class: "small", onclick: async () => { const p = await pickPortrait(null); if (p) { g.push({ code: p.code, face: p.face }); save(); } } }, "+ Character") : null)),
      h("button", { class: "small", onclick: async () => { const p = await pickPortrait(null); if (p) { groups.push([{ code: p.code, face: p.face }]); save(); } } }, "+ Another flash"));
  },
  "password.errormsg": (v, set, cat, ctx, redraw) => {
    const tries = String(v || "").split(";").filter(Boolean).map(t => { const m = /^(\d+)'(.*)$/.exec(t); return m ? m[2] : t; });
    const save = () => set(tries.map((t, k) => `${k + 1}'${t}`).join(";"));
    return h("div", {}, ...tries.map((t, k) => {
      const inp = h("input", { type: "text", class: "wide" });
      inp.value = t;
      inp.addEventListener("input", () => { tries[k] = inp.value.replace(/[;']/g, ""); save(); });
      return h("div", { class: "row" }, h("span", { class: "muted small" }, `Wrong try ${k + 1}:`), inp,
        h("button", { class: "small", onclick: () => { tries.splice(k, 1); save(); redraw(); } }, "✕"));
    }), h("button", { class: "small", onclick: () => { tries.push("Wrong password"); save(); redraw(); } }, "+ Message for another wrong try"));
  },
  "shooting.picturename": (v, set, cat, ctx, redraw) => chosenChip(v ? h("img", { src: faceUrl(v, 0), alt: "" }) : null, v ? nameOf(cat, v) : "nobody yet",
    async () => { const p = await pickPortrait(v ? { code: v, face: 0 } : null); if (p) { set(p.code); redraw(); } }),
  "shooting.bgnum": (v, set, cat, ctx, redraw) => chosenChip(cat.profiles[+v] ? h("img", { src: bgUrl(cat.profiles[+v]), alt: "" }) : null, cat.profiles[+v] || "none yet",
    async () => { const b = await pickBackground(); if (b) { set(String(cat.profiles.indexOf(b))); redraw(); } }),
  "credits2": (v, set, cat, ctx, redraw) => chosenChip(null, v ? (cat.credits.find(c => c.id === v)?.name || v) : "none yet",
    async () => { const c = await pickCredits(); if (c) { set(c); redraw(); } }),
  "choice_look": (v, set) => { const o = { v: v || "BranchLabel" }; set(o.v); return selectInput(o, "v", { BranchLabel: "Labels (the game's label look)", ...(v && v !== "BranchLabel" ? { [v]: `${v} (kept as it is)` } : {}) }, { text: true, onChange: () => set(o.v) }); },
};

function fxCodeChip(v, set, cat, redraw, opts) {
  const info = cat.fx_codes.find(f => f.id === v);
  return chosenChip(v ? fxThumb(info || { id: v }) : null, info ? info.name : v || "none yet",
    async () => { const c = await pickFxCode(opts); if (c) { set(c); redraw(); } });
}

// ------------------------------------------------------------------ value editors and the effects / looks dialogs

const KIND_HINT = { timing: "optional timing, e.g. 0,5", seconds: "seconds", number: "a number", opt: "optional", text: "" };

/** An input with the game's own values as suggestions. */
function suggestInput(value, onInput, suggestions, placeholder) {
  const id = "sg" + Math.random().toString(36).slice(2);
  const el = h("input", { type: "text", list: id, placeholder: placeholder || "" });
  el.value = value ?? "";
  el.addEventListener("input", () => onInput(el.value));
  return h("span", { class: "sc-sugg" }, el, h("datalist", { id }, (suggestions || []).map(v => h("option", { value: v }))));
}

function slider(value, min, max, step, onInput, label) {
  const r = h("input", { type: "range", min, max, step }), n = h("input", { type: "number", min, max, step, class: "sc-num" });
  r.value = n.value = value;
  r.addEventListener("input", () => { n.value = r.value; onInput(r.value); });
  n.addEventListener("input", () => { r.value = n.value; onInput(n.value); });
  return h("label", { class: "row sc-slider" }, h("span", { class: "muted small" }, label), r, n);
}

/** The value editor for an effect or mark; x.value changes in place, changed() after each change, redraw() to rebuild. */
function valueEditor(spec, x, cat, opts = {}) {
  const prefix = opts.marks ? "mark:" : "", changed = opts.changed || (() => {}), redraw = opts.redraw || changed;
  const sugg = cat.values[prefix + x.id] || [];
  const ctx = opts.ctx || {};
  if (["", "pair"].includes(spec.kind)) return null;
  if (opts.marks && (x.id === "move" || x.id === "move_small")) {
    const [ax, ay] = String(x.value || "0,0").split(",").map(Number);
    const xy = [ax || 0, ay || 0];
    const set = (k) => (v) => { xy[k] = +v || 0; x.value = `${xy[0]},${xy[1]}`; changed(); };
    return h("div", {}, slider(xy[0], -960, 960, 10, set(0), "Across"), slider(xy[1], -540, 540, 10, set(1), "Up"));
  }
  if (opts.marks && x.id === "scale") return slider(x.value || "1", 0.3, 2.5, 0.05, (v) => { x.value = String(v); changed(); }, "Size");
  if (!opts.marks && CODE_EDITORS[x.id]) return CODE_EDITORS[x.id](typeof x.value === "string" ? x.value : "", (v) => { x.value = v; changed(); }, cat, ctx, redraw);
  if (spec.kind === "sound") {
    const label = h("span", {}, x.value || "none");
    return h("span", { class: "row" }, x.value && cat.listen ? listenButton("sounds", x.value) : null, label, h("button", { class: "small", onclick: async () => {
      const v = await pickSound("sounds");
      if (v) { x.value = v; changed(); redraw(); }
    } }, "Pick…"));
  }
  if (spec.kind === "params" || spec.kind === "nested") {
    if (!x.value || typeof x.value !== "object") x.value = { pairs: JSON.parse(JSON.stringify(cat.param_defaults[x.id] || [])), ...(spec.kind === "params" ? { end: true } : {}) };
    const fixed = FIXED_PARAMS[x.id] || [];
    const box = h("div", { class: "sc-params" });
    const versions = cat.values[x.id + ".whole"] || [];
    if (versions.length && !x.value.pairs.length) x.value.pairs = JSON.parse(JSON.stringify(versions[0]));
    const same = (a, b) => JSON.stringify(a.filter(p => fixed.includes(p[0]))) === JSON.stringify(b.filter(p => fixed.includes(p[0])));
    const version = versions.length ? (() => {
      const o = { v: String(Math.max(0, versions.findIndex(w => same(w, x.value.pairs)))) };
      return h("div", { class: "row" }, h("span", { class: "sc-param" }, "Version"), selectInput(o, "v", Object.fromEntries(versions.map((_, k) => [k, `The game's version ${k + 1}`])), { text: true, onChange: () => {
        const keep = x.value.pairs.filter(p => !fixed.includes(p[0]));
        x.value.pairs = [...JSON.parse(JSON.stringify(versions[+o.v])).filter(p => fixed.includes(p[0])), ...keep];
        draw(); changed();
      } }));
    })() : null;
    const draw = () => box.replaceChildren(...(version ? [version] : []), ...x.value.pairs.map((p, i) => fixed.includes(p[0]) ? null : h("div", { class: "row" },
      h("span", { class: "sc-param" }, cat.params[p[0]] || p[0]),
      CODE_EDITORS[`${x.id}.${p[0]}`] ? CODE_EDITORS[`${x.id}.${p[0]}`](p[1], (v) => { p[1] = v; changed(); }, cat, ctx, () => { draw(); changed(); })
        : suggestInput(p[1], v => { p[1] = v; changed(); }, cat.values[`${prefix}${x.id}.${p[0]}`]),
      h("button", { class: "small", title: "Remove", onclick: () => { x.value.pairs.splice(i, 1); draw(); changed(); } }, "✕"))).filter(Boolean),
      h("div", { class: "row" }, (() => {
        const known = [...new Set([...(cat.param_defaults[x.id] || []).map(p => p[0]), ...Object.keys(cat.values).filter(k => k.startsWith(`${prefix}${x.id}.`) && !/\.(all|whole)$/.test(k)).map(k => k.split(".").pop())])]
          .filter(n => !x.value.pairs.some(p => p[0] === n) && !fixed.includes(n));
        if (!known.length) return null;
        const sel = h("select", {}, known.map(n => h("option", { value: n }, cat.params[n] || n)));
        return h("span", { class: "row" }, sel, h("button", { class: "small", onclick: () => { x.value.pairs.push([sel.value, ""]); draw(); changed(); } }, "+ Add"));
      })()));
    draw();
    return box;
  }
  return suggestInput(typeof x.value === "string" ? x.value : "", v => { if (v === "" && spec.kind !== "text") delete x.value; else x.value = v; changed(); }, sugg, KIND_HINT[spec.kind] || "");
}

/** Pick a line's effects with their values; every one can be previewed on the line. The new list, or null. */
async function pickEffects(current, ctx = {}) {
  const cat = await sceneCatalog();
  const list = (current || []).map(x => typeof x === "string" ? { id: x } : JSON.parse(JSON.stringify(x)));
  const has = new Set(list.map(effId));
  return new Promise((resolve) => {
    let close;
    const holder = h("div", { class: "sc-fx-list" });
    const groups = {};
    for (const spec of cat.effects) if (!SET_ELSEWHERE[spec.id] || has.has(spec.id)) (groups[spec.group] ||= []).push(spec);
    const demo = (effects, slot, sound) => {
      const stage = demoStage(cat, ctx, effects);
      slot.replaceChildren(stage);
      requestAnimationFrame(() => playOn(stage, effects, cat, { speaking: ctx.line ? ctx.line.speaking : -1, started: ctx.started, sound }));
    };
    const row = (spec) => {
      const have = () => list.find(x => x.id === spec.id);
      const box = h("input", { type: "checkbox" });
      box.checked = !!have();
      const valueBox = h("div", { class: "sc-fx-value" }), slot = h("div", { class: "sc-fx-demo" });
      const preview = () => demo([have() || { id: spec.id, value: undefined }], slot, true);
      const showValue = () => valueBox.replaceChildren(have() ? valueEditor(spec, have(), cat, { ctx, changed: () => { if (slot.firstChild) demo([have()], slot, false); }, redraw: showValue }) || "" : "");
      box.addEventListener("change", () => {
        if (box.checked && !have()) list.push(START_VALUE[spec.id] ? { id: spec.id, value: START_VALUE[spec.id](cat) } : { id: spec.id });
        if (!box.checked) list.splice(list.indexOf(have()), 1);
        showValue();
        if (box.checked) preview();
      });
      showValue();
      return h("div", { class: "sc-fx-row" }, h("label", { class: "check" }, box, " ", h("b", {}, spec.name)),
        h("span", { class: "muted small" }, spec.desc + (SET_ELSEWHERE[spec.id] ? ` (Also set in ${SET_ELSEWHERE[spec.id]}; shown here because this line has it.)` : "")),
        h("button", { class: "small", title: "See it on this line", onclick: preview }, "▶ Preview"), valueBox, slot);
    };
    const others = () => list.filter(x => x.id === "other").map(x => h("div", { class: "sc-fx-row" },
      h("label", {}, "Tag ", suggestInput(x.tag, v => { x.tag = v; }, [])),
      h("span", { class: "muted small" }, "A tag the game wrote that the editor doesn't know; kept as it is."),
      h("button", { class: "small", onclick: () => { list.splice(list.indexOf(x), 1); draw(); } }, "Remove"),
      h("div", { class: "sc-fx-value" }, suggestInput(typeof x.value === "string" ? x.value : "", v => { x.value = v; }, [], "value"))));
    const all = h("div", { class: "sc-fx-all" });
    const draw = () => {
      const odd = others();
      holder.replaceChildren(...Object.entries(groups).flatMap(([g, specs]) => [h("h4", {}, g), ...specs.map(row)]),
        ...(odd.length ? [h("h4", {}, "Other"), ...odd] : []));
    };
    draw();
    close = openWide(h("h3", {}, "Effects for this line"),
      h("p", { class: "muted small" }, "They play when the line appears. ▶ Preview shows one on this line's picture; previews are close to the game's, not exact. How a character looks (position, size, radio box, shaking) is set in Look, from the speaker's name."),
      h("div", { class: "row" }, h("button", { class: "small", onclick: () => demo(list, all, true) }, "▶ Preview everything ticked"), all),
      holder,
      h("div", { class: "row" }, h("button", { class: "primary", onclick: () => { close(); resolve(list); } }, "OK"),
        h("button", { onclick: () => { close(); resolve(null); } }, "Cancel")));
  });
}

/** Character k's looks on line l with a live preview; done(changed) after. */
async function lookDialog(e, i, k, done) {
  const cat = await sceneCatalog();
  const l = e.lines[i], c = l.stage[k];
  const list = looksOf(l, k).map(m => JSON.parse(JSON.stringify(m)));
  const st = stateAt(e, i);
  let close;
  const view = h("div", { class: "sc-look-view" });
  const trial = () => {                       // the line as it would be with these looks
    const t = JSON.parse(JSON.stringify(l));
    setLooks(t, k, JSON.parse(JSON.stringify(list)));
    return t;
  };
  const show = (play) => {
    const t = trial();
    const stage = demoStage(cat, { line: t, bg: st.bg, looks: [...st.looks], big: true }, (l.effects || []).filter(x => ["all_dark", "frame", "narrator", "hide_box"].includes(effId(x))));
    stage.querySelectorAll(".sc-chars > *").forEach((n, j) => { if (j === k) n.classList.add("sc-focus"); });
    view.replaceChildren(stage);
    if (play) requestAnimationFrame(() => playOn(stage, list, cat, { char: k }));
  };
  const rows = h("div", { class: "sc-fx-list" });
  const draw = () => rows.replaceChildren(...cat.marks.filter(m => m.id !== "move_small" || list.some(x => x.id === "move_small")).map(spec => {
    const have = () => list.find(x => x.id === spec.id);
    const box = h("input", { type: "checkbox" });
    box.checked = !!have();
    const valueBox = h("div", { class: "sc-fx-value" });
    const showValue = () => valueBox.replaceChildren(have() ? valueEditor(spec, have(), cat, { marks: true, changed: () => show(false), redraw: showValue }) || "" : "");
    box.addEventListener("change", () => {
      if (box.checked && !have()) list.push(spec.id === "move" ? { id: "move", value: "0,0" } : spec.id === "scale" ? { id: "scale", value: "1.2" } : { id: spec.id });
      if (!box.checked) list.splice(list.indexOf(have()), 1);
      showValue(); show(["shake", "fade_in", "fade_out"].includes(spec.id) && box.checked);
    });
    showValue();
    return h("div", { class: "sc-fx-row" }, h("label", { class: "check" }, box, " ", h("b", {}, spec.name)), h("span", { class: "muted small" }, spec.desc),
      ["shake", "fade_in", "fade_out"].includes(spec.id) ? h("button", { class: "small", onclick: () => show(true) }, "▶ Preview") : h("span"), valueBox);
  }));
  draw();
  show(false);
  close = openWide(h("h3", {}, `How ${nameOf(cat, c.code)} is shown`),
    h("div", { class: "sc-look" }, view, rows),
    h("div", { class: "row" }, h("button", { class: "primary", onclick: () => { setLooks(l, k, list); close(); done(true); } }, "OK"),
      h("button", { onclick: () => { close(); done(false); } }, "Cancel")));
}
