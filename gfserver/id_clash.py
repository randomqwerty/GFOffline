"""Ids two mods both add: the build gives one mod's rows free ids instead of stopping.

Mods made apart can pick the same free id (Mod Studio's FREE_FROM, or a mod built elsewhere). For each
id two mods both add (mods.overlaps' rule), the mod that moves is the one not shipped with the release
(the later one when neither is). Its rows at that id get the lowest free id above it, and what in that
mod names them follows: the fields in REFS, text keys ("<table>-<digit><id:07d>"), formulas, grants,
campaign, map rules, map skill rules, banners, custom art and game assets. A doll's Neural Upgrade
row (id + 20000) moves with it, and a skill moves as its whole group (id = group * 100 + level).

The moved mod is written back to its folder, with a "renumber" entry that moves saves' dolls,
equipment, items, fairies, HOCs, Coalition units, map progress and Target Practice teams once
(mods._renumber), and the launcher's Target Practice list. Two shipped mods clashing still stop the build.
"""
import hashlib
import json
import re
from pathlib import Path

from . import config

# the folders under mods/ the release ships (tests/id_clash_test.py checks)
SHIPPED = {"ck_letters", "collab_events", "fan_creations", "honkai_collab", "retired_rankings"}
MOD_OFFSET = 20000
FORMULA_BASE = 1000000000
_FORMULA_REF = re.compile(r"(?<![\d.])1(\d{9})(?![\d.])")
_BUFF_IN_FORMULA = re.compile(r"((?:s|t)buffid(?:tier|number|time)\()(\d+)(\))")
_CHOSEN = re.compile(r"([?:]\s*)(\d+)(?![\d.])")

_SKILL_FIELDS = {
    "gun": ("normal_attack", "skill1", "skill2", "passive_skill", "dynamic_passive_skill"),
    "sangvis": ("normal_attack", "skill1", "skill2", "skill3", "skill_advance", "passive_skill2", "dynamic_passive_skill"),
    "enemy_character_type": ("normal_attack", "special_attack", "passive_skill"),
    "summoner": ("normal_attack", "special_attack", "passive_skill", "dynamic_passive_skill"),
    "squad": ("skill1", "skill2", "skill3", "performance_skill", "passive_skill", "dynamic_passive_skill", "normal_attack"),
    "equip": ("skill", "passive_skill"), "equip_group": ("group_skill",), "building": ("battle_skill",),
    "battle_buff": ("forced_skill",), "battle_hurt_config": ("target_skill",),
    "battle_watch": ("activation_skills", "unactivation_skills", "ending_activation_skills"),
    "battle_watch_trigger": ("watched_skill_group_id",), "mission_buff_config": ("battle_skill_config_id",),
}

