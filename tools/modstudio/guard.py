"""Keeps a unit from being broken by accident in Mod Studio, without stopping anyone who means it.

Inner workings: the pieces that link a unit's skills to each other. One skill gives a marker effect and another
checks its stacks; the conditions and formulas that check it, watchers that cast the unit's other skills, and objects
that only hand out markers. The skill editor shows them locked unless Advanced editing is on. A helper skill (all it
does is pass markers around) is locked as a whole, and the unit's skill lists don't offer to remove it.

Save check: a save that brings in a problem (a missing piece, a hit or area effect without its timing, a formula
that can't be read, a marker that nothing in the unit gives any more) is put back unless the player picks Save
anyway.

History: each save keeps the rows it replaced (in studio_history next to the mods folder), so a unit or skill can go
back one save at a time or to how it was before its first save.
"""
import json
import re
import time

import skills
import studio as w

GUN_SKILLS = ("normal_attack", "skill1", "skill2", "passive_skill", "dynamic_passive_skill")
_BUFF_IN_FORMULA = re.compile(r"(?:s|t)buffid(?:tier|number|time)\((\d+)\)")
GIVE_FIELDS = {"skill": ("buff_id_self", "buff_id_target"), "creations": ("buff_id",),
               "hurts": ("buff_id_target", "buff_id_self", "range_buff_target", "range_buff_self")}


def _ids(v):
    return {str(x) for x in skills._ids(v)}


# ---------------------------------------------------------------------------- kits

def gun_groups(row):
    out = set()
    for f in GUN_SKILLS:
        out |= {int(x) for x in skills._ids(row.get(f))}
    return out


def _kit_index():
    """{skill group: every skill group of the units that have it}."""
    idx = {}
    for g in w.world_table("gun"):
        gs = gun_groups(g)
        for x in gs:
            idx.setdefault(x, set()).update(gs)
    return idx


