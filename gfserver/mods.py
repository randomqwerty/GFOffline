"""Mods: extra or changed static data (T-Dolls, Coalition units, enemies, enemy teams, maps).

A mod is a folder under mods/ (see mods/README.md):

  mods/<name>/mod.json          {"name", "version", "enabled", "tables", "catchdata", "text", "grant",
                                 "map_rules", "map_skill_rules", "campaign", "chapter", "art", "custom_art", "game_assets", "banners",
                                 "profile_edits", "renumber"}  (renumber: [{"id": tag, "<kind>": {"<old id>": new id}}],
                                 applied once to each save, see _renumber; id_clash.py writes them; art: {"<new image path>":
                                 "<existing image path>"}, paths under Assets/Resources/DaBao/, built by
                                 tools/build_mods.py; custom_art: a T-Doll model with the mod's own pictures, see tools/custom_art.py;
                                 game_assets: replaced or added pictures and music, see tools/game_assets.py)
  mods/<name>/tables/<t>.json   optional: rows for .stc table <t> (same as mod.json "tables"[t])
  mods/<name>/catchdata/<t>.json  optional: rows for catchdata table <t>
  mods/<name>/story/<file>.txt    optional: replaces the game's story file of that name (avgtxt/<file>.txt)
  mods/<name>/scenes/<key>.json   optional: a new story scene (Mod Studio), added as avgtxt/<name>-<key>.txt
                                  (gfserver/story_script.py); story_util rows play it on a map
  mods/<name>/art/<code>/<slot>.png  optional: pictures of "custom_art"
  mods/<name>/art/assets/<category>/<name>.png|.adx  optional: files of "game_assets"

Rows are matched on the table's first column (its key: "id" for almost every table). A row whose
key exists replaces only the fields it lists; a new key adds a row, with unlisted fields taken from
the row named by "_copy" (else 0 / ""). {"<key>": ..., "_delete": true} removes a row.
Mods are applied in folder-name order, so a later mod can change an earlier mod's rows.

How it reaches the client: tools/build_mods.py merges the mods into the pristine data package
(archive/stc/*.zip), writes the result to build/mods/ and gives it a new data_version. The client
compares that with the version it last downloaded (PlayerPrefs "version",
LoginController.CheckAndRequestUpdate) and downloads stc_<data_version>....zip again, which
app.py serves from build/mods/. Text keys ("gun-1xxxxxxx" names, ...) live in the
assettexttable bundle, which build_mods.py patches like build_lpatch.py does the luapatch bundle.
The server reads the merged tables too (config.STC_DIR), so production, maps and battles see
modded rows.
"""
import gzip
from collections import Counter
import math
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

from . import config, stc

MODS_DIR = config.ROOT / "mods"
BUILD_DIR = config.ROOT / "build" / "mods"
MANIFEST = BUILD_DIR / "manifest.json"
# Part of data_version: bump when the builder's output changes for the same mods, so clients
# re-download (2: sorted tables; 3: map copies point at their own nodes; 4: new enemy team members walk forward;
# 5: new rows get 0 in text fields the game never leaves empty; 6: so do rows that give "" there, and target
# orders get one entry per sort key; 8: a one-way link is listed in map_route at both of its ends; 9: mod dolls'
# buffed tiles outside the shown 3x3 are dropped, and a skin's live2d row is added for custom art with a base look; 10: each
# layer of a map's map_information has its three parts; 11: fog and background settings have no more layers than
# the map); 12: supply and repair points without durability get the game's usual uses; 13: 0 counts as
# empty there; 14: every new mod map has a clear-prize row, clear rewards, and a boss team for its picture;
# 15: portals without a look get the game's teleporter look, and the manifest lists the new maps).
BUILD_REVISION = 15
STORY_CUE = re.compile(r"<(?!/?Speaker\b)[^<>]+>[^<>|;]*")


class ModError(Exception):
    pass


# ---------------------------------------------------------------------------- loading

# Custom art models were first named Mod<gun id>, but the client drops "Mod" from a code when it
# builds picture paths (CommonController$$LoadSmallPic: code.Replace("Mod", "").Replace("_mod", ""),
# its Neural Upgrade naming), so Mod57's card and chibi were looked up as "57" and not found. They
# are Own<gun id> now (tools/custom_art.py new_code); older mods are renamed as they load.
OLD_ART_CODE = re.compile(r"Mod(\d+)")


def renamed_art_code(code):
    m = OLD_ART_CODE.fullmatch(str(code or ""))
    return f"Own{m.group(1)}" if m else code


def rename_old_art_codes(custom_art, tables):
    """Rename Mod<id> custom art models (and the gun rows using them) to Own<id>, in place."""
    old = [c for c in list(custom_art or {}) if renamed_art_code(c) != c]
    for c in old:
        custom_art[renamed_art_code(c)] = custom_art.pop(c)
    if old:
        for r in (tables or {}).get("gun", []):
            if isinstance(r, dict) and r.get("code") in old:
                r["code"] = renamed_art_code(r["code"])
    return bool(old)


# Which mods are on is the player's choice, kept in mods/_enabled.json ({"<mod folder>": true/false}) and
# never shipped, so unpacking a new release over a setup keeps it. A mod's own "enabled" is only the
# default for a mod with no choice made yet (the release ships every mod off).
CHOICES = "_enabled.json"