# target table: [(table, field)] in a mod that name its rows; each field may hold a list ("a:n,b;c")
REFS = {
    "battle_skill_config": [(t, f) for t, fs in _SKILL_FIELDS.items() for f in fs],
    "battle_trigger": [("battle_skill_config", "trigger_id"), ("battle_skill_config", "sppool_trigger_id"),
                       ("battle_watch", "watch_sp_trigger")],
    "battle_buff": [("battle_skill_config", f) for f in ("buff_id_self", "buff_id_target", "trigger_buff_id", "sppool_trigger_buff_id")]
                   + [("battle_creation", "buff_id"), ("enemy_character_type", "able_buff_id"), ("summoner", "unable_buff_id")]
                   + [("battle_hurt_config", f) for f in ("buff_id", "buff_id_target", "buff_id_self", "range_buff_target", "range_buff_self")],
    "battle_target_select_ai": [("battle_skill_config", "target_select_ai")],
    "battle_action_config": [("battle_skill_config", "action_id")],
    "battle_creation": [("battle_action_config", "creation_order"), ("battle_creation", "trigger_creation_id"),
                        ("battle_buff", "trigger_creation_id"), ("battle_hurt_config", "trigger_creation_id")],
    "battle_hurt_config": [("battle_creation", "hurt_id"), ("battle_buff", "hurt_id")],
    "battle_watch": [("battle_buff", "watch_id")],
    "battle_watch_trigger": [("battle_watch", f) for f in ("activation_watch_trigger", "record_watch_trigger", "ending_watch_trigger")],
    "summoner": [("battle_creation", "summoner_order"), ("battle_hurt_config", "trigger_summoner")],
    "gun": [("skin", "fit_gun"), ("gift_item", "fit_gun"), ("equip", "fit_guns"), ("equip_group", "fit_gun"), ("gun_in_ally", "gun_id")],
    "enemy_character_type": [("enemy_in_team", "enemy_character_type_id"), ("enemy_team", "enemy_leader")],
    "enemy_team": [("enemy_in_team", "enemy_team_id"), ("spot", "enemy_team_id"), ("mission", "boss_team_id"),
                   ("ally_team", "enemy_team_id")],
    "mission": [("spot", "mission_id"), ("story_util", "mission_id"), ("mission_event", "init_mission_id"),
                ("mission", "mapped_mission_id"), ("mission", "branch_next_mission_id"), ("mission", "close_missions")],
    "spot": [("spot", "route"), ("spot", "map_route"), ("spot", "auto_teleport"), ("mission", "win_spot_id"),
             ("mission", "special_spot_id"), ("mission", "random_line_spot")],
    "item": [("friend_cosmetic", "item_id"), ("friend_cosmetic", "item_ids")],
    "equip": [("gun_in_ally", "equip1"), ("gun_in_ally", "equip2"), ("gun_in_ally", "equip3"), ("equip_group", "equip_unit")],
    "equip_group": [("equip", "group_id")],
    "squad": [("squad_chip", "squad_id")],
    "skin": [("gun_in_ally", "skin")],
    "enemy_illustration": [("enemy_character_type", "enemy_illustration_sub_id")],
    "enemy_illustration_skill": [("enemy_illustration", "enemy_skill")],
    "mission_buff_config": [("mission_skill_config", "mission_buff_add"), ("mission_skill_config", "mission_buff_minus"),
                            ("mission_skill_config", "airborne_mission_buff_config_id"),
                            ("special_spot_config", "mission_buff_config_id")],
    "special_spot_config": [("mission_skill_config", "special_spot_add"), ("mission_skill_config", "special_spot_minus"),
                            ("special_spot_config", "special_spot_config_id"), ("mission_buff_config", "special_spot_config_id")],
    "spot_buff_config": [("special_spot_config", "spot_buff_config_id")],
}
# conditional: a trigger / target choice names a buff only when it checks one by id (skills._refs)
_BUFF_BY_ID = {"battle_trigger": ("type", "buff_id"), "battle_target_select_ai": ("buff_trigger_type", "target_buff_id")}

# grant kind -> table; save records of each kind: (state key, field)
GRANTS = {"guns": "gun", "sangvis": "sangvis", "fairies": "fairy", "squads": "squad", "equips": "equip",
          "items": "item", "missions": "mission"}
SAVED = {"gun": "guns", "sangvis": "sangvis", "fairy": "fairies", "squad": "squads", "equip": "equips",
         "item": "items", "mission": "missions", "enemy_team": "enemy_teams"}
THINGS = {"gun": "T-Doll", "sangvis": "Coalition unit", "fairy": "fairy", "mission": "map", "spot": "map node",
          "enemy_character_type": "enemy", "enemy_team": "enemy team", "enemy_in_team": "enemy team member",
          "battle_skill_config": "skill", "battle_buff": "skill effect", "item": "item", "skin": "skin",
          "equip": "equipment", "squad": "HOC", "enemy_illustration": "Enemy Index entry",
          "enemy_illustration_skill": "Enemy Index skill"}