def expand(groups):
    """groups plus the skills they cast through watchers or hand out through effects (a counter skill a watcher
    casts is part of the unit's kit too)."""
    out, todo = set(groups), list(groups)
    while todo:
        t = _tree(todo.pop())
        if not t:
            continue
        more = set()
        for wch in (t.get("watches") or {}).values():
            more |= {int(x) for x in skills._ids(wch.get("activation_skills"))}
        for b in (t.get("buffs") or {}).values():
            more |= {int(x) for x in skills._ids(b.get("forced_skill"))}
            more |= {int(x) // 100 for x in skills._ids(b.get("orb_effect"))}
        for g in more - out:
            out.add(g)
            todo.append(g)
    return out


def kit_of(group):
    base = w.cached(("kit_index",), _kit_index).get(int(group), set())
    return w.cached(("kit", int(group)), lambda: expand(base)) if base else set()


def _tree(group):
    def load():
        try:
            return skills.load(w, group)
        except KeyError:
            return None
    return w.cached(("guard_tree", int(group)), load)


def given(tree):
    """Effects a skill hands out (its own row, its objects and their hits)."""
    out = set()
    for f in GIVE_FIELDS["skill"]:
        out |= _ids(tree["row"].get(f))
    for part in ("creations", "hurts"):
        for node in (tree.get(part) or {}).values():
            for f in GIVE_FIELDS[part]:
                out |= _ids(node.get(f))
    return out


def _formula_buffs(expr):
    return set(_BUFF_IN_FORMULA.findall(str(expr or "")))


def _trigger_buffs(tree, t):
    kind = int(t.get("type") or 0)
    if kind in (6, 7) and not int(t.get("is_buff_type") or 0):
        return _ids(t.get("buff_id"))
    if kind == 18:
        return _formula_buffs((tree.get("formulas") or {}).get(str(t.get("parameter") or "").strip()))
    return set()


def checked(tree):
    """Effects a skill looks for: in its conditions, formulas and target filter."""
    out = set()
    for t in (tree.get("triggers") or {}).values():
        out |= _trigger_buffs(tree, t)
    for expr in (tree.get("formulas") or {}).values():
        out |= _formula_buffs(expr)
    tg = tree.get("target") or {}
    if int(tg.get("buff_trigger_type") or 0) in (6, 7) and not int(tg.get("is_buff_type") or 0):
        out |= _ids(tg.get("target_buff_id"))
    return out


def _name(tree):
    return (tree.get("texts") or {}).get("name") or f"a hidden skill ({tree['group']})"


def links(tree):
    """What of a skill tree is inner workings: {"buffs", "triggers", "formulas", "watches", "creations": {id: why},
    "helper": why or ""}."""
    group = int(tree.get("group") or 0)
    out = {"buffs": {}, "triggers": {}, "formulas": {}, "watches": {}, "creations": {}, "helper": ""}
    kit = kit_of(group) - {group}
    if not kit:
        return out
    others = [t for t in (_tree(g) for g in sorted(kit)) if t]
    mine_given, mine_checked = given(tree), checked(tree)
    for b in sorted(mine_given | mine_checked):
        checkers = [_name(t) for t in others if b in checked(t)] if b in mine_given else []
        givers = [_name(t) for t in others if b in given(t)] if b in mine_checked else []
        if checkers:
            out["buffs"][b] = f"a marker that {', '.join(checkers[:3])} checks."
        elif givers:
            out["buffs"][b] = f"a marker given by {', '.join(givers[:3])}."
    linked = set(out["buffs"])
    for tid, t in (tree.get("triggers") or {}).items():
        if _trigger_buffs(tree, t) & linked:
            out["triggers"][tid] = "this checks a marker another skill of the unit gives."
    for fid, expr in (tree.get("formulas") or {}).items():
        if _formula_buffs(expr) & linked:
            out["formulas"][fid] = "this formula reads a marker shared with the unit's other skills."
    for wid, wch in (tree.get("watches") or {}).items():
        casts = {int(x) for x in skills._ids(wch.get("activation_skills"))}
        if casts & kit or _ids(wch.get("watch_sp_trigger")) & set(out["triggers"]):
            out["watches"][wid] = "this watcher works with the unit's other skills."
    for cid, c in (tree.get("creations") or {}).items():
        gives = _ids(c.get("buff_id"))
        if gives and gives <= linked and not _ids(c.get("hurt_id")):
            out["creations"][cid] = "this object only hands out markers."
    # a helper has no name of its own (the game doesn't show it); a named skill keeps its basics open
    if mine_given and mine_given <= linked and not tree.get("hurts") and not (tree.get("texts") or {}).get("name"):
        out["helper"] = "this skill only passes markers between the unit's other skills."
    return out


def helpers(design):
    """{skill group: why} of a unit design's skills that are helpers (inner workings)."""
    out = {}
    for dd in (design, design.get("upgrade") or {}):
        sk = dd.get("skills") or {}
        for g in [sk.get("normal_attack"), sk.get("skill1"), sk.get("skill2")] + list(sk.get("passive") or []) + list(sk.get("dynamic") or []):
            if g and str(g) not in out:
                t = _tree(int(g))
                why = links(t)["helper"] if t else ""
                if why:
                    out[str(g)] = why
    return out


# ---------------------------------------------------------------------------- save check

def kit_state(kind, d):
    """{unit id: (effects its skills give, effects they check, {effect: skill names checking it})} for the units a
    save can touch."""
    if kind == "unit":
        guns = [str(d.get("id"))]
    elif kind == "skill" and d.get("group"):
        g = int(d["group"])
        guns = [str(r["id"]) for r in w.world_table("gun") if g in gun_groups(r)]
    else:
        return {}
    out = {}
    idx = w.world_index("gun")
    for gid in guns:
        groups = set()
        for x in (gid, str(int(gid) + 20000)):
            if x in idx:
                groups |= gun_groups(idx[x])
        give, check, who = set(), set(), {}
        for g in sorted(expand(groups)):
            t = _tree(g)
            if not t:
                continue
            give |= given(t)
            for b in checked(t):
                check.add(b)
                who.setdefault(b, []).append(_name(t))
        out[gid] = (give, check, who)
    return out


def _changed(before, after):
    """{table: {key: (old row or None, new row or None)}} between two mod contents."""
    out = {}
    for t in set(before["tables"]) | set(after["tables"]):
        k = w.key_of(t)
        a = {str(r.get(k)): r for r in before["tables"].get(t, [])}
        b = {str(r.get(k)): r for r in after["tables"].get(t, [])}
        diff = {key: (a.get(key), b.get(key)) for key in set(a) | set(b) if a.get(key) != b.get(key)}
        if diff:
            out[t] = diff
    return out


THINGS = {"battle_skill_config": "skill", "battle_buff": "effect", "battle_creation": "object", "battle_hurt_config": "hit",
          "battle_trigger": "condition", "battle_target_select_ai": "target choice", "battle_action_config": "animation",
          "battle_watch": "watcher", "battle_watch_trigger": "watcher event", "battle_formula": "formula", "skill": "skill",
          "gun": "T-Doll", "equip": "equipment", "enemy_team": "enemy team", "enemy_character_type": "enemy",
          "mission": "map", "spot": "map node", "fairy": "fairy"}
_REF = re.compile(r"^(\w+) (\S+): (\w+) -> (\w+) \[(.*)\] not found$")


def _plain_ref(msg):
    m = _REF.match(msg)
    if not m:
        return msg
    t, key, _, target, missing = m.groups()
    return (f"{THINGS.get(t, t).capitalize()} {key} uses {THINGS.get(target, target)} {missing}, which doesn't exist "
            f"(the game would fail to load it).")


class _Tables(dict):
    def __missing__(self, t):
        self[t] = w.world_table(t)
        return self[t]


def problems(before, after, pre, kind, d):
    """Plain-language problems a save brought in."""
    from gfserver import mods
    changed = _changed(before, after)
    out = []
    keys = {t: {k for k, (_, new) in rows.items() if new is not None and not new.get("_delete")} for t, rows in changed.items()}
    keys = {t: k for t, k in keys.items() if k}
    try:
        out += [_plain_ref(p) for p in mods.check(_Tables(), keys)]
    except KeyError:
        pass
    for key in keys.get("battle_creation", ()):
        c = w.world_index("battle_creation").get(key) or {}
        for items, times, what in (("hurt_id", "hurt_cd", "hits"), ("buff_id", "buff_cd", "area effects")):
            n_items = len([x for x in str(c.get(items) or "").split(",") if x.strip() not in ("", "0")])
            n_times = len([x for x in str(c.get(times) or "").split(",") if x.strip() != ""])
            if n_items and n_times and n_times < n_items:
                out.append(f"Object {key} has {n_items} {what} but only {n_times} timing{'s' if n_times > 1 else ''} "
                           f"(each needs its own, or some are never given).")
    buffs = w.world_index("battle_buff")
    for key in keys.get("battle_formula", ()):
        expr = str((w.world_index("battle_formula").get(key) or {}).get("formula") or "")
        if not expr.strip():
            out.append(f"Formula {key} is empty.")
        elif expr.count("(") != expr.count(")"):
            out.append(f"Formula {key} has unmatched brackets: {expr}")
        missing = sorted(b for b in _formula_buffs(expr) if b not in buffs)
        if missing:
            out.append(f"Formula {key} reads effect {', '.join(missing)}, which doesn't exist.")
    post = kit_state(kind, d) if pre else {}
    text = w.world_text()
    for gid, (give0, check0, _) in pre.items():
        if gid not in post:
            continue
        give1, check1, who = post[gid]
        lost = sorted((give0 - give1) & check1)      # given before, still checked, given no more
        if lost:
            name = w.text_of(text, (w.world_index("gun").get(gid) or {}).get("name")) or f"T-Doll {gid}"
            for b in lost:
                out.append(f"{name}: {', '.join(who.get(b, ['a skill'])[:3])} checks effect {b}, but nothing in the unit "
                           f"gives it any more (that part of the kit stops working).")
    return list(dict.fromkeys(out))


def write_back(mod_name, before, after):
    """Put a mod back as it was before a save."""
    mod = json.loads(json.dumps(before))
    for t in after["tables"]:
        mod["tables"].setdefault(t, [])
    w.save_mod(mod_name, mod)


# ---------------------------------------------------------------------------- history

MISSING = {"__missing__": True}
KEEP = 30


def _hist_file(mod_name, kind, eid):
    from gfserver import mods
    d = mods.MODS_DIR.parent / "studio_history" / mod_name
    return d / f"{kind}-{int(eid)}.json"


def _read(f):
    try:
        return json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        return {"original": None, "saves": []}


def _grants(lst):
    return {str(e["id"] if isinstance(e, dict) else e): e for e in lst or []}


def record(mod_name, kind, eid, before, after):
    """Keep what a save replaced."""
    if not eid:
        return
    rows = {t: {k: old for k, (old, _) in diff.items()} for t, diff in _changed(before, after).items()}
    meta = {}
    for k in set(before["meta"]) | set(after["meta"]):
        a, b = before["meta"].get(k), after["meta"].get(k)
        if a == b or k == "enabled":
            continue
        if k == "grant":        # per unit: {kind: {id: entry or MISSING}}
            meta[k] = {}
            for gk in set(a or {}) | set(b or {}):
                ga, gb = _grants((a or {}).get(gk)), _grants((b or {}).get(gk))
                diff = {i: ga.get(i, MISSING) for i in set(ga) | set(gb) if ga.get(i) != gb.get(i)}
                if diff:
                    meta[k][gk] = diff
            if not meta[k]:
                del meta[k]
        elif isinstance(a, dict) and isinstance(b, dict):
            meta[k] = {sk: a.get(sk, MISSING) for sk in set(a) | set(b) if a.get(sk) != b.get(sk)}
        else:
            meta[k] = MISSING if a is None else a
    if not rows and not meta:
        return
    f = _hist_file(mod_name, kind, eid)
    h = _read(f)
    entry = {"time": time.strftime("%Y-%m-%d %H:%M"), "rows": rows, "meta": meta}
    if h["original"] is None:
        h["original"] = entry
    else:
        # the original keeps the earliest state of every row any save has touched
        for t, rs in rows.items():
            for k, old in rs.items():
                h["original"]["rows"].setdefault(t, {}).setdefault(k, old)
        for k, v in meta.items():
            o = h["original"]["meta"]
            if k == "grant" and isinstance(o.get(k), dict):
                for gk, ids in v.items():
                    for i, e in ids.items():
                        o[k].setdefault(gk, {}).setdefault(i, e)
            elif isinstance(v, dict) and isinstance(o.get(k), dict):
                for sk, sv in v.items():
                    o[k].setdefault(sk, sv)
            else:
                o.setdefault(k, v)
    h["saves"] = (h["saves"] + [entry])[-KEEP:]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(h, ensure_ascii=False), "utf-8")


