"""Skill packs: a doll's skills written as named rows (the format in static/claude-doll-guide.md, which people give
to Claude), turned into rows of a mod with free ids.

pack = {"name": "...", "formulas": {name: "text"}, "skills": {name: row}, "buffs": {name: row}, ... (TABLES),
        "slots": {"skill1": name, "skill2": name, "normal_attack": name or game id, "passive": [...], "dynamic": [...]},
        "upgrade_slots": {...the same, for the doll's Neural Upgrade}}
In any text value, <name> is the id of the pack row of that name, F<name> is 1000000000 + the id of formula <name>
(fields that hold a formula), and *<name> its pool form ("*id"). Numbers stay game ids. A row with "copy": id starts
from that game row. A skill row is one level-10 row made into ten equal levels, unless "levels" lists ten sets of
fields that differ per level. Importing a pack of the same name again replaces the rows it made before.
"""
import re

import studio as w
import skills

TABLES = {"formulas": "battle_formula", "triggers": "battle_trigger", "targets": "battle_target_select_ai",
          "buffs": "battle_buff", "actions": "battle_action_config", "creations": "battle_creation",
          "hurts": "battle_hurt_config", "watches": "battle_watch", "watch_triggers": "battle_watch_trigger",
          "summoners": "summoner", "skills": "battle_skill_config"}
START = 7300001                 # first free id tried in each table (game rows end below 7000001, the kits use 71xxxxx)
GROUP_FROM = 9300001            # skill groups
F = 1000000000
SLOTS = ("skill1", "skill2", "normal_attack", "passive", "dynamic")
_TOKEN = re.compile(r"([F*]?)<([^<>\s]+)>")


class PackError(ValueError):
    pass


def _free(table, used, start):
    i = start
    while str(i) in used:
        i += 1
    used.add(str(i))
    return i


def _resolve(value, ids, formulas, where):
    """Replace the tokens of a text value; a value that is only <name> or F<name> becomes a number."""
    if not isinstance(value, str) or "<" not in value:
        return value

    def sub(m):
        kind, name = m.groups()
        if name not in ids:
            raise PackError(f"{where} refers to <{name}>, which the pack doesn't define")
        if kind and name not in formulas:
            raise PackError(f"{where}: {kind}<{name}> must name a formula")
        i = ids[name]
        return str(F + i) if kind == "F" else f"*{i}" if kind == "*" else str(i)
    out = _TOKEN.sub(sub, value)
    return int(out) if re.fullmatch(r"-?\d+", out) and _TOKEN.fullmatch(value.strip()) else out


def _drop_previous(mod, name):
    """Remove the rows a pack of this name made before; returns their keys by table."""
    old = (mod["meta"].get("skill_packs") or {}).pop(name, None)
    if not old:
        return {}
    for table, keys in old.get("rows", {}).items():
        gone = {str(k) for k in keys}
        rows = mod["tables"].get(table, [])
        k = w.key_of(table)
        mod["tables"][table] = [r for r in rows if str(r.get(k)) not in gone]
    texts = mod["meta"].get("text") or {}
    for key in old.get("texts", []):
        texts.pop(key, None)
    return {t: {str(k) for k in keys} for t, keys in old.get("rows", {}).items()}