class Clash(Exception):
    pass


def shipped(mod):
    return Path(mod["dir"]).name in SHIPPED


def _adds(p, key, nfields):
    set_fields = [f for f in p if not f.startswith("_") and f != key]
    return "_copy" in p or len(set_fields) > nfields // 2


def find(mods, base_keys, schema):
    """([(table, id, first mod, later mod)] for each id two mods both add (as mods.overlaps stops on),
    {(table, id): (first mod, later mod)} for the other ids two mods both have (a change of the first one's row,
    or a new row with few fields, like a Mod Studio enemy team))."""
    out, shared = [], {}
    for t in sorted({t for m in mods for t in m["tables"]}):
        key, nfields = schema[t][1][0][0], len(schema[t][1])
        added = {}
        for m in mods:
            for p in m["tables"].get(t, []):
                if not isinstance(p, dict) or key not in p or p.get("_delete"):
                    continue
                k = str(p[key])
                first = added.get(k)
                if first is not None and first is not m:
                    if _adds(p, key, nfields):
                        if (t, k) not in {(c[0], c[1]) for c in out}:
                            out.append((t, k, first, m))
                    else:
                        shared.setdefault((t, k), (first, m))
                elif k not in base_keys.get(t, ()):
                    added.setdefault(k, m)
    clashing = {(c[0], c[1]) for c in out}
    return out, {tk: v for tk, v in shared.items() if tk not in clashing}


def _ids_in(mods, table, field):
    return {str(p.get(field)) for m in mods for p in m["tables"].get(table, []) if isinstance(p, dict)}


def _refers(mod, ids, table, k):
    """A row the mod moves names (table, k)."""
    for rt, f in REFS.get(table, []):
        moved = ids.get(rt) or {}
        for p in mod["tables"].get(rt, []):
            if isinstance(p, dict) and str(p.get("id")) in moved and f in p:
                if k in [h.split(":")[0].strip() for h in re.split(r"[,;|]", str(p[f]))]:
                    return True
    return False


def plan(mods, base_keys, schema, others=()):
    """{mover mod name: {"mod", "other", "ids": {table: {old id: new id}}}} for the clashes; raises Clash when both
    mods are shipped. A row both mods have that is not an addition by the rule moves too when a row the mod
    moves names it (a Mod Studio team of few fields whose members clash). others: mods not being built
    (turned off), whose ids are kept free too."""
    every = list(mods) + [o for o in others if o["name"] not in {m["name"] for m in mods}]
    moves, taken, groups = {}, {}, []

    def used(table):
        if table not in taken:
            key = schema[table][1][0][0]
            taken[table] = set(base_keys.get(table, ())) | _ids_in(every, table, key)
        return taken[table]

    def move(t, k, mover, other):
        mine = moves.setdefault(mover["name"], {"mod": mover, "other": other["name"], "ids": {}})
        ids = mine["ids"]
        if t == "battle_skill_config":
            if not groups:
                groups.append(set(base_keys.get("_skill_groups", ())) | {str(g) for g in _ids_in(every, t, "skill_group_id")})
            g = int(k) // 100
            gmap = ids.setdefault("_skill_group", {})
            if str(g) not in gmap:
                n = g + 1
                while str(n) in groups[0]:
                    n += 1
                groups[0].add(str(n))
                gmap[str(g)] = n
                rows = ids.setdefault(t, {})
                for p in mover["tables"].get(t, []):
                    if isinstance(p, dict) and str(p.get("id", "")).isdigit() and int(p["id"]) // 100 == g:
                        rows[str(p["id"])] = n * 100 + int(p["id"]) % 100
            return
        if k in ids.get(t, {}):
            return
        step = 1000 if t == "enemy_illustration" else 1     # sub_id = id * 1000 + 1
        n = int(k) + step
        upgrade = t == "gun" and any(str(p.get("id")) == str(int(k) + MOD_OFFSET) for p in mover["tables"].get("gun", []))
        while str(n) in used(t) or (upgrade and str(n + MOD_OFFSET) in used(t)):
            n += step
        used(t).add(str(n))
        ids.setdefault(t, {})[k] = n
        if upgrade:
            used(t).add(str(n + MOD_OFFSET))
            ids[t][str(int(k) + MOD_OFFSET)] = n + MOD_OFFSET

    clashes, shared = find(mods, base_keys, schema)
    for t, k, first, later in clashes:
        if shipped(first) and shipped(later):
            raise Clash(f"The mods {first['name']} and {later['name']} both add a {THINGS.get(t, t + ' row')} with id {k}, "
                        f"so they can't be on together. Turn one of them off.")
        move(t, k, *((later, first) if not shipped(later) else (first, later)))
    more = True
    while more:
        more = False
        for (t, k), (first, later) in list(shared.items()):
            for m in (first, later):
                if m["name"] in moves and not shipped(m) and _refers(m, moves[m["name"]]["ids"], t, k):
                    move(t, k, m, later if m is first else first)
                    shared.pop((t, k))
                    more = True
                    break
    return moves