def info(mod_name, kind, eid):
    if not mod_name or not eid:
        return {"saves": 0}
    h = _read(_hist_file(mod_name, kind, eid))
    return {"saves": len(h["saves"]), "last": h["saves"][-1]["time"] if h["saves"] else "",
            "original": h["original"] is not None}


def _apply(mod, entry):
    for t, rs in entry["rows"].items():
        k = w.key_of(t)
        rows, done = [], set()
        for r in mod["tables"].get(t, []):
            key = str(r.get(k))
            if key not in rs:
                rows.append(r)
            elif rs[key] is not None:
                rows.append(rs[key])
            done.add(key)
        rows += [old for key, old in rs.items() if old is not None and key not in done]
        mod["tables"][t] = rows
    for key, v in entry["meta"].items():
        if key == "grant":
            for gk, ids in v.items():
                for i, e in ids.items():
                    w.set_grant(mod, gk, int(i), None if e == MISSING else e)
        elif v == MISSING:
            mod["meta"].pop(key, None)
        elif isinstance(v, dict) and "__missing__" not in v and isinstance(mod["meta"].get(key), dict):
            for sk, sv in v.items():
                if sv == MISSING:
                    mod["meta"][key].pop(sk, None)
                else:
                    mod["meta"][key][sk] = sv
        else:
            mod["meta"][key] = v