def _choices(mods_dir):
    try:
        found = json.loads((Path(mods_dir) / CHOICES).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def is_enabled(folder, meta, mods_dir=None):
    folder = Path(folder)
    return bool(_choices(mods_dir or folder.parent).get(folder.name, meta.get("enabled", True)))


def set_enabled(name, on, mods_dir=None):
    mods_dir = Path(mods_dir or MODS_DIR)
    choices = _choices(mods_dir)
    choices[name] = bool(on)
    mods_dir.mkdir(parents=True, exist_ok=True)
    tmp = mods_dir / (CHOICES + ".tmp")
    tmp.write_text(json.dumps(choices, indent=1, sort_keys=True) + "\n", "utf-8")
    tmp.replace(mods_dir / CHOICES)


def discover(mods_dir=MODS_DIR, include_disabled=False):
    """Enabled mods in apply order: [{"name", "version", "dir", "tables", "catchdata", "text", "grant"}]."""
    out = []
    if not mods_dir.is_dir():
        return out
    for d in sorted(p for p in mods_dir.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
        f = d / "mod.json"
        if not f.is_file():
            continue
        try:
            meta = json.loads(f.read_text("utf-8"))
        except ValueError as e:
            raise ModError(f"{f}: {e}")
        if not is_enabled(d, meta, mods_dir) and not include_disabled:
            continue
        if meta.get("client"):
            raise ModError(f"{f}: battle tools and keys are launcher settings now, not part of a mod: remove \"client\"")
        mod = {"name": meta.get("name") or d.name, "version": str(meta.get("version", "")), "dir": d,
               "tables": dict(meta.get("tables") or {}), "catchdata": dict(meta.get("catchdata") or {}),
               "text": dict(meta.get("text") or {}), "grant": dict(meta.get("grant") or {}),
               "renumber": list(meta.get("renumber") or []),
               "map_rules": {str(k): v for k, v in (meta.get("map_rules") or {}).items()},
               "map_skill_rules": dict(meta.get("map_skill_rules") or {}),
               "campaign": dict(meta.get("campaign") or {}),
               "chapter": dict(meta.get("chapter") or {}), "art": dict(meta.get("art") or {}),
               "custom_art": dict(meta.get("custom_art") or {}), "game_assets": dict(meta.get("game_assets") or {}),
               "banners": list(meta.get("banners") or []), "profile_edits": dict(meta.get("profile_edits") or {}),
               "story": {p.name: hashlib.md5(p.read_bytes()).hexdigest() for p in sorted((d / "story").glob("*.txt"))}}
        for sub, key in (("tables", "tables"), ("catchdata", "catchdata")):
            for tf in sorted((d / sub).glob("*.json")) if (d / sub).is_dir() else []:
                try:
                    rows = json.loads(tf.read_text("utf-8"))
                except ValueError as e:
                    raise ModError(f"{tf}: {e}")
                mod[key].setdefault(tf.stem, [])
                mod[key][tf.stem] = list(mod[key][tf.stem]) + list(rows)
        rename_old_art_codes(mod["custom_art"], mod["tables"])
        out.append(mod)
    for n, mod in enumerate(m for m in out if (m["campaign"].get("missions"))):
        _campaign_rows(mod, n)
    return out


# ---------------------------------------------------------------------------- Campaign tab entries
#
# "campaign": {"name", "description", "missions": [mission ids in list order], "look": <normal_activity id>}
# lists the maps as one entry of the Campaign tab, like an archived event. Each mod with one gets the
# next free ids (campaign -9001, -9002, ... in apply order), so mods never clash. The maps move to that
# campaign (sub = list position; if_emergency -1, as event maps are) and lose their unlock keys. The
# entry's background and colours are taken from the normal_activity row "look" (default 1, the first
# archived event); scene_name is cleared so it opens the plain stage list.
FIRST_CAMPAIGN, FIRST_ACTIVITY, FIRST_EVENT, FIRST_ORDER = 9001, 9001, 99001, 301


def campaign_id(n):
    return -(FIRST_CAMPAIGN + n)


def _campaign_rows(mod, n):
    c = mod["campaign"]
    cid, act, ev = campaign_id(n), FIRST_ACTIVITY + n, FIRST_EVENT + n
    missions = [int(i) for i in c["missions"]]
    rows = mod["tables"].setdefault("mission", [])
    by_id = {int(r["id"]): r for r in rows if str(r.get("id", "")).lstrip("-").isdigit()}
    for sub, mid in enumerate(missions, 1):
        patch = {"campaign": cid, "sub": sub, "if_emergency": -1, "open_mission_keys": ""}
        if mid in by_id:
            by_id[mid].update(patch)
        else:
            rows.append(dict(patch, id=mid))
    key = lambda table, i, part: f"{table}-{part}{i:07d}"
    mod["tables"]["normal_activity"] = list(mod["tables"].get("normal_activity") or []) + [{
        "id": act, "_copy": int(c.get("look") or 1), "campaign_id": cid, "order": FIRST_ORDER + n,
        "tag": key("normal_activity", act, 1), "name": key("normal_activity", act, 2),
        "chapter_name": key("normal_activity", act, 3), "desc": key("normal_activity", act, 4),
        "scene_name": "", "event_prize_level": 0, "rank_id": ""}]
    mod["tables"]["mission_event"] = list(mod["tables"].get("mission_event") or []) + [{
        "id": ev, "type": 2, "mission_campaign": str(cid), "event_name": key("mission_event", ev, 1),
        "init_mission_id": str(missions[0])}]
    name, desc = str(c.get("name") or mod["name"]), str(c.get("description") or "")
    mod["text"] = dict({key("normal_activity", act, 1): f"MOD|{n + 1:02d}", key("normal_activity", act, 2): name,
                        key("normal_activity", act, 3): name, key("normal_activity", act, 4): desc,
                        key("mission_event", ev, 1): name}, **mod["text"])


def digest(mods):
    """Content hash of the enabled mods (decides the data_version)."""
    h = hashlib.md5()
    for m in mods:
        h.update(json.dumps([m["name"], m["version"], m["tables"], m["catchdata"], m["text"], m["grant"],
                             m.get("map_rules", {}), m.get("map_skill_rules", {}), m.get("campaign", {}), m.get("chapter", {}), m.get("art", {}), m.get("banners", []),
                             m.get("profile_edits", {}), m.get("game_assets", {})],
                            sort_keys=True, ensure_ascii=False).encode("utf-8"))
        if m.get("story"):
            h.update(json.dumps(m["story"], sort_keys=True).encode("utf-8"))
    return h.hexdigest()


# ---------------------------------------------------------------------------- story files

def story_lines(raw):
    """A story file's lines, without blank ones. Each is "<who and stage cues>:<what is said>"."""
    text = raw.decode("utf-8-sig", "replace") if isinstance(raw, bytes) else raw
    return [l for l in text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if l.strip()]


def story_problems(raw, original=None):
    """What would go wrong in the game with a story file: a line the game can't split, or stage cues (music, backgrounds,
    effects) that differ from the original's. Spoken names may be translated, so <Speaker> isn't compared."""
    lines, problems = story_lines(raw), []
    for i, line in enumerate(lines, 1):
        if ":" not in line:
            problems.append(f"line {i} has no ':' between its cues and its text")
    if original is not None:
        def cues(rows):
            return [c for l in rows for c in STORY_CUE.findall(l.split(":", 1)[0])]
        mine, theirs = cues(lines), cues(story_lines(original))
        if mine != theirs:
            problems.append("the music, background or effect cues differ from the original's")
    return problems


# ---------------------------------------------------------------------------- merging

def _coerce(table, field, ftype, value):
    if ftype == "string":
        return "" if value is None else str(value)
    if ftype == "float":
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            raise ModError(f"{table}.{field}: {value!r} is not a number")
    try:
        v = int(value or 0)
    except (TypeError, ValueError):
        raise ModError(f"{table}.{field}: {value!r} is not an integer")
    lo, hi = {"sbyte": (-128, 127), "int": (-2**31, 2**31 - 1), "long": (-2**63, 2**63 - 1)}[ftype]
    if not lo <= v <= hi:
        raise ModError(f"{table}.{field}: {v} does not fit in {ftype}")
    return v


# Fields a new row (no _copy) gets other than 0 or "": enemies walk forward like nearly every game row (136058 of
# 136197; 0 makes one stand still until a target is in range, EnemyInTeamInfo.isAdvance)
NEW_ROW_DEFAULTS = {"enemy_in_team": {"is_advance": 1}}


def _filled_defaults(base_rows, fields):
    """{field: "0"} for the text fields the game's rows (almost) never leave empty and sometimes set to 0.
    The client converts some of them to numbers and fails on "" (battle_creation.random_number stops a battle
    loading), so a row that leaves one out or gives "" gets the usual value instead."""
    out = {}
    if not base_rows:
        return out
    for name, t in fields:
        if t != "string":
            continue
        values = [str(r.get(name, "")) for r in base_rows if r is not None]
        filled = [v for v in values if v != ""]
        if filled and len(values) - len(filled) <= len(values) // 100:
            if "0" in filled:       # other usual values (ids, codes) aren't defaults
                out[name] = "0"
    return out


def _fix_row(table, row):
    """Repairs the client needs that a field default can't give."""
    for order, delay in _TIMED.get(table, ()):
        # a list with no delays: the game gives every entry one (a summon creation without summoner_delay places
        # nothing)
        items = [x for x in str(row.get(order) or "").split(",") if x.strip() not in ("", "0")]
        if items and str(row.get(delay) or "").strip() == "":
            row[delay] = ",".join("0" for _ in items)
    if table == "battle_creation":
        # area sizes are read as whole numbers (Int32.TryParse in BattleCreationCfg.InitData): "1.5" would be 0,
        # which reaches only a unit at the very centre, so a decimal is rounded
        for key in ("effect_param_1", "effect_param_2"):
            v = str(row.get(key) or "").strip()
            if re.fullmatch(r"\d*\.\d+", v):
                row[key] = str(int(float(v) + 0.5))
    if table == "battle_target_select_ai":
        # BattleTargetSelectConfig.InitData rejects the row unless both lists have the same length
        n = len(str(row.get("select_order", "")).split(","))
        asc = str(row.get("is_ascend_order", ""))
        if len(asc.split(",")) != n and asc in ("", "0", "1"):
            row["is_ascend_order"] = ",".join([asc or "0"] * n)


# Lists of a timeline and their delays, one per entry in the game's rows
_TIMED = {"battle_creation": (("summoner_order", "summoner_delay"), ("trigger_creation_id", "trigger_creation_delay"),
                              ("sound_order", "sound_delay")),
          "battle_action_config": (("creation_order", "creation_delay"), ("sound_order", "sound_delay"),
                                   ("summon_order", "summon_delay"), ("move_order", "move_delay"),
                                   ("effect_order", "effect_delay"), ("action_order", "action_delay"))}

# Tables whose rows a battle reads as it loads or as skills act (a value it can't read stops the fight)
FORMAT_TABLES = {"battle_skill_config", "battle_action_config", "battle_creation", "battle_hurt_config", "battle_buff",
                 "battle_trigger", "battle_target_select_ai", "battle_watch", "battle_watch_trigger", "battle_formula",
                 "summoner"}
# Fields the client reads as lists although the game's rows hold one value (BattleCreationCfg.InitData)
LIST_OK = {("battle_creation", "hurt_id"), ("battle_creation", "hurt_cd")}
_ELEMENTS = (("number", r"-?\d+"), ("decimal", r"-?\d*\.\d+"), ("pair", r"-?\d+:-?[\d.]+"),
             ("triple", r"-?\d+:-?\d+:-?[\d.]+"))


def _form(v):
    """How a value is written: "empty", "text", or its list separators and kinds of element."""
    v = str(v)
    if v == "":
        return "empty"
    parts = re.split(r"([,;|])", v)
    kinds = set()
    for e in parts[0::2]:
        k = next((n for n, r in _ELEMENTS if re.fullmatch(r, e)), None)
        if k is None:
            return "text"
        kinds.add(k)
    return "".join(sorted(set(parts[1::2]))) + ":" + ",".join(sorted(kinds))


def _describe(form):
    if form == "empty":
        return "empty"
    seps, kinds = form.split(":")
    what = " or ".join({"number": "whole numbers", "decimal": "decimals", "pair": "a:b pairs",
                        "triple": "a:b:c triples"}[k] for k in kinds.split(","))
    return f"a list of {what}" if seps else what.replace("whole numbers", "one whole number").replace(
        "decimals", "one decimal").replace("a:b pairs", "one a:b pair").replace("a:b:c triples", "one a:b:c triple")


def format_problems(table, base_rows, rows, keys, fields):
    """Changed rows with a value written in a way none of the game's rows use in that field (an empty number, a
    list where the game has one value, a decimal where it has whole numbers). The client parses these fields with
    fixed formats, and one it can't read stops the battle loading or leaves a skill unable to act."""
    out = []
    key = fields[0][0]
    want = {str(k) for k in keys}
    mine = [r for r in rows if str(r[key]) in want]
    if not mine or not base_rows:
        return out
    for name, t in fields:
        if t != "string" or (table, name) in LIST_OK:
            continue
        seen = Counter(_form(r.get(name, "")) for r in base_rows)
        if seen["text"] > len(base_rows) // 5:
            continue        # names, descriptions, codes
        usual = " or ".join(_describe(f) for f, _ in seen.most_common(3) if f != "text")
        refs = any(_formula_ref(r.get(name)) for r in base_rows)
        for r in mine:
            f = _form(r.get(name, ""))
            if f not in seen:
                out.append(f"{table} {r[key]}: {name} is {str(r.get(name, ''))!r}, which the game can't read here "
                           f"(the game's rows hold {usual})")
            elif not refs and _formula_ref(r.get(name)):
                out.append(f"{table} {r[key]}: {name} is a formula ({r.get(name)}), but this field only takes a number "
                           f"or a skill pool value (*201 ...): the game reads the formula's id as the number")
    if table == "battle_target_select_ai":
        for r in mine:
            if len(str(r["select_order"]).split(",")) != len(str(r["is_ascend_order"]).split(",")):
                out.append(f"battle_target_select_ai {r[key]}: select_order and is_ascend_order need the same number "
                           f"of values")
            p = str(r.get("target_parameter") or "").strip()
            if str(r.get("buff_trigger_type")) == "18" and p.isdigit() and int(p) < FORMULA_REF:
                out.append(f"battle_target_select_ai {r[key]}: target_parameter is {p}; a formula filter (18) takes "
                           f"1000000000 + the formula id")
    if table == "battle_formula":
        known = {w.lstrip("#@").lower() for r in base_rows for w in _WORD.findall(str(r.get("formula") or ""))}
        for r in mine:
            bad = sorted({w for w in _WORD.findall(str(r.get("formula") or "")) if w.lstrip("#@").lower() not in known})
            if bad:
                out.append(f"battle_formula {r[key]}: {', '.join(bad)} isn't a value or function the game's formulas "
                           f"use, so the game can't work it out")
    return out


FORMULA_REF = 1000000000


def _formula_ref(v):
    return any(p.strip().isdigit() and int(p) >= FORMULA_REF for p in str(v or "").replace(":", ",").split(","))


_WORD = re.compile(r"[#@][A-Za-z_]+|[A-Za-z_]+(?=\s*\()")


def apply_rows(table, base_rows, patches, fields=None, source=""):
    """Apply one mod's rows to a table. fields = schema [[name, type]] (None for catchdata).

    Returns (rows, changed_keys). Keys are compared as strings, so 5 and "5" are the same row.
    """
    if fields:
        key = fields[0][0]
    else:
        sample = base_rows[0] if base_rows else patches[0] if patches else {}
        key = "id" if "id" in sample else next(iter(sample), "id")
    names = [n for n, _ in fields] if fields else None
    types = dict(fields) if fields else {}
    # catchdata is JSON the client reads with fixed types ("1" vs 1): follow the base rows
    json_str = {f for f, v in base_rows[0].items() if isinstance(v, str)} if base_rows and not fields else set()
    rows = list(base_rows)
    index = {str(r.get(key)): i for i, r in enumerate(rows)}
    changed = []
    defaults = None
    if names is not None and patches:
        defaults = _filled_defaults(base_rows, fields)
    for p in patches:
        if not isinstance(p, dict) or key not in p:
            raise ModError(f"{source}{table}: every row needs its key field {key!r}: {p!r}"[:300])
        k = str(p[key])
        if p.get("_delete"):
            if k in index:
                rows[index[k]] = None
                del index[k]
                changed.append(k)
            continue
        extra = [f for f in p if not f.startswith("_") and names is not None and f not in types]
        if extra:
            raise ModError(f"{source}{table} row {k}: unknown field(s) {extra}")
        if k in index and "_copy" in p:
            # almost always an id collision: the mod meant a new row but the id is taken
            raise ModError(f"{source}{table} row {k}: id already exists, so _copy would overwrite it; "
                           f"pick a free id (or drop _copy to edit the existing row)")
        if k in index:
            row = dict(rows[index[k]])
        elif "_copy" in p:
            src = str(p["_copy"])
            if src not in index:
                raise ModError(f"{source}{table} row {k}: _copy source {src} not found")
            row = dict(rows[index[src]])
        elif names is not None:
            row = {n: ("" if t == "string" else 0) for n, t in fields}
            row.update(defaults)
            row.update({f: v for f, v in NEW_ROW_DEFAULTS.get(table, {}).items() if f in row})
        else:
            row = {}
        for f, v in p.items():
            if f.startswith("_"):
                continue
            if names is not None:
                row[f] = _coerce(table, f, types[f], v)
            else:
                row[f] = str(v) if f in json_str and not isinstance(v, str) else v
        if names is not None:
            row[key] = _coerce(table, key, types[key], p[key])
            # a row given "" where the game always has a value would fail the same way as a missing one
            row.update({f: v for f, v in defaults.items() if row.get(f) == ""})
            _fix_row(table, row)
        if k in index:
            rows[index[k]] = row
        else:
            index[k] = len(rows)
            rows.append(row)
        changed.append(k)
    return [r for r in rows if r is not None], changed


# ---------------------------------------------------------------------------- checks

THINGS = {"gun": "T-Doll", "sangvis": "Coalition unit", "fairy": "fairy", "mission": "map", "spot": "map node",
          "enemy_character_type": "enemy", "enemy_team": "enemy team", "enemy_in_team": "enemy team member",
          "battle_skill_config": "skill", "battle_buff": "skill effect", "item": "item", "skin": "skin", "equip": "equipment"}


def overlaps(mods, tables, schema):
    """Two mods using the same ids. A row two mods both add stops the build, naming both mods: they were made apart and
    picked the same free id. A row of the game that two mods both change is a warning, since only the later one counts.
    A mod may still change a few fields of another mod's row on purpose (a balance mod over a unit mod)."""
    added, changes, problems = {}, {}, []
    for t in sorted({t for m in mods for t in m["tables"]}):
        key, fields = schema[t][1][0][0], schema[t][1]
        base = {str(r[key]) for r in tables[t]}
        thing = THINGS.get(t, f"{t} row")
        for m in mods:
            for p in m["tables"].get(t, []):
                if not isinstance(p, dict) or key not in p or p.get("_delete"):
                    continue
                k, set_fields = str(p[key]), [f for f in p if not f.startswith("_") and f != key]
                first = added.get(k)
                if first and first != m["name"] and ("_copy" in p or len(set_fields) > len(fields) // 2):
                    raise ModError(f"The mods {first} and {m['name']} both add a {thing} with id {k}, so they can't be on "
                                   f"together. Turn one of them off, or ask one author to give theirs other ids.")
                if k not in base:
                    added.setdefault(k, m["name"])
                    continue
                for f in set_fields:
                    prev = changes.get((k, f))
                    if prev and prev[0] != m["name"] and str(prev[1]) != str(p[f]):
                        problems.append(f"The mods {prev[0]} and {m['name']} both change {thing} {k} ({f}); "
                                        f"{m['name']}'s change is used.")
                    changes[(k, f)] = (m["name"], p[f])
        added.clear()
        changes.clear()
    return problems

def fix_clashes(mods, tables, schema, save=False):
    """Ids two mods both add: one mod's rows get free ids (id_clash.py). save: also write the moved mod to its
    folder and move the launcher's Target Practice teams. Returns notes for the build's problems."""
    from . import id_clash
    base = {t: {str(r[schema[t][1][0][0]]) for r in rows} for t, rows in tables.items()}
    if "battle_skill_config" in tables:
        base["_skill_groups"] = {str(r["skill_group_id"]) for r in tables["battle_skill_config"]}
    try:
        others = discover(MODS_DIR, include_disabled=True)
    except ModError:
        others = []
    try:
        moves = id_clash.plan(mods, base, schema, others)
    except id_clash.Clash as e:
        raise ModError(str(e))
    notes = []
    for name, mv in moves.items():
        entry = id_clash.apply(mv["mod"], mv["ids"], schema)
        note = id_clash.describe(name, mv["other"], mv["ids"])
        if save:
            id_clash.save(mv["mod"], mv["ids"], schema, entry)
            _move_target_practice(mv["ids"].get("enemy_team") or {})
        else:
            note += " (when the mods are next built)"
        notes.append(note)
    return notes


def _move_target_practice(teams):
    if not teams:
        return
    from . import client_settings
    s = client_settings.load()
    ids = [str(teams.get(x.strip(), x.strip())) for x in str(s.get("target_practice") or "").split(",") if x.strip()]
    if ",".join(ids) != s.get("target_practice"):
        s["target_practice"] = ",".join(ids)
        client_settings.save(s)


def _ints(v, seps=",;|"):
    s = str(v or "")
    for sep in seps[1:]:
        s = s.replace(sep, seps[0])
    out = []
    for piece in s.split(seps[0]):
        piece = piece.strip()
        if piece.lstrip("-").isdigit():
            out.append(int(piece))
    return out


# (table, field, target, how): how = "one" (0 = none), "list" (comma/semicolon list),
# "skill" (skill group ids: battle_skill_config.skill_group_id). Each rule holds for (nearly)
# every row of the unmodded data.
REFERENCES = [
    ("gun", "normal_attack", "skill", "one"),
    ("gun", "skill1", "skill", "one"),
    ("gun", "skill2", "skill", "one"),
    ("sangvis", "normal_attack", "skill", "one"),
    ("sangvis", "skill1", "skill", "one"),
    ("enemy_character_type", "normal_attack", "skill", "one"),
    ("enemy_character_type", "passive_skill", "skill", "list"),
    ("enemy_character_type", "level", "enemy_standard_attribute", "one"),
    ("enemy_in_team", "level", "enemy_standard_attribute", "one"),     # a level with no scaling row hangs the battle
    ("enemy_team", "enemy_leader", "enemy_character_type", "one"),
    ("enemy_in_team", "enemy_team_id", "enemy_team", "one"),
    ("enemy_in_team", "enemy_character_type_id", "enemy_character_type", "one"),
    ("spot", "mission_id", "mission", "one"),
    ("spot", "enemy_team_id", "enemy_team", "one"),
    ("spot", "ally_team_id", "ally_team", "one"),
    ("spot", "building_id", "building", "one"),
    ("spot", "route", "spot", "list"),
    ("mission", "boss_team_id", "enemy_team", "list"),
]


def check(tables, changed):
    """Reference problems in the changed rows: list of messages (empty = fine).

    tables: {name: rows} with every table the rules mention; changed: {table: set of keys}.
    """
    keysets = {}

    def keys(t):
        if t not in keysets:
            if t == "skill":
                keysets[t] = {int(r["skill_group_id"]) for r in tables["battle_skill_config"]}
            else:
                k = stc.schema()[t][1][0][0]
                keysets[t] = {int(r[k]) for r in tables[t]}
        return keysets[t]

    problems = []
    for table, field, target, how in REFERENCES:
        if table not in changed:
            continue
        k = stc.schema()[table][1][0][0]
        for r in tables[table]:
            if str(r[k]) not in changed[table]:
                continue
            vals = _ints(r[field]) if how == "list" else [int(r[field] or 0)]
            missing = [v for v in vals if v and v not in keys(target)]
            if missing:
                problems.append(f"{table} {r[k]}: {field} -> {target} {missing} not found")
    # the few enemy types with no stats of their own (maxlife 0, e.g. 10000) are stand-ins: a team using one can't be
    # fought from Target Practice (MissionSelectionDroneTrainSettingController.GetEnemyPower: EnemyGun.Init overflows)
    if "enemy_in_team" in changed:
        blank = {int(r["id"]) for r in tables["enemy_character_type"] if not int(r.get("maxlife") or 0)}
        for r in tables["enemy_in_team"]:
            if str(r["id"]) in changed["enemy_in_team"] and int(r["enemy_character_type_id"] or 0) in blank:
                problems.append(f"enemy_in_team {r['id']}: enemy_character_type {r['enemy_character_type_id']} is a stand-in "
                                f"with no stats; team {r['enemy_team_id']} freezes the game in Target Practice")
    # a new or changed enemy team without members fights nobody
    if "enemy_team" in changed or "enemy_in_team" in changed:
        members = {int(r["enemy_team_id"]) for r in tables["enemy_in_team"]}
        for r in tables["enemy_team"]:
            if str(r["id"]) in changed.get("enemy_team", ()) and int(r["id"]) not in members:
                problems.append(f"enemy_team {r['id']}: has no enemy_in_team members")
    return problems


# ---------------------------------------------------------------------------- building

def base_package():
    """Path and data_version of the original data package."""
    found = config.base_package()
    if found is None:
        raise ModError("The original game data isn't set up yet: press Set up in the launcher")
    return found


def read_catchdata(raw):
    plain = gzip.decompress(bytes(b ^ stc.CATCHDATA_KEY[i % len(stc.CATCHDATA_KEY)] for i, b in enumerate(raw)))
    return [line for line in plain.decode("utf-8").splitlines() if line.strip()]


def write_catchdata(lines):
    plain = ("\n".join(lines) + "\n").encode("utf-8")
    packed = gzip.compress(plain, mtime=0)
    return bytes(b ^ stc.CATCHDATA_KEY[i % len(stc.CATCHDATA_KEY)] for i, b in enumerate(packed))


# A map's first-clear prize. The client's mission screen looks each map up in catchdata
# mission_event_prize_info and reports "MissionEventPrize中未找到Mission" for one it can't find
# (SpecialMissionSpotInfo.Init), so every new mod map gets a row: prize 0 (none) unless its map_rules
# "clear_reward" (prize-table fields: mp, ammo, mre, part, core, gem, gun_id, item_ids "id-n,...", ...)
# asks for one, which gets its own prize row (gfserver/missions._first_clear_reward mails it).
CLEAR_PRIZE_TABLE = "mission_event_prize_info"
CLEAR_PRIZE_FROM = 9500001
CLEAR_REWARD_FIELDS = ("user_exp", "mp", "ammo", "mre", "part", "core", "gem", "gun_id", "item_ids", "equip_ids",
                       "fairy_ids", "gift", "furniture", "coins")


def clear_prizes(mods, tables, lines):
    """Add each new mod map's mission_event_prize_info row (and prize row) to its mod, after id clashes are fixed."""
    found = next((json.loads(l)[CLEAR_PRIZE_TABLE] for l in lines if l.lstrip().startswith('{"%s"' % CLEAR_PRIZE_TABLE)), [])
    have = {str(r["mission_id"]) for r in found}
    template = next((r for r in found if str(r.get("prize_id")) == "0"), None)
    if template is None:
        return
    base_maps = {str(r["id"]) for r in tables.get("mission", ())}
    used = {str(r["id"]) for r in tables.get("prize", ())} | {
        str(r.get("id")) for m in mods for r in m["tables"].get("prize", [])}
    fresh = (i for i in range(CLEAR_PRIZE_FROM, 10 ** 7) if str(i) not in used)
    for m in mods:
        mine = {str(r.get("mission_id")) for r in m["catchdata"].get(CLEAR_PRIZE_TABLE, [])}
        for r in sorted(m["tables"].get("mission", []), key=lambda r: int(r["id"])):
            mid = str(r["id"])
            if r.get("_delete") or mid in base_maps or mid in have or mid in mine:
                continue
            want = (m.get("map_rules") or {}).get(mid, {}).get("clear_reward") or {}
            want = {k: v for k, v in want.items() if k in CLEAR_REWARD_FIELDS and str(v).strip() not in ("", "0")}
            prize = 0
            if want:
                prize = next(fresh)
                name = m["text"].get("mission-1%07d" % int(mid)) or f"map {mid}"
                m["tables"].setdefault("prize", []).append(
                    dict(want, id=prize, name="prize-1%07d" % prize, content="prize-2%07d" % prize))
                m["text"].setdefault("prize-1%07d" % prize, f"Cleared {name.strip()}")
                m["text"].setdefault("prize-2%07d" % prize, f"The reward for clearing {name.strip()}.")
            m["catchdata"].setdefault(CLEAR_PRIZE_TABLE, []).append(dict(template, mission_id=mid, prize_id=str(prize)))
            have.add(mid)


def auto_boss(tables, changed, base_missions, rules):
    """A new mod map without a boss team gets one, for the picture on its mission list button: the client shows
    its boss team leader's Pics/Icons/Mission/<code> and nothing with no boss team (MissionSelectionMissionBarController
    .refreshPanel, MissionInfo.boss). 2,504 game maps name one without a kill-the-boss goal; most are ordinary
    enemies. A team led by a boss (enemy type 1) first, else the first team on its nodes or in its spawns."""
    if not {"spot", "enemy_team", "enemy_character_type"} <= set(tables):
        return []
    base = {str(r["id"]) for r in base_missions}
    teams = {int(r["id"]): r for r in tables["enemy_team"]}
    kinds = {int(r["id"]): int(r.get("type") or 0) for r in tables["enemy_character_type"]}
    spots = {}
    for sp in tables["spot"]:
        if int(sp.get("enemy_team_id") or 0):
            spots.setdefault(int(sp["mission_id"]), []).append((int(sp["id"]), int(sp["enemy_team_id"])))
    out = []
    for r in tables["mission"]:
        mid = str(r["id"])
        if mid not in changed["mission"] or mid in base or str(r.get("boss_team_id") or "").strip(" 0"):
            continue
        found = [t for _, t in sorted(spots.get(int(mid), []))]
        for rule in (rules.get(mid) or {}).get("spawns") or []:
            found += [int(t["team"]) for t in rule.get("teams") or [] if str(t.get("team", "")).lstrip("-").isdigit()]
        found = [t for t in dict.fromkeys(found) if t in teams]
        if not found:
            continue
        boss = next((t for t in found if kinds.get(int(teams[t].get("enemy_leader") or 0)) == 1), found[0])
        r["boss_team_id"] = str(boss)
        out.append(f"map {mid}: boss team {boss} (for its mission list picture)")
    return out


def build(mods=None, out_dir=BUILD_DIR, log=print, write=True, load_table=None):
    """Merge mods into the base package; write <out>/stc/*, the zip and manifest.json.

    Returns the manifest dict. Raises ModError on bad mod data (nothing is written then).
    write=False only checks (nothing is encoded or written); load_table(name) can supply the
    original rows (exact floats; they are not modified) instead of parsing the package.
    """
    mods = discover() if mods is None else mods
    pkg, base_version = base_package()
    schema = stc.schema()
    with zipfile.ZipFile(pkg) as z:
        files = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}

    touched = sorted({t for m in mods for t in m["tables"]})
    unknown = [t for t in touched if t not in schema]
    if unknown:
        raise ModError(f"unknown table(s) {unknown}; names are in data/stc_schema.json")
    # tables the reference checks need, parsed only when some mod touches a table
    need = set(touched)
    if touched:
        need |= {r[0] for r in REFERENCES if r[0] in touched} | {
            "battle_skill_config" if r[2] == "skill" else r[2] for r in REFERENCES if r[0] in touched}
        if {"enemy_team", "enemy_in_team"} & set(touched):
            need |= {"enemy_team", "enemy_in_team"}
        if _copied_missions(mods):
            need |= set(COPY_TABLES)
    if _base_looks(mods):
        need |= {"live2d", "gun"}
    if any((r or {}).get("clear_reward") for m in mods for r in (m.get("map_rules") or {}).values()):
        need.add("prize")
    if any(not r.get("_delete") and not str(r.get("boss_team_id") or "").strip(" 0")
           for m in mods for r in m["tables"].get("mission", [])):
        need |= {"mission", "spot", "enemy_team", "enemy_character_type"}       # auto_boss
    tables = {}
    for t in sorted(need):
        tid, fields = schema[t]
        tables[t] = (list(load_table(t)) if load_table else
                     stc.parse(files[f"{tid}.stc"], fields, tid, exact_floats=True))

    # The client finds rows through each table's section index (StBaseDatas.GetDataById), which
    # needs ascending keys; 238 of 240 integer-keyed tables are sorted. Appending enemy team
    # 80000001 after 94040975 made it unfindable ("找不到敌人组队信息"), so sorted tables stay sorted.
    was_sorted = {t: _is_sorted(tables[t], schema[t][1]) for t in need}

    problems = fix_clashes(mods, tables, schema, save=write and Path(out_dir) == BUILD_DIR)
    problems += overlaps(mods, tables, schema)
    lines = None
    if any(not r.get("_delete") for m in mods for r in m["tables"].get("mission", [])):
        lines = read_catchdata(files["catchdata.dat"])
        clear_prizes(mods, tables, lines)
    originals = {t: tables[t] for t in touched}
    changed = {}
    for m in mods:
        for t, patches in m["tables"].items():
            tables[t], keys = apply_rows(t, tables[t], patches, schema[t][1], source=f"{m['name']}: ")
            changed.setdefault(t, set()).update(keys)
            log(f"  {m['name']}: {t} {len(keys)} row(s)")

    copies = copy_maps(_copied_missions(mods), tables, changed)
    if "mission" in changed:
        for msg in auto_boss(tables, changed, originals.get("mission", ()), _merged_map_rules(mods)):
            log(f"  {msg}")
    if "spot" in changed:
        changed["spot"] |= two_sided_lines(tables["spot"], changed["spot"])
        changed["spot"] |= supply_uses(tables["spot"], changed["spot"])
        changed["spot"] |= portal_looks(tables["spot"], changed["spot"])
    for r in tables.get("mission", ()) if "mission" in changed else ():
        if str(r["id"]) in changed["mission"] and r.get("map_information"):
            full = full_map_information(r["map_information"])
            if full != r["map_information"]:
                log(f"  map {r['id']}: map size and view {r['map_information']!r} completed to {full!r}")
                r["map_information"] = full
            for msg in match_layers(r):
                log(f"  map {r['id']}: {msg}")
    if "gun" in changed:
        for msg in tiles_in_view(tables["gun"], changed["gun"]):
            log(f"  {msg}")
    looks = base_look_live2d(_base_looks(mods), tables) if "live2d" in tables else set()
    if looks:
        changed.setdefault("live2d", set()).update(looks)

    cd_changed = {}
    if any(m["catchdata"] for m in mods):
        lines = lines or read_catchdata(files["catchdata.dat"])
        parsed = [json.loads(l) for l in lines]
        names = {next(iter(d)): i for i, d in enumerate(parsed)}
        for m in mods:
            for t, patches in m["catchdata"].items():
                if t not in names:
                    parsed.append({t: []})
                    names[t] = len(parsed) - 1
                i = names[t]
                parsed[i][t], keys = apply_rows(t, parsed[i][t], patches, None, source=f"{m['name']}: ")
                cd_changed.setdefault(t, set()).update(keys)
                log(f"  {m['name']}: catchdata {t} {len(keys)} row(s)")
        for t in cd_changed:
            lines[names[t]] = json.dumps(parsed[names[t]], ensure_ascii=False, separators=(",", ":"))

    for t in changed:
        if was_sorted[t]:
            key = schema[t][1][0][0]
            tables[t].sort(key=lambda r: int(r[key]))

    problems += check(tables, changed) if changed else []
    for t in sorted(t for t in changed if t in FORMAT_TABLES):
        problems += format_problems(t, originals.get(t), tables[t], changed[t], schema[t][1])
    rules = _merged_map_rules(mods)
    if rules:
        problems += check_map_rules(rules, tables, files, schema, load_table)

    banners = _merged_banners(mods)
    problems += check_banners(banners, tables, files, schema, load_table)
    skill_rules = _merged_skill_rules(mods)
    problems += check_skill_rules(skill_rules, tables, files, schema, load_table)

    d = digest(mods)
    data_version = (hashlib.md5(f"{base_version}:{d}:{BUILD_REVISION}".encode()).hexdigest()
                    if mods else base_version)
    if not write:
        return {"data_version": data_version, "base_data_version": base_version, "digest": d,
                "mods": [{"name": m["name"], "version": m["version"]} for m in mods],
                "tables": {t: sorted(k, key=_sort_key) for t, k in changed.items()},
                "grant": _merged_grants(mods), "renumber": [r for m in mods for r in m.get("renumber", [])], "map_rules": rules, "map_skill_rules": skill_rules, "banners": banners,
                "copies": copies, "problems": problems}
    out_files = dict(files)
    for t in changed:
        tid, fields = schema[t]
        out_files[f"{tid}.stc"] = stc.write(tid, fields, tables[t])
    if lines is not None:
        out_files["catchdata.dat"] = write_catchdata(lines)

    stc_dir = out_dir / "stc"
    stc_dir.mkdir(parents=True, exist_ok=True)
    for old in stc_dir.iterdir():
        if old.name not in out_files:
            old.unlink()
    for name, data in out_files.items():
        p = stc_dir / name
        if not p.exists() or p.read_bytes() != data:
            p.write_bytes(data)
    zip_name = f"stc_{data_version}.zip"
    for old in out_dir.glob("stc_*.zip"):
        if old.name != zip_name:
            old.unlink()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(out_files, key=lambda n: (not n.endswith(".stc"), n)):
            z.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), out_files[name],
                       compress_type=zipfile.ZIP_DEFLATED)
    (out_dir / zip_name).write_bytes(buf.getvalue())

    manifest = {
        "data_version": data_version, "base_data_version": base_version, "digest": d,
        "zip": zip_name, "mods": [{"name": m["name"], "version": m["version"]} for m in mods],
        "tables": {t: sorted(k, key=_sort_key) for t, k in changed.items()},
        "catchdata": {t: sorted(k, key=_sort_key) for t, k in cd_changed.items()},
        "grant": _merged_grants(mods),
        "renumber": [r for m in mods for r in m.get("renumber", [])],
        "map_rules": rules,
        "map_skill_rules": skill_rules,
        "banners": banners,
        "copies": copies,
        "new_missions": sorted(int(k) for k in changed.get("mission", ())
                               if str(k) not in {str(r["id"]) for r in originals.get("mission", ())}),
        "build_revision": BUILD_REVISION,
        "problems": problems,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8")
    return manifest


# ---------------------------------------------------------------------------- map copies
#
# A mod map made with "_copy" from a game map (Mod Studio's map copy) has new node ids at the same
# places on the same map art. What names the source's nodes has to follow:
#   - its own rows: spot route / map_route / auto_teleport, mission win_spot_id / special_spot_id /
#     random_line_spot (translated here);
#   - win conditions, which the client checks itself (DeploymentUIController$$CheckTypeComplete):
#     mission_win_type_config 1101 "spot,..." and 1309 "ally_team,spot" rows naming source nodes
#     get a copy for the map, and its win_type / lose_type / medal_type_silver / win_step (with the
#     mission_win_step_control chain) name the copies;
#   - what the server keeps by map id or shares with the source (team ai_content routes, ally
#     betray / transform nodes, data/spawn_tables.json, recorded runs): read through manifest
#     "copies" {"<map>": {"from": <source map>, "spots": {"<source node>": node}}} (missions.py).
COPY_TABLES = ("mission", "spot", "mission_win_type_config", "mission_win_step_control")
COPY_SPOT_FIELDS = {"mission": ("win_spot_id", "special_spot_id", "random_line_spot"),
                    "spot": ("route", "map_route", "auto_teleport")}
WIN_SPOT_ARGS = {1101: None, 1309: 1}       # condition type: which "," argument is a node (None: all)


def _copied_missions(mods):
    """{new map id: source map id} of the mods' mission rows made with _copy."""
    out = {}
    for m in mods:
        for p in m["tables"].get("mission", []):
            if isinstance(p, dict) and "_copy" in p and not p.get("_delete"):
                out[int(p["id"])] = int(p["_copy"])
    return out


def _swap(text, remap, only=None):
    """Numbers in text that are source nodes as the copy's (only: the "," position to touch)."""
    if only is None:
        return re.sub(r"\d+", lambda x: str(remap.get(int(x.group(0)), x.group(0))), str(text))
    parts = str(text).split(",")
    if only < len(parts) and parts[only].strip().isdigit():
        parts[only] = str(remap.get(int(parts[only]), parts[only].strip()))
    return ",".join(parts)


def full_map_information(text):
    """mission.map_information with each layer as "map w,h|visible w,h|offset x,y": MissionInfo.InitDeployment reads all
    three and stops the map loading (index out of range) when one is missing. A missing visible size is the map size,
    a missing offset 0,0."""
    out = []
    for layer in str(text or "").split(";"):
        parts = [p for p in layer.split("|") if p.strip()]
        if parts and len(parts) < 3:
            parts = parts + ([parts[0]] if len(parts) == 1 else []) + ["0,0"]
        out.append("|".join(parts))
    return ";".join(out)


LAYER_FIELDS = ("fog_length", "fog_color", "is_snow")     # one entry per layer, never more (fewer in a few game maps)


def match_layers(row):
    """A mission's per-layer fields to its map_information layers: MissionInfo.InitDeployment stops the map loading
    (index out of range) on a fog setting for a layer the map hasn't got, as when a two-layer template's map was cut
    to one layer. Longer fields are cut; a missing background name repeats the last one. Returns what changed."""
    n = str(row.get("map_information") or "").count(";") + 1
    out = []
    for f in LAYER_FIELDS:
        v = str(row.get(f) or "")
        if v and v.count(";") + 1 > n:
            row[f] = ";".join(v.split(";")[:n])
            out.append(f"{f} {v!r} cut to {row[f]!r} ({n} layer{'s' if n > 1 else ''})")
    bg = str(row.get("map_res_name") or "")
    if bg:
        names = bg.split(";")
        names = (names + [names[-1]] * n)[:n]
        if ";".join(names) != bg:
            row["map_res_name"] = ";".join(names)
            out.append(f"map_res_name {bg!r} made {row['map_res_name']!r} ({n} layer{'s' if n > 1 else ''})")
    return out


TILE_CENTERS = (7, 8, 9, 12, 13, 14, 17, 18, 19)


def tile_view(center):
    """The 5x5 tile cells (gun effect_grid_pos numbering) of the 3x3 the client draws around effect_grid_center."""
    return {center + dr + 5 * dc for dr in (-1, 0, 1) for dc in (-1, 0, 1)}


def tiles_in_view(guns, keys):
    """Mod dolls' tiles the stat page can draw: TilePrefabController.Init looks each buffed cell up in the 3x3 around
    effect_grid_center (GridPos.map25to9) and throws on one outside it, freezing the page; the center must be one
    of TILE_CENTERS. Cells outside are dropped, as is the doll's own cell 13. Returns what was changed, in words."""
    out = []
    for r in guns:
        if str(r["id"]) not in keys:
            continue
        center = int(r.get("effect_grid_center") or 13)
        if center not in TILE_CENTERS:
            out.append(f"T-Doll {r['id']}: tile view centre {center} can't be shown; centred on the doll")
            r["effect_grid_center"] = center = 13
        cells = [int(c) for c in str(r.get("effect_grid_pos") or "").replace(";", ",").split(",") if c.strip().lstrip("-").isdigit()]
        keep = [c for c in cells if c in tile_view(center) and c != 13]
        if keep != cells:
            gone = sorted(set(cells) - set(keep))
            out.append(f"T-Doll {r['id']}: buffed tile(s) {gone} dropped (outside the 3x3 the game shows, or the doll's own)")
            r["effect_grid_pos"] = ",".join(map(str, keep))
    return out


def _base_looks(mods):
    """{custom art code: the skin's code} of the art whose default look is a skin (custom_art "base"); later mods win."""
    out = {}
    for m in mods:
        for code, spec in (m.get("custom_art") or {}).items():
            spec = spec or {}
            if int(spec.get("base") or 0) and spec.get("from"):
                out[str(code)] = f"{spec['from']}_{int(spec['base'])}"
            else:
                out.pop(str(code), None)
    return out


def base_look_live2d(looks, tables):
    """A live2d row for each code in looks whose skin has Live2D: the skin's row (same motions, same Live2D model)
    under the new code, for the first gun using the code, as its default look. The client finds a doll's Live2D by
    its code (tools/custom_art.py). Returns the keys added."""
    rows = tables["live2d"]
    by_code = {r["code"]: r for r in rows}
    guns = {}
    for r in tables["gun"]:
        guns.setdefault(r.get("code"), int(r["id"]))
    next_id = max((int(r["id"]) for r in rows), default=0) + 1
    keys = set()
    for code, skin_code in sorted(looks.items()):
        src = by_code.get(skin_code)
        if src is None or code in by_code:
            continue
        rows.append(dict(src, id=next_id, code=code, fit_gun=guns.get(code, 0), skin=0))
        keys.add(str(next_id))
        next_id += 1
    return keys


def two_sided_lines(spots, keys):
    """Each map_route (the drawn links) of the maps with changed nodes lists every link at both of its ends, a one-way
    route too, as the game's maps do: DeploymentSpotController.CreateLines looks up the other end's line and stops the
    whole map from drawing (no nodes, no background) when it isn't there. curve_control keeps one entry per map_route
    entry; an added one takes the other end's curve. Returns the keys of the rows changed."""
    ids = lambda v: [x.strip() for x in str(v or "").split(",") if x.strip()]
    keys = {str(k) for k in keys}
    maps = {str(r.get("mission_id")) for r in spots if str(r["id"]) in keys}
    rows = {str(r["id"]): r for r in spots if str(r.get("mission_id")) in maps}
    curve = {}
    for sid, r in rows.items():
        cc = str(r.get("curve_control") or "").split("|")
        for i, o in enumerate(ids(r.get("map_route"))):
            curve[(sid, o)] = cc[i] if i < len(cc) and cc[i] else "0,0"
    ends = {sid: set(ids(r.get("map_route"))) | set(ids(r.get("route"))) for sid, r in rows.items()}
    for sid in rows:
        for o in list(ends[sid]):
            if o in ends:
                ends[o].add(sid)
    out = set()
    for sid, r in rows.items():
        have = ids(r.get("map_route"))
        extra = sorted(ends[sid] - set(have), key=lambda x: int(x) if x.lstrip("-").isdigit() else 0)
        if not extra:
            continue
        cc = [curve.get((sid, o), "0,0") for o in have]
        r["map_route"] = ",".join(have + extra)
        r["curve_control"] = "|".join(cc + [curve.get((o, sid), "0,0") for o in extra])
        out.add(sid)
    return out


# durability of a supply point (type 5: "<resupplies>") or repair point (type 8: "<resupplies>,<repairs>") left empty:
# the client offers a resupply only while uses are left (SpotAction$$get_limitCanSupply: StcSpot supplyTime > 0), so a
# mod map's supply points showed with no resupply. The game's own are almost all 1 and 99,99.
SPOT_USES = {5: "1", 8: "99,99"}


def supply_uses(spots, keys):
    """Give changed supply / repair points without durability the game's usual uses ("0" too: a field left empty is 0
    by now). Returns the keys of the rows changed."""
    keys, out = {str(k) for k in keys}, set()
    for r in spots:
        default = SPOT_USES.get(int(r.get("type") or 0))
        if default and str(r["id"]) in keys and str(r.get("durability") or "").strip() in ("", "0"):
            r["durability"] = default
            out.add(str(r["id"]))
    return out


PORTAL_LOOK = "1008,1009,1010"        # mission_effect_config: the game's teleporter entrance ...
PORTAL_EXIT_LOOK = "1011,1009,1012"   # ... and exit (Mod Studio map.js PORTAL_LOOK / PORTAL_EXIT_LOOK)


def portal_looks(spots, keys):
    """Changed nodes with a portal (auto_teleport "<to,...>|<marker>|<sides>:<from,...>") and no look (spot_effect) get
    the game's teleporter look, and the nodes they lead to the exit look, so portals saved before the studio set
    looks show in game. Returns the keys of the rows changed."""
    keys, out = {str(k) for k in keys}, set()
    by_id = {str(r["id"]): r for r in spots}
    exits = set()
    for r in spots:
        text = str(r.get("auto_teleport") or "").strip()
        if str(r["id"]) not in keys or not text or text == "0":
            continue
        exits |= {x for x in text.split("|")[0].split(",") if x.strip().isdigit()}
        if not str(r.get("spot_effect") or "").strip(" 0"):
            r["spot_effect"] = PORTAL_LOOK
            out.add(str(r["id"]))
    for x in exits:
        r = by_id.get(x.strip())
        if r is not None and not str(r.get("spot_effect") or "").strip(" 0") and not str(r.get("auto_teleport") or "").strip(" 0"):
            r["spot_effect"] = PORTAL_EXIT_LOOK
            out.add(str(r["id"]))
    return out


def copy_maps(copied, tables, changed):
    """Point each copied map at its own nodes (see above). Returns manifest "copies"."""
    out = {}
    if not copied:
        return out
    spots_of = {}
    for r in tables["spot"]:
        spots_of.setdefault(int(r["mission_id"]), []).append(r)
    missions = {int(r["id"]): r for r in tables["mission"]}
    conds = {int(r["id"]): r for r in tables["mission_win_type_config"]}
    steps = {str(r["id"]): r for r in tables["mission_win_step_control"]}
    place = lambda r: (int(r["coordinator_x"] or 0), int(r["coordinator_y"] or 0))
    for new, src in sorted(copied.items()):
        mine = {place(r): r for r in spots_of.get(new, [])}
        remap = {int(r["id"]): int(mine[place(r)]["id"]) for r in spots_of.get(src, []) if place(r) in mine}
        if not remap or new not in missions:
            continue
        out[str(new)] = {"from": src, "spots": {str(k): v for k, v in sorted(remap.items())}}
        for r in spots_of.get(new, []):
            for f in COPY_SPOT_FIELDS["spot"]:
                if r.get(f):
                    r[f] = _swap(r[f], remap)
            changed.setdefault("spot", set()).add(str(r["id"]))
        row = missions[new]
        for f in COPY_SPOT_FIELDS["mission"]:
            if row.get(f):
                row[f] = _swap(row[f], remap)
        base = new * 1000 if new * 1000 + 999 < 2 ** 31 else max(conds) + 1
        made = {}

        def cond_copy(cid):
            c = conds.get(int(cid))
            if c is None or int(c["type"]) not in WIN_SPOT_ARGS:
                return cid
            args = _swap(c["arguments"], remap, WIN_SPOT_ARGS[int(c["type"])])
            if args == str(c["arguments"]):
                return cid
            if int(cid) not in made:
                nid = base + len(made)
                while nid in conds:
                    nid += 1
                conds[nid] = dict(c, id=nid, arguments=args)
                tables["mission_win_type_config"].append(conds[nid])
                changed.setdefault("mission_win_type_config", set()).add(str(nid))
                made[int(cid)] = nid
            return str(made[int(cid)])

        swap_conds = lambda text: re.sub(r"\d+", lambda x: cond_copy(x.group(0)), str(text or ""))
        for f in ("win_type", "lose_type", "medal_type_silver"):
            if row.get(f):
                row[f] = swap_conds(row[f])
        # the win_step chain: copied when a step in it names a copied condition
        chain, todo = [], re.findall(r"\d+", str(row.get("win_step") or ""))
        while todo:
            sid = todo.pop()
            if sid in chain or sid not in steps:
                continue
            chain.append(sid)
            todo += re.findall(r"\d+", steps[sid]["next_id"] or "")
        if any(swap_conds(steps[s]["win_step"]) != steps[s]["win_step"] or
               swap_conds(steps[s]["lose_step"]) != steps[s]["lose_step"] for s in chain):
            ids = {}
            for s in sorted(chain):
                nid = base + 500 + len(ids)
                while str(nid) in steps:
                    nid += 1
                ids[s] = str(nid)
            swap_steps = lambda text: re.sub(r"\d+", lambda x: ids.get(x.group(0), x.group(0)), str(text or ""))
            for s in sorted(chain):
                r = steps[s]
                nr = dict(r, id=int(ids[s]), win_step=swap_conds(r["win_step"]), lose_step=swap_conds(r["lose_step"]),
                          next_id=swap_steps(r["next_id"]), lock_id=swap_steps(r["lock_id"]))
                steps[ids[s]] = nr
                tables["mission_win_step_control"].append(nr)
                changed.setdefault("mission_win_step_control", set()).add(ids[s])
            row["win_step"] = swap_steps(row["win_step"])
        changed.setdefault("mission", set()).add(str(new))
    return out


_COPIES = {"key": None, "copies": {}}


def copies():
    """Built map copies: {"<map>": {"from": source map, "spots": {"<source node>": node}}}."""
    try:
        key = (config.MODS_DISABLED, MANIFEST.stat().st_mtime_ns)
    except OSError:
        return {}
    if key != _COPIES["key"]:
        _COPIES.update(key=key, copies=(manifest() or {}).get("copies") or {})
    return _COPIES["copies"]


def _is_sorted(rows, fields):
    """Integer first column in ascending order (string-keyed tables are left as they are)."""
    if fields[0][1] == "string":
        return False
    keys = [int(r[fields[0][0]]) for r in rows]
    return keys == sorted(keys)


def _sort_key(k):
    return (0, int(k)) if k.lstrip("-").isdigit() else (1, k)


# the keys gfserver/missions.py _spawn and _spawn_allies read
SPAWN_KEYS = {"spot", "spots", "teams", "start", "from_turn", "to_turn", "every", "chance", "max", "enemy_owned",
              "one_of", "blind", "queue", "while_alive", "min_kills", "max_kills", "if_special", "unless_special",
              "after_killed", "after_destroyed", "our_turn", "min_casts", "not_ours", "ally", "owner", "side"}


def _merged_map_rules(mods):
    """{mission id (str): {"spawns": [...]}}; a later mod's rules for a map replace the earlier ones."""
    out = {}
    for m in mods:
        for mid, rules in (m.get("map_rules") or {}).items():
            if not str(mid).lstrip("-").isdigit():
                raise ModError(f"{m['name']}: map_rules key {mid!r} must be a mission id")
            if "icon" in (rules or {}) and not isinstance(rules["icon"], str):
                raise ModError(f"{m['name']}: map {mid} icon must be an icon name, e.g. \"Nyto_black\"")
            for r in (rules or {}).get("spawns") or []:
                bad = set(r) - SPAWN_KEYS - {k for k in r if k.startswith("_")}
                if bad:
                    raise ModError(f"{m['name']}: map {mid} spawn rule has unknown key(s) {sorted(bad)}")
                if not ("spot" in r or r.get("spots")) or not (r.get("teams") or r.get("queue")):
                    raise ModError(f"{m['name']}: map {mid} spawn rule needs a spot and teams: {r}")
            out[str(int(mid))] = rules
    return out


# map_skill_rules: what a mod's map skills (fairies) do beyond what their rows can say (missions.py runs them).
#   "buffs": {"<mission_buff_config id>": {
#       "free_move": "engaging"     moves onto an enemy cost no AP
#       "after_move": <buff id>     after each move (not a swap) the unit's copy becomes that buff (0: it goes)
#       "after_battle": <buff id>   the same after each battle
#       "plain_move": <buff id>     the same after a move onto a node without an enemy
#       "engaged_gives": [buff ids] at the next startTurn the unit gets the n-th of these (the last one past the
#                                   end) for n moves onto enemies made while it had the buff}}
#   "spots": {"<special_spot_config id>": {"aura": {"range": nodes, "buff": id}}}: while the special spot is out,
#       our doll echelons within range of it have the buff, and lose it once out of range of every such spot
SKILL_RULE_KEYS = {"free_move", "after_move", "after_battle", "plain_move", "engaged_gives"}


def _merged_skill_rules(mods):
    """{"buffs": {id: rule}, "spots": {id: rule}}; a later mod's rule for an id replaces the earlier one."""
    out = {"buffs": {}, "spots": {}}
    for m in mods:
        got = m.get("map_skill_rules") or {}
        bad = set(got) - set(out)
        if bad:
            raise ModError(f"{m['name']}: map_skill_rules has unknown key(s) {sorted(bad)}")
        for part in out:
            for key, rule in (got.get(part) or {}).items():
                if not str(key).isdigit() or not isinstance(rule, dict):
                    raise ModError(f"{m['name']}: map_skill_rules {part} {key!r}: needs a row id and a rule object")
                if part == "buffs" and set(rule) - SKILL_RULE_KEYS:
                    raise ModError(f"{m['name']}: map_skill_rules buff {key} has unknown key(s) "
                                   f"{sorted(set(rule) - SKILL_RULE_KEYS)}")
                if part == "spots" and (set(rule) != {"aura"} or not {"range", "buff"} <= set(rule["aura"] or {})):
                    raise ModError(f"{m['name']}: map_skill_rules spot {key} needs {{\"aura\": {{\"range\", \"buff\"}}}}")
                out[part][str(int(key))] = rule
    return out if out["buffs"] or out["spots"] else {}


def check_skill_rules(rules, tables, files, schema, load_table=None):
    """Rule ids and the buffs they give must be rows of mission_buff_config / special_spot_config."""
    if not rules:
        return []

    def ids(t):
        if t not in tables:
            tid, fields = schema[t]
            tables[t] = list(load_table(t)) if load_table else stc.parse(files[f"{tid}.stc"], fields, tid)
        return {int(r["id"]) for r in tables[t]}
    buffs, spots = ids("mission_buff_config"), ids("special_spot_config")
    problems = []
    for key, rule in rules.get("buffs", {}).items():
        named = [int(key)] + [int(rule[k]) for k in ("after_move", "after_battle", "plain_move") if int(rule.get(k) or 0)]
        named += [int(x) for x in rule.get("engaged_gives") or []]
        problems += [f"map_skill_rules buff {key}: mission buff {b} not found" for b in named if b not in buffs]
    for key, rule in rules.get("spots", {}).items():
        if int(key) not in spots:
            problems.append(f"map_skill_rules spot {key}: special spot not found")
        if int(rule["aura"]["buff"]) not in buffs:
            problems.append(f"map_skill_rules spot {key}: mission buff {rule['aura']['buff']} not found")
    return problems


def check_map_rules(rules, tables, files, schema, load_table=None):
    """Spawn rules must name spots of their own map and enemy teams that exist."""
    def load(t):
        if t not in tables:
            tid, fields = schema[t]
            tables[t] = list(load_table(t)) if load_table else stc.parse(files[f"{tid}.stc"], fields, tid)
        return tables[t]
    spot_map = {int(r["id"]): int(r["mission_id"]) for r in load("spot")}
    teams = {int(r["id"]) for r in load("enemy_team")}
    problems = []
    for mid, rule_set in rules.items():
        for r in rule_set.get("spawns") or []:
            for sid in [int(x) for x in r.get("spots") or [r["spot"]]]:
                if spot_map.get(sid) != int(mid):
                    problems.append(f"map {mid}: spawn spot {sid} is not a node of this map")
            known = {int(x["id"]) for x in load("ally_team")} if r.get("ally") else teams
            wanted = [t.get("team") for t in r.get("teams") or []] + list(r.get("queue") or [])
            missing = [t for t in wanted if int(t or 0) not in known]
            if missing:
                problems.append(f"map {mid}: spawn teams {missing} not found")
    return problems


# HomeEventBarController$$AutoFit lays out at most 16 banners; past that "show all" indexes an empty list
MAX_BANNERS = 16


def _merged_banners(mods):
    """Home screen banners [{"event", "pic"}]; a later mod's banner for the same event replaces the earlier one."""
    out = {}
    for m in mods:
        for b in m.get("banners") or []:
            bad = set(b) - {"event", "pic"} - {k for k in b if k.startswith("_")}
            if bad or not b.get("event") or not b.get("pic"):
                raise ModError(f"{m['name']}: a banner needs an event and a pic, and nothing else: {b}")
            out[int(b["event"])] = {"event": int(b["event"]), "pic": str(b["pic"])}
    if len(out) > MAX_BANNERS:
        raise ModError(f"{len(out)} home screen banners; the client can lay out {MAX_BANNERS}")
    return list(out.values())


def check_banners(banners, tables, files, schema, load_table=None):
    """A banner opens its event through OPSConfig.GoToSceneByEventID, so the event has to exist."""
    if not banners:
        return []
    if "mission_event" in tables:
        rows = tables["mission_event"]
    else:
        tid, fields = schema["mission_event"]
        rows = list(load_table("mission_event")) if load_table else stc.parse(files[f"{tid}.stc"], fields, tid)
    events = {int(r["id"]) for r in rows}
    return [f"banner: mission_event {b['event']} not found" for b in banners if b["event"] not in events]


def _merged_grants(mods):
    """{kind: [{"id": n, ...options}]}; a later mod's entry for the same id replaces the earlier one."""
    out = {}
    for m in mods:
        for kind, entries in m["grant"].items():
            for e in entries:
                e = dict(e) if isinstance(e, dict) else {"id": e}
                if "id" not in e:
                    raise ModError(f"{m['name']}: grant {kind} entry without an id: {e}")
                e["id"] = int(e["id"])
                allowed = OPTIONS.get(kind, {})
                bad = [k for k in e if k != "id" and k not in allowed]
                if bad:
                    raise ModError(f"{m['name']}: grant {kind} {e['id']}: unknown option(s) {bad}")
                lst = out.setdefault(kind, [])
                lst[:] = [x for x in lst if x["id"] != e["id"]] + [e]
    return out


# ---------------------------------------------------------------------------- runtime

def manifest():
    """The built mod manifest, or None when no mods are built (or they are switched off)."""
    if config.MODS_DISABLED or not MANIFEST.is_file():
        return None
    try:
        return json.loads(MANIFEST.read_text("utf-8"))
    except ValueError:
        return None


def stale():
    """True when mods/ differs from what was last built (tools/build_mods.py needs a re-run)."""
    try:
        mods = discover()
    except ModError:
        return True
    m = manifest()
    if m is None:
        return bool(mods)
    return (m.get("digest") != digest(mods) or [x["name"] for x in m["mods"]] != [x["name"] for x in mods]
            or (bool(mods) and m.get("build_revision", 2) != BUILD_REVISION))


def new_mission(mission_id):
    """The map is one a mod made (not a game map a mod changed)."""
    return int(mission_id) in ((manifest() or {}).get("new_missions") or ())


def map_rules(mission_id):
    """A modded map's server-side rules (enemy spawn tables), or None."""
    m = manifest()
    return ((m or {}).get("map_rules") or {}).get(str(mission_id))


_SKILL_RULES = {}


def skill_rules():
    """The mods' map_skill_rules as {"buffs": {int id: rule}, "spots": {int id: rule}} (empty without mods).
    Read on every map reply, so kept until the manifest changes."""
    try:
        stamp = (config.MODS_DISABLED, MANIFEST.stat().st_mtime_ns)
    except OSError:
        stamp = None
    if _SKILL_RULES.get("stamp") != stamp or "rules" not in _SKILL_RULES:
        got = ((manifest() or {}).get("map_skill_rules") or {}) if stamp else {}
        _SKILL_RULES.update(stamp=stamp, rules={part: {int(k): v for k, v in (got.get(part) or {}).items()}
                                                for part in ("buffs", "spots")})
    return _SKILL_RULES["rules"]


def banners(man=None):
    """The reply's "banner" list for ServerInfo.RequestBannerAndAnnounce (EventBannerInfo$$.ctor). Type 1 is
    EventCampaign: HomeEventBarItemController$$OnPointerClick opens the second number of "extra" as a
    mission_event id; the first is unused for this type. pic is a path in the client's bundles, which
    client_patch/offline_banners.lua loads, since the client would otherwise download activity/<pic> from the CDN."""
    m = manifest() if man is None else man
    return [{"id": b["event"], "pic": b["pic"], "type": 1, "order": i, "delay": 5, "start_time": "2000-01-01 00:00:00",
             "end_time": "2037-12-31 23:59:59", "extra": f"1-{b['event']}", "iftimelimit": False}
            for i, b in enumerate((m or {}).get("banners") or [])]


def package_file(requested):
    """The built package for a requested stc_<data_version>....zip name, else None."""
    m = manifest()
    if m and m["mods"] and requested.startswith("stc_" + m["data_version"]):
        p = BUILD_DIR / m["zip"]
        return p if p.is_file() else None
    return None


GUN_OPTIONS = {"level": (1, 120), "number": (1, 5), "skill1": (1, 10), "skill2": (1, 10), "enhance": (0, 1),
               "mod": (0, 3)}       # mod: Neural Upgrade steps; above level 100 needs one
SANGVIS_OPTIONS = {"max": (0, 1)}
FAIRY_OPTIONS = {"max": (0, 1)}
EQUIP_OPTIONS = {"count": (1, 99)}
SQUAD_OPTIONS = {"max": (0, 1)}
ITEM_OPTIONS = {"count": (1, 9999)}     # topped back up to count at each sign-in
OPTIONS = {"guns": GUN_OPTIONS, "sangvis": SANGVIS_OPTIONS, "fairies": FAIRY_OPTIONS, "equips": EQUIP_OPTIONS,
           "squads": SQUAD_OPTIONS, "items": ITEM_OPTIONS}
MOD_OFFSET = 20000      # a doll's Neural Upgrade row


def apply_grants(state, uid, man=None):
    """Give the save what the mods grant, once each (missions are opened in mission_with_user_info).

    "grant": {"guns": [8001 or {"id": 8001, "level": 100, "number": 5, "skill1": 10, "skill2": 10}],
              "sangvis": [...], "fairies": [...], "missions": [...], "equips": [{"id", "count": copies}],
              "squads": [{"id", "max": 1}] (HOCs; max: level 100, 5 stars, research and skills maxed, its chips at +20),
              "items": [item ids: one of each, e.g. a mod's
              own profile picture or home background; {"id", "count": n} keeps n of it, topped up at each sign-in]}
    Granted ids are remembered in the save's "_mod_grants". When a doll's options change in a later
    build, the granted doll is updated to match. Granted dolls are locked at full affection; granted equipment
    is at its top level with full calibration (copies granted by earlier builds too, once). Returns
    {kind: [ids added or updated]}.
    """
    m = manifest() if man is None else man
    if not m or not (m.get("grant") or m.get("renumber")):
        return {}
    from . import factory, missions, workshop
    done = state.setdefault("_mod_grants", {})
    _renumber(state, done, m.get("renumber") or [])
    if not m.get("grant"):
        return {}
    applied = done.setdefault("_options", {})
    added = {}
    for kind, entries in m["grant"].items():
        for e in entries:
            e = e if isinstance(e, dict) else {"id": e}
            unit, opts = int(e["id"]), {k: v for k, v in e.items() if k != "id"}
            key = f"{kind}:{unit}"
            if unit in done.get(kind, []) and not applied.get(f"{key}:kept"):
                _keep(state, kind, unit)
                applied[f"{key}:kept"] = 1
            if unit in done.get(kind, []):
                if kind == "items" and opts.get("count"):
                    from . import squads
                    rec = squads._item(state, unit)
                    if int(rec["number"] or 0) < int(opts["count"]):
                        rec["number"] = str(int(opts["count"]))
                        added.setdefault(kind, []).append(unit)
                elif kind == "guns" and opts and applied.get(key) != opts:
                    rec = next((g for g in state.get("gun_with_user_info", [])
                                if int(g["gun_id"]) in (unit, unit + MOD_OFFSET)), None)
                    if rec is not None:
                        _set_gun(rec, unit, opts)
                        applied[key] = opts
                        added.setdefault(kind, []).append(unit)
                elif kind == "sangvis" and opts and applied.get(key) != opts:
                    rec = next((r for r in state.get("sangvis_with_user_info", []) if r["sangvis_id"] == str(unit)), None)
                    if rec is not None:
                        _max_sangvis(rec, unit)
                        applied[key] = opts
                        added.setdefault(kind, []).append(unit)
                elif kind == "equips" and applied.get(key) != opts:
                    more = int(opts.get("count") or 1) - int((applied.get(key) or {}).get("count") or 1)
                    for _ in range(max(0, more)):       # a higher count in a later build: the extra copies
                        workshop.max_equip(workshop.new_equip(state, unit))
                    applied[key] = opts
                    if more > 0:
                        added.setdefault(kind, []).append(unit)
                elif kind == "squads" and opts.get("max") and applied.get(key) != opts:
                    rec = _squad_record(state, unit)
                    if rec is not None:
                        _max_squad(state, rec, unit)
                        applied[key] = opts
                        added.setdefault(kind, []).append(unit)
                elif kind == "fairies" and opts.get("max") and applied.get(key) != opts:
                    rec = max((f for f in (state.get("fairy_with_user_info") or {}).values() if f["fairy_id"] == str(unit)),
                              key=lambda f: int(f["id"]), default=None)     # the newest: the one granted
                    if rec is not None:
                        _max_fairy(rec)
                        applied[key] = opts
                        added.setdefault(kind, []).append(unit)
                continue
            if kind == "guns" and unit in factory.guns():
                rec = factory.new_gun_record(state, unit, uid)
                _keep_gun(rec)
                if opts:
                    _set_gun(rec, unit, opts)
                    applied[key] = opts
            elif kind == "sangvis" and unit in _sangvis():
                rec = new_sangvis_record(state, unit, uid)
                if opts.get("max"):
                    _max_sangvis(rec, unit)
                    applied[key] = opts
            elif kind == "fairies" and unit in workshop.fairies():
                rec = workshop.new_fairy(state, unit, workshop._talents()[0])
                if opts.get("max"):
                    _max_fairy(rec)
                    applied[key] = opts
            elif kind == "squads" and _squad_record(state, unit) is None and unit in _squads():
                from . import squads
                rec = squads.add_squad(state, {"squad_id": unit})["squad_info"]
                if opts.get("max"):
                    _max_squad(state, rec, unit)
                    applied[key] = opts
            elif kind == "equips" and unit in _equips():
                for _ in range(max(1, min(99, int(opts.get("count") or 1)))):
                    workshop.max_equip(workshop.new_equip(state, unit))
                applied[key] = opts
            elif kind == "missions" and unit in missions._missions():
                missions._mission_record(state, unit)["is_open"] = "1"
            elif kind == "items":
                from . import squads
                rec = squads._item(state, unit)
                rec["number"] = str(max(int(opts.get("count") or 1), int(rec["number"] or 0)))
            else:
                continue
            done.setdefault(kind, []).append(unit)
            applied[f"{key}:kept"] = 1
            added.setdefault(kind, []).append(unit)
    return added


# save records of each renumber kind: (state key, id field)
RENUMBER_RECORDS = {"guns": [("gun_with_user_info", "gun_id")], "sangvis": [("sangvis_with_user_info", "sangvis_id")],
                    "fairies": [("fairy_with_user_info", "fairy_id")], "squads": [("squad_with_user_info", "squad_id")],
                    "equips": [("equip_with_user_info", "equip_id")], "items": [("item_with_user_info", "item_id")],
                    "missions": [("mission_with_user_info", "mission_id")],
                    "enemy_teams": [("targettrain_collect_user_info", "enemy_team_id")]}


def _renumber(state, done, entries):
    """Move a save to a mod's new ids, once per entry: {"id": tag, "<kind>": {"<old id>": new id}} (kinds of
    RENUMBER_RECORDS). Equipment moved to 0 is removed; that is only done for saves with the mod's earlier grants."""
    seen = done.setdefault("_renumbered", [])
    for r in entries:
        tag = str(r.get("id"))
        if tag in seen:
            continue
        seen.append(tag)
        for kind, records in RENUMBER_RECORDS.items():
            moves = {int(k): int(v) for k, v in (r.get(kind) or {}).items()}
            if not moves or (kind == "equips" and 0 in moves.values() and not done.get("equips")):
                continue
            for skey, field in records:
                recs = state.get(skey) or {}
                rows = recs.values() if isinstance(recs, dict) else recs
                gone = []
                for rec in rows:
                    old = int(rec.get(field) or 0)
                    if old in moves:
                        if moves[old]:
                            rec[field] = moves[old] if isinstance(rec[field], int) else str(moves[old])
                        else:
                            gone.append(rec)
                if gone:
                    if isinstance(recs, dict):
                        for k in [k for k, v in recs.items() if any(v is g for g in gone)]:
                            del recs[k]
                    else:
                        recs[:] = [x for x in recs if not any(x is g for g in gone)]
            if kind in done:
                done[kind] = [moves.get(i, i) for i in done[kind] if moves.get(i, 1)]
            applied = done.setdefault("_options", {})
            moved = {}
            for key in [k for k in applied if k.split(":")[0] == kind]:
                old = int(key.split(":")[1])
                value = applied.pop(key)
                if moves.get(old, old):
                    moved[key.replace(f":{old}", f":{moves.get(old, old)}", 1)] = value
            applied.update(moved)


def _keep_gun(rec):
    rec["favor"] = str(int(rec.get("max_favor") or 1000000))
    rec["is_locked"] = "1"


def _keep(state, kind, unit):
    """A granted doll locked at full affection, granted equipment maxed: for grants made before this was done."""
    from . import workshop
    if kind == "guns":
        for g in state.get("gun_with_user_info", []):
            if int(g["gun_id"]) in (unit, unit + MOD_OFFSET):
                _keep_gun(g)
                break
    elif kind == "equips":
        eqs = state.get("equip_with_user_info") or {}
        for r in (eqs.values() if isinstance(eqs, dict) else eqs):
            if str(r.get("equip_id")) == str(unit):
                workshop.max_equip(r)


def _set_gun(rec, gun_id, opts):
    """Apply grant options (level, dummy links, skill levels) to a doll record in the save."""
    from . import factory, missions
    v = {k: max(lo, min(hi, int(opts[k]))) for k, (lo, hi) in GUN_OPTIONS.items() if k in opts}
    if "mod" in v:
        v["mod"] = v["mod"] if gun_id + MOD_OFFSET in factory.guns() else 0     # no upgrade row: none
        rec["if_modification"] = str(v["mod"])
        rec["gun_id"] = str(gun_id + MOD_OFFSET if v["mod"] else gun_id)      # the client reads the upgrade row's id
    modded = int(rec.get("if_modification") or 0) > 0
    level = min(v.get("level", int(rec["gun_level"])), 120 if modded else 100)
    number = v.get("number", int(rec["number"]))
    rec["gun_level"], rec["gun_exp"], rec["number"] = str(level), str(missions._level_exp()[level]), str(number)
    rec["life"] = str(factory.gun_life(gun_id + MOD_OFFSET if modded else gun_id, level, number))   # full HP
    for k in ("skill1", "skill2"):
        if k in v and (k == "skill1" or int(rec.get("if_modification") or 0) or int(factory.guns()[gun_id]["skill2"] or 0)):
            rec[k] = str(v[k])      # no second skill on a doll that has none
    if v.get("enhance"):
        for k, n in factory.gun_enhancement(gun_id + MOD_OFFSET if modded else gun_id, level).items():
            rec[k] = str(n)


def _squads():
    return {int(r["id"]): r for r in stc.table("squad")}


def _squad_record(state, squad_id):
    rows = state.get("squad_with_user_info") or {}
    return next((q for q in (rows.values() if isinstance(rows, dict) else rows) if str(q["squad_id"]) == str(squad_id)), None)


def _max_squad(state, rec, squad_id):
    """Level 100, 5 stars, research and skills at their highest, full HP, and the HOC's chips at their top level."""
    from . import squads
    row = _squads()[squad_id]
    exp = max((int(r["lv"]), int(r["exp"])) for r in stc.table("squad_exp"))
    group = int(row.get("advanced_bonus") or 0)
    research = max([int(r["lv"]) for r in stc.table("squad_advanced_bonus") if int(r["id"]) // 100 == group] or [0])
    rec.update(squad_level=str(exp[0]), squad_exp=str(exp[1]), rank="5", advanced_level=str(research),
               skill1="10", skill2="10", skill3="10")
    if not state.get("chip_with_user_info"):
        state["chip_with_user_info"] = {}      # sent as [] while empty
    top = max((int(r["lv"]), int(r["exp"])) for r in stc.table("squad_chip_exp"))
    for chip in stc.table("squad_chip"):
        if int(chip["squad_id"]) == squad_id:
            c = squads._chip(state, chip["id"])
            if c is not None and int(c.get("chip_level") or 0) < top[0]:
                c.update(chip_level=str(top[0]), chip_exp=str(top[1]))
    rec["life"] = str(squads.panel_attribute(state, rec, "hp"))


def _max_fairy(rec):
    """Level 100, 5 stars, skill 10."""
    rec.update(fairy_lv="100", fairy_exp="9999000", quality_lv="5", quality_exp="3000", skill_lv="10")


def _sangvis():
    return {int(r["id"]): r for r in stc.table("sangvis")}


def _equips():
    return {int(r["id"]) for r in stc.table("equip")}


def sangvis_life(sangvis_id, unit=None):
    """Whole-unit HP (doc/stc-guide/10; exact for every unit of a recorded save), of a save record's level, stars,
    size and resolution, else at level 100, 5 stars, size 5 and max resolution:
    ceil((res_hp + (level + 39) x ratio_hp x eat x size x adv_hp x class_hp / 1e8 / formation) x models)."""
    from . import missions
    row = _sangvis()[sangvis_id]
    unit = unit or {}
    cls = next(r for r in stc.table("sangvis_type") if r["id"] == row["type"])
    stars = int(unit.get("sangvis_advance") or 5)
    adv = next((r for r in stc.table("sangvis_advance") if r["lv"] == stars), {"advance_hp": 0})
    own = [r for r in stc.table("sangvis_resolution") if r["group_id"] == row["resolution"]]
    lv = int(unit["sangvis_resolution_level"]) if unit.get("sangvis_resolution_level") not in (None, "") else None
    res = (next((r for r in own if r["lv"] == lv), None) if lv is not None else max(own, key=lambda r: r["lv"], default=None)) \
        or {"resolution_hp": 0, "resolution_number": 1}
    shapes = dict(x.split(":") for x in missions._game_config("sangvis_shape_val", "0:100").split(",") if ":" in x)
    size = float(shapes.get(str(unit.get("sangvis_shape_n", 5)), 100))
    level = min(100, int(unit.get("sangvis_level") or 100))
    per = ((level + 39) * float(row["ratio_hp"] or 0) * float(row["eat_ratio"] or 0) * size * float(adv["advance_hp"])
           * float(cls["basic_hp"]) / 1e8 / max(1, int(row["formation"] or 1)))
    return math.ceil(round((float(res["resolution_hp"] or 0) + per) * int(res["resolution_number"] or 1), 6))


def _max_sangvis(rec, sangvis_id):
    """Level 100, 5 stars, size 5, max resolution, every skill at its class's maximum, full HP."""
    row = _sangvis()[sangvis_id]
    cls = next(r for r in stc.table("sangvis_type") if r["id"] == row["type"])
    caps = [int(x) for x in str(cls["skills_max_lv"] or "10,10,5,5").split(",")] + [5, 5, 5, 5]
    exp = sum(int(r["exp"]) for r in stc.table("sangvis_exp") if int(r["lv"]) < 100)
    rec.update({"sangvis_level": "100", "sangvis_exp": str(exp), "sangvis_advance": "5", "sangvis_resolution": "4",
                "sangvis_resolution_level": "4", "sangvis_shape_n": "5", "life": str(sangvis_life(sangvis_id))})
    for i, f in enumerate(("skill1", "skill2", "skill3", "skill_advance")):
        has = int(row[f] or 0) != 0
        rec[f] = str(caps[i] if caps[i] and has else (1 if has else 0))


def new_sangvis_record(state, sangvis_id, uid):
    """A level-1 Coalition unit in the save's sangvis_with_user_info format (fields as recorded)."""
    ids = [int(r["id"]) for r in state.get("sangvis_with_user_info", [])]
    row = _sangvis()[sangvis_id]
    rec = {
        "id": str(max(ids, default=0) + 1), "user_id": str(uid), "sangvis_id": str(sangvis_id),
        "sangvis_exp": "0", "sangvis_level": "1", "sangvis_advance": "1", "sangvis_resolution": "1",
        "sangvis_resolution_level": "1", "sangvis_shape_n": "0", "sangvis_is_special": "0",
        "skill1": "1", "skill2": "1" if int(row["skill2"] or 0) else "0",
        "skill3": "1" if int(row["skill3"] or 0) else "0", "skill_advance": "1",
        "chip1": "0", "chip2": "0", "can_click": "0",
        "favor": "0", "favor_toplimit": "1000000", "max_favor": "1000000",
        "life": "0",
        "sign": "0", "soul_bond": "0", "soul_bond_time": "0", "skin": "0", "special_effect": "0",
        "is_locked": "0", "is_collect": "0",
    }
    rec["life"] = str(max(1, sangvis_life(sangvis_id, rec)))
    state.setdefault("sangvis_with_user_info", []).append(rec)
    collected = state.setdefault("sangvis_capture_collect_info", [])
    if str(sangvis_id) not in collected:
        collected.append(str(sangvis_id))
    return rec