# ---------------------------------------------------------------------------- rewriting a mod

def _swap_one(v, mp):
    s = str(v if v is not None else "").strip()
    if s not in mp:
        return v
    return str(mp[s]) if isinstance(v, str) else mp[s]


def _swap_list(v, mp):
    """Ids in "a:n,b;c" lists; a stack count after ":" is kept."""
    if v is None or str(v) == "" or isinstance(v, (int, float)):
        return _swap_one(v, mp)
    parts = re.split(r"([,;|])", str(v))
    for i in range(0, len(parts), 2):
        head, sep, rest = parts[i].partition(":")
        h = head.strip()
        if h in mp:
            parts[i] = head.replace(h, str(mp[h])) + sep + rest
    return "".join(parts)


def _text_keys(ids):
    """{old text key: new text key} for the moved rows."""
    out = {}
    for t, mp in ids.items():
        if t.startswith("_"):
            continue
        for old, new in mp.items():
            for d in range(1, 10):
                out[f"{t}-{d}{int(old):07d}"] = f"{t}-{d}{int(new):07d}"
    return out


def _formula_text(expr, buffs):
    s = _BUFF_IN_FORMULA.sub(lambda m: m.group(1) + str(buffs.get(m.group(2), m.group(2))) + m.group(3), str(expr))
    return _CHOSEN.sub(lambda m: m.group(1) + str(buffs.get(m.group(2), m.group(2))), s)