def restore(mod_name, kind, eid, which):
    """which "previous": undo the last save; "original": back to before the first save (for a unit, its skills too)."""
    with w.LOCK:
        mod = w.load_mod(mod_name)
        f = _hist_file(mod_name, kind, eid)
        h = _read(f)
        if which == "previous":
            if not h["saves"]:
                raise ValueError("there is no earlier save to go back to")
            _apply(mod, h["saves"].pop())
            if not h["saves"]:
                h["original"] = None
            files = [(f, h)]
        else:
            files = [(f, h)]
            if kind == "unit":
                groups = set()
                for x in (str(eid), str(int(eid) + 20000)):
                    row = w.world_index("gun").get(x)
                    if row:
                        groups |= gun_groups(row)
                files += [(_hist_file(mod_name, "skill", g), None) for g in sorted(expand(groups))]
            for i, (ff, hh) in enumerate(files):
                hh = hh or _read(ff)
                if hh["original"] is not None:
                    _apply(mod, hh["original"])
                files[i] = (ff, {"original": None, "saves": []})
        w.save_mod(mod_name, mod)
        for ff, hh in files:
            if hh["saves"] or hh["original"]:
                ff.write_text(json.dumps(hh, ensure_ascii=False), "utf-8")
            elif ff.exists():
                ff.unlink()
        return w.check_mod(mod_name)