def apply(mod_name, pack):
    """Write the pack's rows into the mod. Returns {"slots": ..., "upgrade_slots": ..., "skills": [{name, id}]}:
    the skill group ids to put in the doll's slots."""
    if not isinstance(pack, dict):
        raise PackError("the pack must be a JSON object")
    unknown = [k for k in pack if k not in TABLES and k not in ("name", "slots", "upgrade_slots", "notes", "format")]
    if unknown:
        raise PackError(f"unknown sections: {', '.join(unknown)}")
    pname = str(pack.get("name") or "").strip()
    if not pname:
        raise PackError("the pack needs a name")
    names = {}
    for sec, table in TABLES.items():
        for n in (pack.get(sec) or {}):
            if n in names:
                raise PackError(f"the name {n} is used twice ({names[n]} and {sec})")
            names[n] = sec
    schema = w.stc.schema()
    with w.LOCK:
        mod = w.load_mod(mod_name)
        freed = _drop_previous(mod, pname)         # its ids can be used again; saved only once all is well
        ids, made, texts = {}, {}, []
        gone = {int(k) // 100 for k in freed.get("battle_skill_config", ())}
        groups = {int(r["skill_group_id"]) for r in w.world_table("battle_skill_config")} - gone
        g = GROUP_FROM
        for sec, table in TABLES.items():
            used = set(w.used_ids(table)) - freed.get(table, set())
            for n in (pack.get(sec) or {}):
                if sec == "skills":
                    while g in groups:
                        g += 1
                    groups.add(g)
                    ids[n] = g
                else:
                    ids[n] = _free(table, used, START)
        formulas = set(pack.get("formulas") or {})
        blank = dict(skills.blank(w)["row"])
        for sec, table in TABLES.items():
            fields = {f for f, _ in schema[table][1]}
            for n, src in (pack.get(sec) or {}).items():
                where = f"{sec} {n}"
                if sec == "formulas":
                    text = src if isinstance(src, str) else (src or {}).get("formula", "")
                    rows = [{"id": ids[n], "formula": _resolve(str(text), ids, formulas, where)}]
                else:
                    if not isinstance(src, dict):
                        raise PackError(f"{where} must be an object of fields")
                    src = dict(src)
                    base = {}
                    if "copy" in src:
                        game = w.world_index(table).get(str(src.pop("copy")))
                        if game is None:
                            raise PackError(f"{where} copies a row that isn't in the game")
                        base = dict(game)
                    levels = src.pop("levels", None)
                    name, desc = src.pop("name", ""), src.pop("description", "")
                    bad = [f for f in src if f not in fields]
                    if bad:
                        raise PackError(f"{where}: unknown fields {', '.join(bad)}")
                    row = dict(base, **{f: _resolve(v, ids, formulas, where) for f, v in src.items()})
                    if sec == "skills":
                        rows = _skill_rows(ids[n], dict(blank, **row), levels, name, desc, mod, texts, ids, formulas, where)
                    else:
                        row[w.key_of(table)] = ids[n]
                        if sec == "buffs":
                            row.setdefault("conflict_type", ids[n])
                            row.setdefault("duration_type", 1)
                            row.setdefault("boss_available", 1)
                            row.setdefault("max_tier", 1)
                        rows = [row]
                mod["tables"].setdefault(table, []).extend(rows)
                made.setdefault(table, []).extend(r[w.key_of(table)] for r in rows)
        _finish(mod, made, {(TABLES[sec], ids[n]): n for n, sec in names.items() if n in ids and TABLES[sec] in NAMED
                            and NAMED[TABLES[sec]] not in ((pack.get(sec) or {}).get(n) or {})}, freed)
        out = {}
        for key in ("slots", "upgrade_slots"):
            if pack.get(key) is None:
                continue
            slots = {}
            for s, v in (pack.get(key) or {}).items():
                if s not in SLOTS:
                    raise PackError(f"{key}: unknown slot {s}")
                vals = v if isinstance(v, list) else [v]
                got = [_slot_id(x, ids, names, f"{key} {s}") for x in vals]
                slots[s] = got if s in ("passive", "dynamic") else (got[0] if got else 0)
            out[key] = slots
        # the unit that gives a watcher casts its skills only if they are in its own skill list (the game's
        # M887: watcher 1094's skill 1011603 is one of her passives), and type 8 skills cast only when called; so
        # the pack's watcher skills become type 8 and join the passives of the slots that use the pack
        watched = {int(g) for r in mod["tables"].get("battle_watch", []) if r.get("id") in set(made.get("battle_watch", []))
                   for g in str(r.get("activation_skills") or "").split(",") if g.strip().isdigit()}
        own = set(ids.values())
        for r in mod["tables"].get("battle_skill_config", []):
            if int(r.get("skill_group_id") or 0) in watched & own:
                if str(r.get("type")) == "4":
                    r["type"] = 8
                r["is_form_action"] = 1       # cast while the giver moves (RMB-93's 803703)
        for slots in out.values():
            listed = {x for s in SLOTS for x in (slots.get(s) if isinstance(slots.get(s), list) else [slots.get(s)])}
            slots["passive"] = list(slots.get("passive") or []) + sorted(g for g in watched & own if g not in listed)
        named = {}
        for n, sec in names.items():
            if n in ids:
                named.setdefault(TABLES[sec], {})[str(ids[n])] = n
        mod["meta"].setdefault("skill_packs", {})[pname] = {"rows": made, "texts": texts, "names": named}
        before = w.load_mod(mod_name)
        w.save_mod(mod_name, mod)
    out["skills"] = [{"name": n, "id": ids[n]} for n in (pack.get("skills") or {})]
    problems = w.check_mod(mod_name).get("problems", [])
    # a value the game can't read stops the battle, so the pack's own rows must have none
    rows = {f"{t} {k}" for t, keys in made.items() for k in keys}
    own = [p for p in problems if " ".join(p.split(" ", 2)[:2]).rstrip(":") in rows]
    if own:
        with w.LOCK:
            for t in mod["tables"]:
                before["tables"].setdefault(t, [])       # tables the pack started are removed again
            w.save_mod(mod_name, before)
        label = {}      # "battle_buff 7300004" -> "buffs guard" (skills: each level's row)
        for n, sec in names.items():
            if n in ids:
                for k in ([ids[n] * 100 + lv for lv in range(1, 11)] if sec == "skills" else [ids[n]]):
                    label[f"{TABLES[sec]} {k}"] = f"{sec} {n}"

        def named(p):
            head, rest = p.split(":", 1)
            return f"{label.get(head, head)}:{rest}"
        raise PackError("the game couldn't read these values:\n" + "\n".join(named(p) for p in own))
    out["problems"] = problems
    return out


NAMED = {"battle_buff": "name", "battle_creation": "name", "battle_action_config": "name",
         "battle_hurt_config": "description", "battle_target_select_ai": "description", "battle_watch": "description",
         "battle_watch_trigger": "description"}


def _finish(mod, made, row_names, freed):
    """What the game needs that a pack easily leaves out:
    - a hit's buffs land only with a buff_rate (the game sets it on all but one such hit), so it defaults to 100;
    - when no unit passes a target filter the client takes every unit instead (SkillUtils.GetTargetFromList), so
      each skill aiming at a filtered target also gets a trigger on its first target with the same condition
      (target 2, as SVD's exclusive equipment: ai 601 with trigger 756004), and does nothing while none passes;
    - rows carry their pack names (buff name, hit description ...) unless the pack sets that field; the battle log
      shows them, and a copied game row would otherwise show the game row's name."""
    rows = {t: [r for r in mod["tables"].get(t, []) if r.get(w.key_of(t)) in set(keys)] for t, keys in made.items()}
    for t, field in NAMED.items():
        for r in rows.get(t, []):
            if (t, r.get(w.key_of(t))) in row_names:
                r[field] = row_names[(t, r[w.key_of(t)])]
    for r in rows.get("battle_hurt_config", []):
        if str(r.get("buff_rate") or "0") in ("", "0") and any(
                str(r.get(k) or "0") not in ("", "0") for k in ("buff_id_self", "buff_id_target")):
            r["buff_rate"] = "100"
    used = set(w.used_ids("battle_trigger")) - freed.get("battle_trigger", set())
    used |= {str(k) for k in made.get("battle_trigger", [])}
    guards = {}
    for r in rows.get("battle_target_select_ai", []):
        # the guard tests the user's current target, so it only fits enemy targets (target_type 1)
        if str(r.get("target_type") or "1") != "1":
            continue
        kind, param = int(r.get("buff_trigger_type") or 0), str(r.get("target_parameter") or "0")
        if kind == 18 and param.isdigit() and int(param) > F:
            cond = dict(type=18, target=2, parameter=str(int(param) - F), buff_id=0, is_buff_type=0)
        elif kind in (6, 7) and int(r.get("target_buff_id") or 0):
            cond = dict(type=kind, target=2, parameter=param if param not in ("", "0") else "1",
                        buff_id=int(r["target_buff_id"]), is_buff_type=int(r.get("is_buff_type") or 0))
        else:
            continue
        tid = _free("battle_trigger", used, START)
        mod["tables"].setdefault("battle_trigger", []).append(dict(cond, id=tid))
        made.setdefault("battle_trigger", []).append(tid)
        guards[r["id"]] = str(tid)
    # damage events need a condition naming the hit kinds (every game watcher on dealt damage has one; taken
    # damage also needs a hurt_judge that holds, 1 = always): without one the watcher never fires
    wused = set(w.used_ids("battle_watch_trigger")) - freed.get("battle_watch_trigger", set())
    wused |= {str(k) for k in made.get("battle_watch_trigger", [])}
    for r in rows.get("battle_watch", []):
        event = int(r.get("watch_trigger_type") or 0)
        if event in (2, 3) and str(r.get("activation_watch_trigger") or "0").strip() in ("", "0"):
            wid = _free("battle_watch_trigger", wused, START)
            cond = dict(id=wid, buff_judge="0", hurt_from="0", available_gun_type="0", hurt_type="0,1,2",
                        hurt_judge="1" if event == 2 else "0")
            mod["tables"].setdefault("battle_watch_trigger", []).append(cond)
            made.setdefault("battle_watch_trigger", []).append(wid)
            r["activation_watch_trigger"] = wid
    for r in rows.get("battle_skill_config", []):
        g = guards.get(int(r.get("target_select_ai") or 0))
        if g:
            own = [x for x in str(r.get("trigger_id") or "").split(",") if x.strip() not in ("", "0")]
            r["trigger_id"] = ",".join(own if g in own else own + [g])


REPORT_LINES = 400
_KINDS = {"skill": "battle_skill_config", "sub-skill": "battle_skill_config", "forced skill": "battle_skill_config",
          "skill added": "battle_skill_config", "skill removed": "battle_skill_config", "buff on": "battle_buff",
          "buff ended": "battle_buff", "buff removed": "battle_buff", "trigger": "battle_watch"}
_KEEP = ("unit", "death", "kill", "fight end", "fight restarted", "cooldown cut", "charge", "teleport")


def battle_report(mod_name):
    """The newest battle log (game/battle_logs, written while the launcher's "Save a full battle log" switch is on),
    cut to what Claude needs to check a pack: every row of the mod's own skills, buffs, watchers and hits, named as
    the pack named them, units and deaths, and a count of the other hits. Returns {"file", "text"} or {"error"}."""
    import csv
    from gfserver import config
    logs = sorted((config.GAME_DIR / "battle_logs").glob("battle_*.csv"), key=lambda p: p.stat().st_mtime)
    if not logs:
        return {"error": "There's no battle log yet. In the launcher's Battle tools, turn on \"Save a full battle "
                         "log of every fight\", fight one battle with the T-Doll, then press this again."}
    mod = w.load_mod(mod_name)
    names = {}
    for pack in (mod["meta"].get("skill_packs") or {}).values():
        for table, rows in (pack.get("names") or {}).items():
            names.setdefault(table, {}).update(rows)
    own = {t: {str(r.get(w.key_of(t))): r for r in mod["tables"].get(t, [])} for t in set(_KINDS.values())
           | {"battle_hurt_config"}}
    groups = {str(r.get("skill_group_id")) for r in mod["tables"].get("battle_skill_config", [])}
    texts = mod["meta"].get("text") or {}

    def label(table, rid):
        if table == "battle_skill_config":
            g = rid[:-2] if rid not in groups and rid[:-2] in groups else rid
            if g not in groups:
                return None
            row = next((r for r in mod["tables"]["battle_skill_config"] if str(r.get("skill_group_id")) == g), {})
            name = names.get(table, {}).get(g) or texts.get(str(row.get("name") or ""), "")
            return f"{name or 'skill'} (skill {g}, type {row.get('type')})"
        row = own[table].get(rid)
        if row is None:
            return None
        field = NAMED.get(table, "name")
        name = names.get(table, {}).get(rid) or str(row.get(field) or "")
        kind = {"battle_buff": "buff", "battle_watch": "watcher", "battle_hurt_config": "hit"}[table]
        extra = f", type {row.get('type')}" if table == "battle_buff" else ""
        return f"{name or kind} ({kind} {rid}{extra})"

    lines, other, last = [], {}, None
    with open(logs[-1], encoding="utf-8-sig", newline="") as fh:
        for x in csv.DictReader(fh):
            act, what = x.get("action", ""), None
            if act in _KINDS:
                what = label(_KINDS[act], x.get("id", ""))
            elif act == "hit":
                what = label("battle_hurt_config", x.get("hurt_id", ""))
                if what is None:
                    key = (x.get("source", ""), x.get("name") or f"hit {x.get('hurt_id')}")
                    other[key] = other.get(key, 0) + 1
                    continue
                what += f" {x.get('amount')} damage" + (f", {x.get('shield')} to shield"
                                                       if x.get("shield") not in ("", "0", "0.00") else "")
            elif act in _KEEP:
                what = x.get("name") or x.get("detail") or ""
            if what is None:
                continue
            who = x.get("source") or ""
            if x.get("target"):
                who += f" > {x['target']}"
            line = f"{act} {who}: {what}".strip()
            if line == (last or ("",))[0]:
                last[1] += 1
                continue
            last = [line, 1, x.get("fight_seconds", "")]
            lines.append(last)
    out = [f"Battle log {logs[-1].name}, rows of mod {mod_name} (seconds, what, how many times in a row):"]
    for line, n, sec in lines[:REPORT_LINES]:
        out.append(f"{sec} {line}" + (f" x{n}" if n > 1 else ""))
    if len(lines) > REPORT_LINES:
        out.append(f"... {len(lines) - REPORT_LINES} more rows")
    if other:
        out.append("Other hits: " + "; ".join(f"{s} {h} x{n}" for (s, h), n in sorted(other.items())))
    return {"file": logs[-1].name, "text": "\n".join(out)}


def _slot_id(v, ids, names, where):
    if isinstance(v, int):
        return v
    s = str(v).strip().strip("<>")
    if re.fullmatch(r"\d+", s):
        return int(s)
    if names.get(s) != "skills":
        raise PackError(f"{where}: {v} isn't a skill of the pack")
    return ids[s]


def _skill_rows(group, row, levels, name, desc, mod, texts, ids, formulas, where):
    if levels is not None and (not isinstance(levels, list) or len(levels) != 10):
        raise PackError(f"{where}: levels must list 10 sets of fields (level 1 to 10)")
    key = group * 100 + 10
    meta = mod["meta"].setdefault("text", {})
    for field, digit, value in (("name", "1", name), ("description", "2", desc), ("lvup_description", "3", desc)):
        k = f"battle_skill_config-{digit}{key:07d}"
        if value:
            meta[k] = str(value)
            texts.append(k)
        row[field] = k if value else ""
    out = []
    for lv in range(1, 11):
        r = dict(row, id=group * 100 + lv, skill_group_id=group, level=lv)
        if levels:
            r.update({f: _resolve(v, ids, formulas, f"{where} level {lv}") for f, v in (levels[lv - 1] or {}).items()})
        out.append(r)
    return out