def rewrite_rows(tables, ids, schema):
    """Move the rows' keys and what names them, in place ({table: [rows]})."""
    keys = _text_keys(ids)
    skills = dict(ids.get("battle_skill_config", {}))
    skills.update(ids.get("_skill_group", {}))
    formulas = {o: FORMULA_BASE + n for o, n in ids.get("battle_formula", {}).items()}
    buffs = ids.get("battle_buff", {})
    arts = {f"Own{o}": f"Own{n}" for o, n in ids.get("gun", {}).items()}
    for t, rows in tables.items():
        key = schema[t][1][0][0] if t in schema else "id"
        mine = ids.get(t, {})
        for p in rows:
            if not isinstance(p, dict):
                continue
            if str(p.get(key)) in mine:
                p[key] = mine[str(p[key])]
                if t == "enemy_illustration":
                    p["id"] = int(p[key]) // 1000
            if t == "battle_skill_config" and str(p.get("skill_group_id")) in ids.get("_skill_group", {}):
                p["skill_group_id"] = ids["_skill_group"][str(p["skill_group_id"])]
            if "_copy" in p and str(p["_copy"]) in mine:
                p["_copy"] = mine[str(p["_copy"])]
            for target, refs in REFS.items():
                mp = skills if target == "battle_skill_config" else ids.get(target)
                if not mp:
                    continue
                for rt, f in refs:
                    if rt == t and f in p:
                        p[f] = _swap_list(p[f], mp)
            if t in _BUFF_BY_ID and buffs:
                kind, f = _BUFF_BY_ID[t]
                if int(p.get(kind) or 0) in (6, 7) and not int(p.get("is_buff_type") or 0) and f in p:
                    p[f] = _swap_one(p[f], buffs)
            for f, v in list(p.items()):
                if isinstance(v, str) and v in keys:
                    p[f] = keys[v]
                elif isinstance(v, str) and arts and re.match(r"Own\d+(?=$|_)", v):
                    head = re.match(r"Own\d+", v).group(0)
                    p[f] = arts.get(head, head) + v[len(head):]
                if formulas and isinstance(p[f], (str, int)) and _FORMULA_REF.search(str(p[f])):
                    s = _FORMULA_REF.sub(lambda m: str(formulas.get(str(int(m.group(1))), m.group(0))), str(p[f]))
                    p[f] = int(s) if isinstance(v, int) and s.lstrip("-").isdigit() else s
            if t == "battle_trigger" and int(p.get("type") or 0) == 18 and str(p.get("parameter")) in ids.get("battle_formula", {}):
                p["parameter"] = ids["battle_formula"][str(p["parameter"])]
            if t == "battle_formula" and buffs and p.get("formula"):
                p["formula"] = _formula_text(p["formula"], buffs)


def _spawn_rule(r, teams, spots):
    for k in ("spot", "after_destroyed"):
        if k in r:
            r[k] = _swap_one(r[k], spots)
    if "spots" in r:
        r["spots"] = [_swap_one(x, spots) for x in r["spots"]]
    for k in ("while_alive",):
        if k in r:
            r[k] = _swap_one(r[k], teams)
    if "after_killed" in r:
        r["after_killed"] = [_swap_one(x, teams) for x in r["after_killed"]] if isinstance(r["after_killed"], list) \
            else _swap_one(r["after_killed"], teams)
    if "queue" in r:
        r["queue"] = [_swap_one(x, teams) for x in r["queue"]]
    if "teams" in r:
        r["teams"] = [dict(x, team=_swap_one(x.get("team"), teams)) if isinstance(x, dict) else _swap_one(x, teams)
                      for x in r["teams"]]


def rewrite_meta(meta, ids):
    """Move the ids in a mod.json-shaped dict's other parts (text, grants, campaign, map rules, ...), in place."""
    keys = _text_keys(ids)
    if meta.get("text"):
        meta["text"] = {keys.get(k, k): v for k, v in meta["text"].items()}
    for kind, entries in (meta.get("grant") or {}).items():
        mp = ids.get(GRANTS.get(kind, ""), {})
        for i, e in enumerate(entries):
            if isinstance(e, dict):
                e["id"] = _swap_one(e.get("id"), mp)
            else:
                entries[i] = _swap_one(e, mp)
    missions, teams, spots = ids.get("mission", {}), ids.get("enemy_team", {}), ids.get("spot", {})
    if (meta.get("campaign") or {}).get("missions"):
        meta["campaign"]["missions"] = [_swap_one(x, missions) for x in meta["campaign"]["missions"]]
    if meta.get("map_rules"):
        meta["map_rules"] = {str(missions.get(str(k), k)): v for k, v in meta["map_rules"].items()}
        for rules in meta["map_rules"].values():
            for r in (rules or {}).get("spawns") or []:
                _spawn_rule(r, teams, spots)
    sk = meta.get("map_skill_rules") or {}
    buffs, sspots = ids.get("mission_buff_config", {}), ids.get("special_spot_config", {})
    if sk.get("buffs"):
        sk["buffs"] = {str(buffs.get(str(k), k)): v for k, v in sk["buffs"].items()}
        for rule in sk["buffs"].values():
            for f in ("after_move", "after_battle", "plain_move"):
                if f in rule:
                    rule[f] = _swap_one(rule[f], buffs)
            if "engaged_gives" in rule:
                rule["engaged_gives"] = [_swap_one(x, buffs) for x in rule["engaged_gives"]]
    if sk.get("spots"):
        sk["spots"] = {str(sspots.get(str(k), k)): v for k, v in sk["spots"].items()}
        for rule in sk["spots"].values():
            if "buff" in (rule.get("aura") or {}):
                rule["aura"]["buff"] = _swap_one(rule["aura"]["buff"], buffs)
    for b in meta.get("banners") or []:
        b["event"] = _swap_one(b.get("event"), ids.get("mission_event", {}))
    guns = ids.get("gun", {})
    if meta.get("custom_art") and guns:
        meta["custom_art"] = {(f"Own{guns[c[3:]]}" if c.startswith("Own") and c[3:] in guns else c): v
                              for c, v in meta["custom_art"].items()}
    for a in (meta.get("game_assets") or {}).values():
        if isinstance(a, dict):
            if "cosmetic" in a:
                a["cosmetic"] = _swap_one(a["cosmetic"], ids.get("friend_cosmetic", {}))
            if "item" in a:
                a["item"] = _swap_one(a["item"], ids.get("item", {}))


def renumber_entry(name, ids):
    """The mod.json "renumber" entry moving saves along: {"id": tag, "<kind>": {old: new}}."""
    entry = {}
    for t, kind in SAVED.items():
        if ids.get(t):
            entry[kind] = {str(o): int(n) for o, n in ids[t].items()}
    if not entry:
        return None
    tag = hashlib.md5(json.dumps([name, entry], sort_keys=True).encode()).hexdigest()[:12]
    return dict(entry, id=f"clash-{tag}")


def apply(mod, ids, schema):
    """Move one mod (a mods.discover entry) in memory."""
    rewrite_rows(mod["tables"], ids, schema)
    rewrite_meta(mod, ids)
    entry = renumber_entry(mod["name"], ids)
    if entry:
        mod["renumber"] = list(mod.get("renumber") or []) + [entry]
    return entry


def save(mod, ids, schema, entry):
    """Write the move into the mod's folder: mod.json and tables/*.json."""
    d = Path(mod["dir"])
    f = d / "mod.json"
    meta = json.loads(f.read_text("utf-8"))
    rewrite_rows(meta.get("tables") or {}, ids, schema)
    rewrite_meta(meta, ids)
    if entry:
        meta["renumber"] = list(meta.get("renumber") or []) + [entry]
    _write(f, meta)
    for tf in sorted((d / "tables").glob("*.json")) if (d / "tables").is_dir() else []:
        rows = json.loads(tf.read_text("utf-8"))
        before = json.dumps(rows, sort_keys=True)
        rewrite_rows({tf.stem: rows}, ids, schema)
        if json.dumps(rows, sort_keys=True) != before:
            _write(tf, rows)


def _write(path, data):
    """As Mod Studio writes them: mod.json indented, table files one row per line."""
    tmp = path.with_name(path.name + ".tmp")
    if isinstance(data, list):
        body = "[\n" + ",\n".join(" " + json.dumps(r, ensure_ascii=False) for r in data) + "\n]\n"
    else:
        body = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    tmp.write_text(body, "utf-8")
    config.replace_file(tmp, path)


def describe(name, other, ids):
    parts = []
    for t, mp in ids.items():
        if t.startswith("_") or t == "battle_skill_config":
            continue
        thing = THINGS.get(t, t + " row")
        parts += [f"{thing} {o} -> {n}" for o, n in mp.items()]
    parts += [f"skill {o} -> {n}" for o, n in (ids.get("_skill_group") or {}).items()]
    return f"{name} used the same ids as {other}, so {name} now uses new ones: {', '.join(parts)}"
