"""Mod Studio designs: load, create, save and delete the simplified entries (see models.py, skills.py).

Each mod's maps are listed as one entry of the Campaign tab (mod.json "campaign", expanded by
gfserver/mods.py); a map's stage number is its place in that list.
"""
import json

import models
import combos
import skills
import studio as w
import content
import guard
import scenes

GRANT_DOLL = {"level": 100, "number": 5, "skill1": 10, "skill2": 10, "enhance": 1}
GRANT_UPGRADED = dict(GRANT_DOLL, level=120, mod=3)      # a doll with a Neural Upgrade comes fully upgraded
SPEQ_TEMPLATE = {18: 83, 19: 60, 20: 431}         # a game exclusive item of each slot a new one starts from
FAIRY_TEMPLATE = 1                  # Warrior Fairy
HOC_TEMPLATE = {1: 1, 2: 3, 3: 2}   # a game HOC of each type a new one starts from: BGM-71, 2B14, AGS-30
GRANT_MAX = {"max": 1}


# ---------------------------------------------------------------------------- the Campaign tab entry

def campaign(mod_name, create=False):
    """The mod's Campaign tab entry {"name", "description", "missions": [ids in list order]}. A mod made
    with a numbered chapter is moved to one, keeping its maps in stage order."""
    mod = w.load_mod(mod_name)
    c = mod["meta"].get("campaign")
    if c or not create:
        return c or None
    old = mod["meta"].pop("chapter", None) or {}
    mine = sorted((r for r in mod["tables"].get("mission", []) if old.get("number") and int(r.get("campaign") or 0) == int(old["number"])),
                  key=lambda r: int(r.get("sub") or 0))
    c = {"name": old.get("name") or mod["meta"].get("name", mod_name), "description": old.get("description") or mod["meta"].get("description", ""),
         "missions": [int(r["id"]) for r in mine]}
    mod["meta"]["campaign"] = c
    w.save_mod(mod_name, mod)
    return c


def set_campaign(mod_name, name=None, description=None):
    c = campaign(mod_name, create=True)
    mod = w.load_mod(mod_name)
    if name is not None:
        c["name"] = name
    if description is not None:
        c["description"] = description
    mod["meta"]["campaign"] = c
    w.save_mod(mod_name, mod)
    return c


def _place_map(mod, mid, position):
    """Put a map at its stage number (1-based) in the mod's Campaign entry."""
    order = [i for i in mod["meta"]["campaign"].get("missions", []) if int(i) != int(mid)]
    order.insert(max(0, min(len(order), int(position or 1) - 1)), int(mid))
    mod["meta"]["campaign"]["missions"] = order


# ---------------------------------------------------------------------------- helpers

def _stored(mod, table, key):
    return next((r for r in mod["tables"].get(table, []) if str(r.get(w.key_of(table))) == str(key)), None)


def _flags(mod, table, key):
    stored = _stored(mod, table, key) if mod else None
    return {"in_mod": stored is not None, "copy": (stored or {}).get("_copy"),
            "in_base": str(key) in {str(r[w.key_of(table)]) for r in w.base().table(table)}}


def _save_row(mod, mod_name, table, row, copy_from):
    st = w.stored_row(table, row, copy_from, mod_name)
    w.put_rows(mod, table, [] if w.unchanged_override(table, st, mod_name) else [st], remove_keys=[row[w.key_of(table)]])


def _save_index(mod, mod_name, row, index, name):
    """Give the enemy its own Enemy Index entry when its description or skills differ from the entry it shows
    (a copy of that entry; this mod's own entry is rewritten in place)."""
    sub = str(row.get("enemy_illustration_sub_id") or "")
    text = w.world_text()
    clean = lambda s: str(s or "").strip()
    want = {"intro": clean(index.get("intro")), "tips": clean(index.get("tips")),
            "skills": [{"name": clean(s.get("name")), "text": clean(s.get("text"))} for s in index.get("skills") or []
                       if clean(s.get("name")) or clean(s.get("text"))]}
    now = models.enemy_index(w, sub, text)
    own = sub != "" and _flags(mod, "enemy_illustration", sub)["in_mod"] and not _flags(mod, "enemy_illustration", sub)["in_base"]
    if not own and {k: now[k] for k in want} == want:
        return
    ills = w.world_index("enemy_illustration")
    if own:
        ill, copy = dict(ills[sub]), _stored(mod, "enemy_illustration", sub).get("_copy")
    else:
        new_sub = w.free_ids("enemy_illustration")[0]
        base = ills.get(sub) or dict(w.blank_row("enemy_illustration"), type=3, code=row.get("code") or "", forces=1,
                                     spine_scale="100,100,1", launch_time="2016-5-20 00:00:00")
        ill, copy = dict(base, sub_id=new_sub, id=new_sub // 1000), (sub if sub in ills else None)
    base_skills = {str(r["id"]) for r in w.base().table("enemy_illustration_skill")}
    mine = {str(r["id"]) for r in mod["tables"].get("enemy_illustration_skill", [])} - base_skills
    old = [x for x in str(ill.get("enemy_skill") or "").split(",") if x.strip() in mine] if own else []
    n = len(want["skills"])
    ids = [int(x) for x in old[:n]] + w.free_ids("enemy_illustration_skill", max(0, n - len(old)))
    for i, s in zip(ids, want["skills"]):
        srow = w.coerce_row("enemy_illustration_skill", dict(w.blank_row("enemy_illustration_skill"), id=i))
        w.own_texts("enemy_illustration_skill", srow, {"name": s["name"], "description": s["text"]}, mod)
        _save_row(mod, mod_name, "enemy_illustration_skill", srow, None)
    for x in old[n:]:
        w.put_rows(mod, "enemy_illustration_skill", [], remove_keys=[x])
        for f in w.TEXT_FIELDS["enemy_illustration_skill"]:
            mod["meta"]["text"].pop(w.text_key("enemy_illustration_skill", f, x), None)
    ill["enemy_skill"] = ",".join(str(i) for i in ids)
    ill = w.coerce_row("enemy_illustration", ill)
    w.own_texts("enemy_illustration", ill, {"name": name, "sub_name": name, "introduce": want["intro"],
                                            "counter": want["tips"]}, mod)
    _save_row(mod, mod_name, "enemy_illustration", ill, copy)
    row["enemy_illustration_sub_id"] = ill["sub_id"]


def _open_slot(mod, mod_name, gun_id, category, etype):
    """Let doll `gun_id` wear equipment of type `etype`: the client only fits equipment whose type is listed in the
    doll's slot of that category (type_equipN "category;type,..."), as SCAR-L's "2;8,19" takes her exclusive ammo."""
    row = _stored(mod, "gun", gun_id) or w.world_index("gun").get(str(gun_id))
    if row is None or not category:
        return
    row = dict(w.world_index("gun").get(str(gun_id)) or {}, **row)
    for i in range(1, 5):
        cat, _, types = str(row.get(f"type_equip{i}") or "").partition(";")
        if cat.strip() == str(category):
            listed = [t for t in types.split(",") if t.strip()]
            if str(etype) not in listed:
                row[f"type_equip{i}"] = f"{cat};{','.join(listed + [str(etype)])}"
                _save_row(mod, mod_name, "gun", w.coerce_row("gun", row), row.get("_copy"))
            return


def models_catalog(kind):
    """Model/art choices: one entry per code, named after a unit that uses it."""
    table = {"gun": "gun", "sangvis": "sangvis", "enemy": "enemy_character_type", "equip": "equip", "fairy": "fairy",
             "hoc": "squad"}[kind]
    text = w.world_text()
    seen = {}
    for r in w.world_table(table):
        code = r.get("code")
        if code and code not in seen:
            seen[code] = {"id": code, "code": code, "name": w.text_of(text, r.get("name")) or r.get("en_name") or code}
    return sorted(seen.values(), key=lambda x: x["name"].lower())


# ---------------------------------------------------------------------------- load / new

def get(mod_name, kind, eid):
    d = _get(mod_name, kind, eid)
    if kind in content.KINDS or kind in scenes.KINDS:
        return d
    d["history"] = guard.info(mod_name, kind, eid)
    if kind == "unit":
        d["helpers"] = guard.helpers(d)
    if kind == "skill":
        d["locked"] = guard.links(d)
    return d


def _get(mod_name, kind, eid):
    if kind in scenes.KINDS:
        return scenes.get(mod_name, kind, eid)
    if kind in content.KINDS:
        return content.get(mod_name, kind, eid)
    mod = w.load_mod(mod_name) if mod_name else None
    text = w.world_text()
    if kind == "unit":
        row = w.world_index("gun")[str(eid)]
        d = models.doll_design(w, row, text, w.get_grant(mod, "guns", eid) if mod else None)
        combo = ((mod or {"meta": {}})["meta"].get("combos") or {}).get(str(eid)) or {}
        made = set(combo.get("passives") or [])
        d["skills"]["passive"] = [g for g in d["skills"]["passive"] if g not in made]
        d["combos"] = combo.get("rules") or []
        if int(eid) < models.MOD_OFFSET:
            d["upgrade"] = models.upgrade_design(w, w.world_index("gun").get(str(int(eid) + models.MOD_OFFSET)), text)
        return dict(d, kind=kind, **_flags(mod, "gun", eid))
    if kind == "equip":
        row = w.world_index("equip")[str(eid)]
        d = models.equip_design(w, row, text, w.get_grant(mod, "equips", eid) if mod else None)
        return dict(d, kind=kind, **_flags(mod, "equip", eid))
    if kind == "fairy":
        row = w.world_index("fairy")[str(eid)]
        own = _fairy_own_map(mod, row)
        own_map = models.fairy_map_design(own[0][-1], own[1], lambda k: w.text_of(text, k)) if own else None
        d = models.fairy_design(w, row, text, w.get_grant(mod, "fairies", eid) if mod else None, own_map)
        return dict(d, kind=kind, **_flags(mod, "fairy", eid))
    if kind == "hoc":
        row = w.world_index("squad")[str(eid)]
        d = models.hoc_design(w, row, text, w.get_grant(mod, "squads", eid) if mod else None)
        return dict(d, kind=kind, **_flags(mod, "squad", eid))
    if kind == "sangvis":
        row = w.world_index("sangvis")[str(eid)]
        d = models.sangvis_design(w, row, text, w.get_grant(mod, "sangvis", eid) if mod else None)
        return dict(d, kind=kind, **_flags(mod, "sangvis", eid))
    if kind == "enemy":
        row = w.world_index("enemy_character_type")[str(eid)]
        return dict(models.enemy_design(w, row, text), kind=kind, **_flags(mod, "enemy_character_type", eid))
    if kind == "team":
        row = w.world_index("enemy_team")[str(eid)]
        members = [r for r in w.world_table("enemy_in_team") if r["enemy_team_id"] == int(eid)]
        return dict(models.team_design(row, members), kind=kind, **_flags(mod, "enemy_team", eid))
    if kind == "map":
        row = w.world_index("mission")[str(eid)]
        wins = set(models._ints(row.get("win_spot_id")))
        rules = ((mod or {"meta": {}})["meta"].get("map_rules") or {}).get(str(eid)) or {}
        sides = rules.get("ally_sides") or {}
        spots = [dict(s, win=s["id"] in wins, **({"ally_side": sides[str(s["id"])]} if str(s["id"]) in sides else {}))
                 for s in w.world_table("spot") if s["mission_id"] == int(eid)]
        texts = {f: w.text_of(text, row.get(f)) for f in ("name", "mission_describe")}
        open_ = mod is not None and w.get_grant(mod, "missions", eid) is not None
        spawns = rules["spawns"] if "spawns" in rules else _default_spawns(eid)
        reveal = dict(rules["reveal"], custom=True) if isinstance(rules.get("reveal"), dict) else {"custom": False}
        d = dict(models.map_design(row, spots, spawns, texts, open_), icon=rules.get("icon") or "",
                 move_order=rules.get("move_order") or {}, reveal=reveal, events=rules.get("events") or [],
                 supply_flags=_flag_batches(rules.get("supply_flags")) or _default_flags(eid),
                 clear_reward=_reward_design(rules.get("clear_reward")))
        if rules.get("default_ai") in models.MAP_AI_WORDS:
            d["base_ai"] = rules["default_ai"]
        if d.get("score") is not None:
            d["score"]["defeat"] = int(rules.get("defeat_points", d["score"].get("echelon_out") or 0))
            d["score"]["line"] = [int(x) for x in rules.get("supply_line") or []]
            d["score"]["line_each"] = bool(rules.get("supply_line_each"))
        flags = _flags(mod, "mission", eid)
        from gfserver import missions
        d["server_rules"] = missions.server_rules(eid) if flags["in_base"] else {}
        if not flags["in_base"] and not str(row.get("integration_switch") or "").strip():
            d["repair"] = True      # maps made before the repair switch was set: allow it unless turned off
        return dict(d, kind=kind, **flags)
    if kind == "ally":
        row = w.world_index("ally_team")[str(eid)]
        gia = w.world_index("gun_in_ally")
        members = [gia[x] for x in str(row.get("guns") or "").split(",") if x.strip() in gia]
        d = models.ally_design(row, members, w.text_of(text, row.get("name")))
        return dict(d, kind=kind, **_flags(mod, "ally_team", eid))
    if kind == "environment":
        row = w.world_index("fight_environment_skill")[str(eid)]
        d = models.env_design(row, {f: w.text_of(text, row.get(f)) for f in ("name", "desc")})
        return dict(d, kind=kind, **_flags(mod, "fight_environment_skill", eid))
    if kind == "building":
        row = w.world_index("building")[str(eid)]
        d = models.building_design(row, {f: w.text_of(text, row.get(f)) for f in ("name", "des")})
        return dict(d, kind=kind, **_flags(mod, "building", eid))
    if kind == "skill":
        tree = skills.load(w, eid)
        mine = mod is not None and any(int(r.get("skill_group_id") or 0) == int(eid)
                                       for r in mod["tables"].get("battle_skill_config", []))
        base_ids = {r["skill_group_id"] for r in w.base().table("battle_skill_config")}
        return dict(tree, kind=kind, id=int(eid), in_mod=mine, in_base=int(eid) in base_ids, copy=None)
    raise KeyError(kind)


def new(kind, template=None, gun_type=1):
    """A new design: a copy of `template` (any unit, enemy, team, map or skill) or a blank one."""
    if kind in scenes.KINDS:
        return scenes.new(kind, template)
    if kind in content.KINDS:
        return content.new(kind, template)
    t = template not in (None, "", "0")
    if kind == "unit":
        if t:
            d = get(None, "unit", template)
            d["copy"] = int(template)
        else:
            common, anchor = models.class_defaults(w, gun_type)
            d = get(None, "unit", anchor)
            d.update(copy=anchor, name="", intro="", credits="")
            d["skills"] = {"normal_attack": common["normal_attack"], "skill1": 0, "skill2": 0, "passive": [], "dynamic": []}
        d.update(id=w.free_ids("gun")[0], give=True)
        d["upgrade"] = None
    elif kind == "equip":
        d = get(None, "equip", template if t else SPEQ_TEMPLATE.get(int(gun_type), SPEQ_TEMPLATE[20]))
        d.update(copy=d["id"], id=w.free_ids("equip")[0], give=1, set="0")
        if not t:
            d.update(name="", intro="", dolls=[], effects=[])
    elif kind == "fairy":
        d = get(None, "fairy", template if t else FAIRY_TEMPLATE)
        d.update(copy=d["id"], id=w.free_ids("fairy")[0], give=True)
        if not t:
            d.update(name="", quote="", intro="")
            if int(gun_type) == 2:          # a strategy fairy: its own map skill
                d.update(skill_kind="own_map", battle_skill=0, role=5)
    elif kind == "hoc":
        d = get(None, "hoc", template if t else HOC_TEMPLATE.get(int(gun_type), 1))
        d.update(copy=d["id"], id=w.free_ids("squad")[0], give=True)
        if not t:
            d.update(name="", intro="")
    elif kind == "sangvis":
        d = get(None, "sangvis", template if t else 1001)
        d.update(copy=int(template) if t else 1001, id=w.free_ids("sangvis")[0], give=True)
        if not t:
            d.update(name="", intro="")
    elif kind == "enemy":
        d = get(None, "enemy", template if t else 90001)
        d.update(copy=int(template) if t else 90001, id=w.free_ids("enemy_character_type")[0])
        if not t:
            d["name"] = ""
    elif kind in ("ally", "building", "environment"):
        table = {"ally": "ally_team", "building": "building", "environment": "fight_environment_skill"}[kind]
        src = template if t else (706 if kind == "environment" else 1)
        d = get(None, kind, src)
        d.update(copy=int(src), id=w.free_ids(table)[0])
        if not t:
            d["name"] = ""
    elif kind == "team":
        if t:
            d = get(None, "team", template)
            for m in d["members"]:
                m["id"] = None
            d["copy"] = int(template)
        else:
            d = dict(models.team_design({"id": 0}, []), copy=None)
        d.update(id=w.free_ids("enemy_team")[0])
    elif kind == "map":
        if t:
            d = get(None, "map", template)
            d["copy"] = int(template)
            fresh = w.free_ids("spot", len(d["spots"]))
            remap = {str(s["id"]): str(n) for s, n in zip(d["spots"], fresh)}
            for s in d["spots"]:
                s["id"] = int(remap[str(s["id"])])
                s["route"] = w._remap_list(s.get("route"), remap)
                s["map_route"] = w._remap_list(s.get("map_route"), remap)
                if s.get("auto_teleport"):      # exits and from-nodes; the map marker between them is no node
                    parts = str(s["auto_teleport"]).split("|")
                    s["auto_teleport"] = "|".join(w._remap_list(x, remap) if i != 1 else x for i, x in enumerate(parts))
            for r in d["spawns"]:
                for k in ("spot", "after_destroyed"):
                    if r.get(k) is not None:
                        r[k] = int(remap.get(str(r[k]), r[k]))
                if r.get("spots"):
                    r["spots"] = [int(remap.get(str(x), x)) for x in r["spots"]]
            # rules naming nodes follow them onto the copy's own ids
            new = lambda xs: [int(remap.get(str(x), x)) for x in xs or []]
            for ev in d.get("events") or []:
                ev["nodes"] = new(ev.get("nodes"))
                if ev.get("at"):
                    ev["at"] = new(ev["at"])
            for key in ("never",):
                if (d.get("reveal") or {}).get(key):
                    d["reveal"][key] = new(d["reveal"][key])
            for area in (d.get("reveal") or {}).get("areas") or []:
                area.update(keys=new(area.get("keys")), nodes=new(area.get("nodes")))
            for batch in d.get("supply_flags") or []:
                batch["nodes"] = new(batch.get("nodes"))
        else:
            row = w.blank_entity("map")["row"]
            d = dict(models.map_design(row, [], [], {}, True), copy=None)
        d.update(id=w.free_ids("mission")[0], open=True, restart=True)
    elif kind == "skill":
        tree = skills.load(w, template) if t else skills.blank(w)
        d = dict(tree, kind="skill", id=0, group=0, copy=int(template) if t else None)
    else:
        raise KeyError(kind)
    d.update(kind=kind, in_mod=False, in_base=False)
    return d


# ---------------------------------------------------------------------------- preview

def preview(kind, design):
    """What the game will show for a design (the solved stats may differ slightly from the request)."""
    if kind == "unit":
        base = _base_row("gun", design)
        row = models.doll_row(w, design, base)
        return {"stats": models.doll_stats(w, row, int(design.get("level") or 100)), "ratios": {k: row[k] for k in ("ratio_life", "ratio_pow", "ratio_rate",
                                                                                    "ratio_hit", "ratio_dodge", "eat_ratio")}}
    if kind == "fairy":
        return {"stats": models.fairy_stats(w, models.fairy_row(w, design, _base_row("fairy", design), 0))}
    if kind == "hoc":
        return {"stats": models.hoc_stats(w, models.hoc_row(w, design, _base_row("squad", design)))}
    if kind == "sangvis":
        base = _base_row("sangvis", design)
        row, res = models.sangvis_rows(w, design, base, _resolution_of(base))
        return {"stats": models.sangvis_stats(w, row, res[-1] if res else None)}     # an unchanged original keeps its own rows
    raise KeyError(kind)


def _base_row(table, design):
    """The row a design starts from: its current row, else its template, else a class default."""
    idx = w.world_index(table)
    for key in (design.get("id"), design.get("copy")):
        if key not in (None, "") and str(key) in idx:
            return dict(idx[str(key)])
    if table == "gun":
        return dict(idx[str(models.class_defaults(w, design.get("type") or 1)[1])])
    if table == "equip":
        return dict(idx[str(SPEQ_TEMPLATE.get(int(design.get("slot") or 20), SPEQ_TEMPLATE[20]))])
    if table == "squad":
        return dict(idx[str(HOC_TEMPLATE.get(int(design.get("type") or 1), 1))])
    return dict(idx[{"sangvis": "1001", "enemy_character_type": "90001", "enemy_team": "1", "ally_team": "1", "building": "1",
                     "fairy": str(FAIRY_TEMPLATE), "fight_environment_skill": "706"}[table]])


def _resolution_of(row):
    return [r for r in w.world_table("sangvis_resolution") if r["group_id"] == row.get("resolution")]


# ---------------------------------------------------------------------------- save

def _flag_batches(flags):
    """map_rules "supply_flags" (one batch, or a list) as the editor's list of batches."""
    return [b for b in (flags if isinstance(flags, list) else [flags]) if isinstance(b, dict) and b.get("nodes")]


def _default_flags(mid):
    """A game map's own supply flags (the stc's random_line_spot, RALLY_MOVES), as the editor shows them."""
    from gfserver import missions
    nodes = [x for x in missions._ids((missions._missions().get(int(mid)) or {}).get("random_line_spot")) if x]
    moves = list((missions.RALLY_MOVES.get(int(mid)) or {}).get("turns") or ()) if nodes else []
    return [{"nodes": nodes, "count": 1, "moves": moves}] if nodes else []


def _event_links(d):
    """{node: {linked node}} for the map's "link" events (gfserver/missions._own_events), both ends."""
    out = {}
    for ev in d.get("events") or []:
        if isinstance(ev, dict) and ev.get("do") == "link":
            nodes = [str(x) for x in ev.get("nodes") or [] if str(x).isdigit()]
            for a, b in zip(nodes, nodes[1:]):
                out.setdefault(a, set()).add(b)
                out.setdefault(b, set()).add(a)
    return out


def _with_links(spot, drawn):
    have = [x for x in str(spot.get("map_route") or spot.get("route") or "").split(",") if x.strip()]
    return ",".join(have + sorted((drawn.get(str(spot["id"])) or set()) - set(have), key=int))


def _default_spawns(mid):
    """A game map's own spawns, as the server plays them without a mod (gfserver/missions.py: its shipped
    spawn table, else recorded runs and the heliport fallback); [] for a map the game doesn't have."""
    if str(mid) not in {str(r["id"]) for r in w.base().table("mission")}:
        return []
    from gfserver import missions
    got = missions._table_spawn_rules(int(mid))
    rules = got if got is not None else missions._live_spawn_rules(int(mid)) + missions._fallback_spawn_rules(int(mid))
    return json.loads(json.dumps(rules))


DEPLOY_TYPES = (1, 3, 7)        # Command Post, heliport, heavy heliport (gfserver/missions.py)


def _check_deploy(d):
    """A map needs somewhere to deploy: a Griffin Command Post or heliport, or an allied force on your side
    (you can give it orders)."""
    spots = d.get("spots") or []
    if not spots:
        return
    if any(int(s.get("belong") or 0) == 1 and int(s.get("type") or 0) in DEPLOY_TYPES for s in spots):
        return
    forces = w.world_index("ally_team")
    for s in spots:
        if int(s.get("ally_team_id") or 0):
            side = s.get("ally_side")
            side = int(side) if side not in (None, "") else int((forces.get(str(s["ally_team_id"])) or {}).get("initial_type") or 0)
            if side == 1:
                return
    from gfserver import mods
    raise mods.ModError("The map needs somewhere to deploy: a Command Post or heliport held by Griffin, "
                        "or an allied force on your side.")


def _check_supply_hq(d):
    """A supply line runs from a supply flag to a Command Post held by Griffin (gfserver/missions._supply_lines), so a
    map with supply flags needs one."""
    spots = d.get("spots") or []
    flags = bool(_flag_batches(d.get("supply_flags"))) or any(int(s.get("type") or 0) == 6 for s in spots)
    if flags and not any(int(s.get("type") or 0) == 1 and int(s.get("belong") or 0) == 1 for s in spots):
        from gfserver import mods
        raise mods.ModError("The map has supply flags but no Command Post held by Griffin, so no supply line can be "
                            "joined. Add one, or take the supply flags out.")


def _check_flag_nodes(d, original):
    """Supply flags stand only on regular nodes, and no event changes a flag node's kind (the flag would be lost).
    Game maps and their copies keep the game's flags, some on rally points (10342) or a heliport (11320)."""
    from gfserver import mods
    types = {int(s["id"]): int(s.get("type") or 0) for s in d.get("spots") or [] if s.get("id") not in (None, "")}
    flags = {int(x) for b in _flag_batches(d.get("supply_flags")) for x in b["nodes"]}
    if not original and not d.get("copy"):
        odd = sorted(x for x in flags if types.get(x) != 2)
        if odd:
            raise mods.ModError("Supply flags can only be on regular nodes. Change these nodes to regular ones, or take "
                                f"them out of Initial Supply Lines: {', '.join(map(str, odd))}.")
    for i, ev in enumerate(d.get("events") or [], 1):
        hit = sorted(flags & {int(x) for x in (ev.get("nodes") or [])}) if isinstance(ev, dict) and ev.get("do") == "kind" else []
        if hit:
            raise mods.ModError(f"Event {i} changes the kind of supply flag nodes ({', '.join(map(str, hit))}). "
                                "Supply flag nodes can't change kind: take them out of the event or out of Initial Supply Lines.")


def _portal(text):
    """A spot's auto_teleport (gfserver/missions._portals) as (to, map marker, sides, from), or None: no portal, or only
    the way-back note ("0:<from>") the game keeps on a portal's far end."""
    parts = str(text or "").split("|")
    if len(parts) < 2:
        return None
    to = [int(x) for x in parts[0].split(",") if x.strip().isdigit() and int(x)]
    sides, _, froms = (parts[2] if len(parts) > 2 else "1").partition(":")
    return (to, int(parts[1]) if parts[1].strip().isdigit() else 0,
            [int(x) for x in sides.split(",") if x.strip().isdigit()] or [1],
            [int(x) for x in froms.split(",") if x.strip().isdigit() and int(x)])


# A map's clear reward: the editor's {"mp", ..., "gem", "gun_id", "items": [{"id", "count"}]} and the map_rules
# "clear_reward" prize fields (item_ids "id-count,...")
REWARD_RES = ("mp", "ammo", "mre", "part", "core", "gem")


def _reward_design(rule):
    rule = rule or {}
    items = []
    for part in str(rule.get("item_ids") or "").split(","):
        i, _, n = part.partition("-")
        if i.strip().isdigit() and int(i):
            items.append({"id": int(i), "count": int(n) if n.strip().isdigit() else 1})
    gun = str(rule.get("gun_id") or "0").split("-")[0]
    return dict({k: int(rule.get(k) or 0) for k in REWARD_RES}, gun_id=int(gun) if gun.isdigit() else 0, items=items)


def _reward_rule(d):
    d = d or {}
    out = {}
    for k in REWARD_RES:
        n = int(d.get(k) or 0)
        if n < 0:
            raise mods.ModError("Clear reward amounts can't be below 0.")
        if n:
            out[k] = n
    if int(d.get("gun_id") or 0):
        out["gun_id"] = str(int(d["gun_id"]))
    items = [f"{int(it['id'])}-{max(1, int(it.get('count') or 1))}" for it in d.get("items") or [] if int(it.get("id") or 0)]
    if items:
        out["item_ids"] = ",".join(items)
    return out


def _check_layers(d):
    """Every node on one of the map's layers (map_information's), every portal to a node of the map."""
    from gfserver import mods
    spots = d.get("spots") or []
    layers = max(str(d.get("frame") or "").count(";") + 1, 1)
    have = {int(s["id"]) for s in spots}
    if d.get("copy"):       # a copy saved before its portals were renumbered names the source's nodes (the build swaps them)
        have |= {int(r["id"]) for r in w.world_table("spot") if str(r.get("mission_id")) == str(d["copy"])}
    for s in spots:
        n = int(s.get("map_num") or 0)
        if not 0 <= n < layers:
            raise mods.ModError(f"Node {s['id']} is on layer {n + 1}, but the map has {layers} layer(s).")
        p = _portal(s.get("auto_teleport"))
        if p is None:
            continue
        to, _, sides, froms = p
        if not to:
            raise mods.ModError(f"Node {s['id']}'s portal sends units nowhere: pick where it leads.")
        for x in to + froms:
            if x not in have or x == int(s["id"]):
                raise mods.ModError(f"Node {s['id']}'s portal names node {x}, " +
                                    ("itself." if x == int(s["id"]) else "which isn't on this map."))
        if not set(sides) <= {0, 1, 2}:
            raise mods.ModError(f"Node {s['id']}'s portal: unknown side in {sides}.")


def save(mod_name, kind, d, force=False):
    """Save a design. A save that brings in problems (guard.problems) is put back and returned with "blocked",
    unless force; a kept save goes into the unit's history."""
    if kind in scenes.KINDS:
        return scenes.save(mod_name, kind, d)
    if kind in content.KINDS:
        return content.save(mod_name, kind, d)
    for k in ("locked", "helpers", "history"):
        d.pop(k, None)
    with w.LOCK:
        before = w.load_mod(mod_name)
        pre = guard.kit_state(kind, d)
        _save(mod_name, kind, d)
        after = w.load_mod(mod_name)
        eid = d.get("group") if kind == "skill" else d.get("id")
        found = guard.problems(before, after, pre, kind, d)
        if found and not force:
            guard.write_back(mod_name, before, after)
            return {"ok": True, "blocked": True, "problems": found, "id": eid}
        guard.record(mod_name, kind, eid, before, after)
        res = w.check_mod(mod_name)
        res["problems"] = found + res["problems"]
        res["id"] = eid
        return res


def _save(mod_name, kind, d):
    with w.LOCK:
        mod = w.load_mod(mod_name)
        if kind == "unit":
            _save_combos(mod, d)
            row = w.coerce_row("gun", models.doll_row(w, d, _base_row("gun", d)))
            up = _save_upgrade(mod, mod_name, d, row) if row["id"] < models.MOD_OFFSET else None
            w.own_texts("gun", row, {"name": d.get("name", ""), "en_introduce": d.get("intro", ""),
                                     "extra": d.get("credits", "")}, mod)
            _save_row(mod, mod_name, "gun", row, d.get("copy"))
            grant = GRANT_UPGRADED if up else GRANT_DOLL
            w.set_grant(mod, "guns", row["id"], dict(grant, id=row["id"]) if d.get("give") else None)
        elif kind == "equip":
            base = _base_row("equip", d)
            gun = w.world_index("gun")
            text = w.world_text()
            names = {int(g): w.text_of(text, (gun.get(str(g)) or {}).get("name")) for g in d.get("dolls") or []}
            for g in d.get("dolls") or []:      # dolls of this mod: their names as saved
                stored = _stored(mod, "gun", g)
                if stored:
                    names[int(g)] = mod["meta"]["text"].get(str(stored.get("name")), names[int(g)])
            row, desc = models.equip_row(w, d, base, names)
            row = w.coerce_row("equip", row)
            w.own_texts("equip", row, {"name": d.get("name", ""), "description": desc, "equip_introduction": d.get("intro", "")}, mod)
            _save_row(mod, mod_name, "equip", row, d.get("copy"))
            for g in models._ints(row.get("fit_guns")):
                _open_slot(mod, mod_name, g, int(row.get("category") or 0), int(row.get("type") or 0))
            n = int(d.get("give") or 0)
            w.set_grant(mod, "equips", row["id"], {"id": row["id"], "count": n} if n else None)
        elif kind == "fairy":
            _save_fairy(mod, mod_name, d)
        elif kind == "hoc":
            _save_hoc(mod, mod_name, d)
        elif kind == "sangvis":
            base = _base_row("sangvis", d)
            row, res = models.sangvis_rows(w, d, base, _resolution_of(base))
            row = w.coerce_row("sangvis", row)
            w.own_texts("sangvis", row, {"name": d.get("name", ""), "en_introduce": d.get("intro", "")}, mod)
            _save_row(mod, mod_name, "sangvis", row, d.get("copy"))
            old = [r["id"] for r in mod["tables"].get("sangvis_resolution", []) if int(r.get("group_id") or 0) == row["id"]]
            if res:         # none: stats unchanged, its resolution rows stay as they are
                res = [w.coerce_row("sangvis_resolution", dict(w.blank_row("sangvis_resolution"), **r)) for r in res]
                w.put_rows(mod, "sangvis_resolution", [w.strip_row(r, "sangvis_resolution") for r in res], remove_keys=old)
            w.set_grant(mod, "sangvis", row["id"], {"id": row["id"], "max": 1} if d.get("give") else None)
        elif kind == "enemy":
            row = w.coerce_row("enemy_character_type", models.enemy_row(d, _base_row("enemy_character_type", d), w))
            w.own_texts("enemy_character_type", row, {"name": d.get("name", ""), "character": d.get("name", "")}, mod)
            if d.get("index") is not None:
                _save_index(mod, mod_name, row, d["index"], d.get("name") or "")
            _save_row(mod, mod_name, "enemy_character_type", row, d.get("copy"))
        elif kind == "ally":
            base = _base_row("ally_team", d)
            row = w.coerce_row("ally_team", models.ally_row(d, base))
            w.own_texts("ally_team", row, {"name": d.get("name", "")}, mod)
            gia = w.world_index("gun_in_ally")
            had = [gia[x] for x in str(base.get("guns") or "").split(",") if x.strip() in gia]
            was = models.ally_design(base, had, "")["members"]
            mine = w._owned_members(mod, row["id"])
            if [(m["gun"], m["level"], m["position"]) for m in was] != [(int(m.get("gun") or 0), int(m.get("level") or 100), int(m.get("position") or 0)) for m in d.get("members") or []]:
                members = models.ally_members(w, d)
                ids = [int(i) for i in mine] + w.free_ids("gun_in_ally", max(0, len(members) - len(mine)))
                rows = [w.coerce_row("gun_in_ally", dict(w.blank_row("gun_in_ally"), **m, id=i)) for m, i in zip(members, ids)]
                w.put_rows(mod, "gun_in_ally", [w.strip_row(r, "gun_in_ally") for r in rows], remove_keys=mine)
                row["guns"] = ",".join(str(r["id"]) for r in rows)
            _save_row(mod, mod_name, "ally_team", row, d.get("copy"))
        elif kind == "environment":
            if int(d.get("skill") or 0) and not any(int(r["skill_group_id"]) == int(d["skill"]) for r in w.world_table("battle_skill_config")):
                raise ValueError(f"battle skill {d['skill']} not found")
            row = w.coerce_row("fight_environment_skill", models.env_row(d, _base_row("fight_environment_skill", d)))
            w.own_texts("fight_environment_skill", row, {"name": d.get("name", ""), "desc": d.get("desc", "")}, mod)
            _save_row(mod, mod_name, "fight_environment_skill", row, d.get("copy"))
        elif kind == "building":
            row = w.coerce_row("building", models.building_row(d, _base_row("building", d)))
            w.own_texts("building", row, {"name": d.get("name", ""), "des": d.get("desc", "")}, mod)
            _save_row(mod, mod_name, "building", row, d.get("copy"))
        elif kind == "team":
            levels = {int(r["level"]) for r in w.world_table("enemy_standard_attribute")}
            bad = sorted({int(m.get("level") or 0) for m in d.get("members") or []} - levels - {0})
            if bad:
                raise w.mods.ModError(f"The game has no stats for enemy level {', '.join(map(str, bad))} "
                                      f"(levels go 1–{max(l for l in levels if l < 1000)}, plus some special ones). Pick another level.")
            row, members = models.team_rows(d, _base_row("enemy_team", d))
            row = w.coerce_row("enemy_team", row)
            _save_row(mod, mod_name, "enemy_team", row, d.get("copy"))
            tid = row["id"]
            mine = {str(r["id"]) for r in mod["tables"].get("enemy_in_team", []) if int(r.get("enemy_team_id") or 0) == tid}
            theirs = {str(r["id"]) for r in w.world_table("enemy_in_team", exclude=mod_name) if r["enemy_team_id"] == tid}
            fresh = iter(w.free_ids("enemy_in_team", len(members)))
            out, kept = [], set()
            for m in members:
                mid = str(m.get("id") or "")
                if not (mid and (mid in mine or mid in theirs)) or mid in kept:
                    mid = str(next(fresh))
                kept.add(mid)
                st = w.stored_row("enemy_in_team", w.coerce_row("enemy_in_team", dict(m, id=int(mid))), None, mod_name)
                if not w.unchanged_override("enemy_in_team", st, mod_name):
                    out.append(st)
            deletes = [{"id": int(i), "_delete": True} for i in theirs if i not in kept]
            w.put_rows(mod, "enemy_in_team", out + deletes, remove_keys=mine)
        elif kind == "map":
            _check_deploy(d)
            _check_layers(d)
            original = str(d.get("id")) in {str(r["id"]) for r in w.base().table("mission")}
            if not original:
                _check_supply_hq(d)
            _check_flag_nodes(d, original)
            if not original:        # a game map that is changed stays where it is in the game
                campaign(mod_name, create=True)
                mod = w.load_mod(mod_name)
            base = _base_row("mission", d) if str(d.get("id")) in w.world_index("mission") or d.get("copy") else w.blank_entity("map")["row"]
            row = w.coerce_row("mission", models.map_row(d, base))
            mid = row["id"]
            if not original:
                _place_map(mod, mid, d.get("sub"))
            w.own_texts("mission", row, {"name": d.get("name", ""), "mission_describe": d.get("subtitle", "")}, mod)
            _save_row(mod, mod_name, "mission", row, d.get("copy"))
            drawn = _event_links(d)       # links events open are drawn from the start, both ends (the game's map_route)
            spots = [w.coerce_row("spot", dict({k: v for k, v in s.items() if k not in ("win", "ally_side")}, mission_id=mid,
                                               **({"map_route": _with_links(s, drawn)} if str(s.get("id")) in drawn else {})))
                     for s in d.get("spots") or []]
            missing = [s for s in spots if not s["id"]]
            for s, n in zip(missing, w.free_ids("spot", len(missing))):
                s["id"] = n
            old = [r["id"] for r in mod["tables"].get("spot", []) if int(r.get("mission_id") or 0) == mid]
            others = w.world_index("spot", exclude=mod_name)
            stored = [st for st in (w.stored_row("spot", s, None, mod_name) for s in spots)
                      if not w.unchanged_override("spot", st, mod_name)]
            keep = {str(s["id"]) for s in spots}
            deletes = [{"id": int(k), "_delete": True} for k, r in others.items() if int(r["mission_id"]) == mid and k not in keep]
            w.put_rows(mod, "spot", stored + deletes, remove_keys=old)
            rules = {}
            spawns = d.get("spawns") or []
            # a mod's own map always says what spawns (an empty list: none, not the server's heliport fallback);
            # a game map left with its own spawns keeps following them
            if not original or spawns != _default_spawns(mid):
                rules["spawns"] = spawns
            reward = _reward_rule(d.get("clear_reward"))
            if reward and not original:
                rules["clear_reward"] = reward      # gfserver/mods.clear_prizes gives it a prize row
            if d.get("icon"):
                rules["icon"] = str(d["icon"])      # tools/build_mods.py gives the boss's icon path this image
            if str(d.get("base_ai")) in models.MAP_AI_WORDS:
                rules["default_ai"] = str(d["base_ai"])       # gfserver/missions.py enemy_behaviour
            sc = d.get("score")
            if sc and int(sc.get("defeat", sc.get("echelon_out")) or 0) != int(sc.get("echelon_out") or 0):
                rules["defeat_points"] = abs(int(sc["defeat"]))     # a lost echelon, apart from one withdrawn
            if sc:
                line = [abs(int(x)) for x in sc.get("line") or [] if str(x).strip().lstrip("-").isdigit()]
                if line:
                    rules["supply_line"] = line     # gfserver/missions._supply_line_score: points by turns held
                if sc.get("line_each"):
                    rules["supply_line_each"] = True    # each supply line scores on its own
            sides = {str(s["id"]): int(src["ally_side"]) for s, src in zip(spots, d.get("spots") or [])
                     if int(s.get("ally_team_id") or 0) and src.get("ally_side") not in (None, "")}
            if sides:
                rules["ally_sides"] = sides     # whose side a node's allied force is on (else its own)
            order = w.clean_move_order(d.get("move_order"), mid)
            if order:
                rules["move_order"] = order
            nodes = {int(sp["id"]) for sp in spots}
            reveal = w.clean_reveal(d.get("reveal"), nodes)
            if reveal:
                rules["reveal"] = reveal        # gfserver/missions._own_reveal
            events = w.clean_events(d.get("events"), nodes, len(w.clean_supply_flags(d.get("supply_flags"), nodes)))
            if events:
                rules["events"] = events        # gfserver/missions._own_events
            flags = w.clean_supply_flags(d.get("supply_flags"), nodes)
            if flags and flags != _default_flags(mid):
                # gfserver/missions._rally_plans: one batch as itself (as before batches), several as a list
                rules["supply_flags"] = flags[0] if len(flags) == 1 else flags
            if rules:
                mod["meta"].setdefault("map_rules", {})[str(mid)] = rules
            else:
                (mod["meta"].get("map_rules") or {}).pop(str(mid), None)
            if not original:
                w.set_grant(mod, "missions", mid, {"id": mid} if d.get("open") else None)
        elif kind == "skill":
            group = int(d.get("group") or 0)
            old_ids = _skill_component_ids(mod, group) if group else {}
            owned = {t: {int(i) for i in ids} for t, ids in old_ids.items()}
            original = bool(group) and any(r["skill_group_id"] == group for r in w.base().table("battle_skill_config"))
            rows, group = skills.compile_tree(w, d, owned, group, original=original)
            texts = d.get("texts") or {}
            key_row = dict(rows["battle_skill_config"][-1])
            w.own_texts("battle_skill_config", key_row, texts, mod)
            # a game skill's lower levels keep their own text (it describes their own numbers)
            for r in rows["battle_skill_config"][-1:] if original else rows["battle_skill_config"]:
                for f in ("name", "description", "lvup_description"):
                    r[f] = key_row.get(f, r.get(f, ""))
            for table, lst in rows.items():
                coerced = [w.coerce_row(table, dict(w.blank_row(table), **r)) for r in lst]
                new_ids = {str(r[w.key_of(table)]) for r in coerced}
                stale = [i for i in old_ids.get(table, ()) if str(i) not in new_ids]
                w.put_rows(mod, table, [w.strip_row(r, table) for r in coerced],
                           remove_keys=stale + [r[w.key_of(table)] for r in coerced])
            d["group"] = group
        else:
            raise KeyError(kind)
        w.save_mod(mod_name, mod)


def _fairy_own_map(mod, row):
    """(level rows, buff row) of the map skill this mod made for a fairy row, else None."""
    skill = str(row.get("skill_id") or "")
    if not mod or not skill.startswith("*"):
        return None
    group = int(skill[1:] or 0)
    rows = sorted((r for r in mod["tables"].get("mission_skill_config", []) if int(r.get("skill_group_id") or 0) == group),
                  key=lambda r: int(r.get("level") or 0))
    if not rows:
        return None
    idx = w.world_index("mission_skill_config")
    full = [idx[str(r["id"])] for r in rows if str(r["id"]) in idx]
    buff_ids = [x for x in models._ints(full[-1].get("mission_buff_add"))[::2]] if full else []
    mine = {int(b["id"]) for b in mod["tables"].get("mission_buff_config", [])}
    buff = next((w.world_index("mission_buff_config")[str(b)] for b in buff_ids if b in mine), None)
    return (full, buff) if full and buff else None


def _drop_fairy_map(mod, own):
    if not own:
        return
    rows, buff = own
    w.put_rows(mod, "mission_skill_config", [], remove_keys=[r["id"] for r in rows])
    w.put_rows(mod, "mission_buff_config", [], remove_keys=[buff["id"]])
    for r in rows:
        for f in w.TEXT_FIELDS["mission_skill_config"]:
            mod["meta"]["text"].pop(w.text_key("mission_skill_config", f, r["id"]), None)
    for f in w.TEXT_FIELDS["mission_buff_config"]:
        mod["meta"]["text"].pop(w.text_key("mission_buff_config", f, buff["id"]), None)


def _free_map_group():
    used = {int(r["skill_group_id"]) for r in w.world_table("mission_skill_config")}
    for name in w.all_mod_names():
        used |= {int(r.get("skill_group_id") or 0) for r in w.load_mod(name)["tables"].get("mission_skill_config", [])}
    g = models.FAIRY_MAP_FROM
    while g in used:
        g += 1
    return g


def _save_fairy(mod, mod_name, d):
    base = _base_row("fairy", d)
    stored = _stored(mod, "fairy", d["id"])
    own = _fairy_own_map(mod, w.world_index("fairy").get(str(d["id"])) or {}) if stored else None
    group = None
    if d.get("skill_kind") == "own_map":
        m = d.get("map") or {}
        if own:
            group, buff_id = int(own[0][0]["skill_group_id"]), int(own[1]["id"])
        else:
            group, buff_id = _free_map_group(), w.free_ids("mission_buff_config", start=models.FAIRY_BUFF_FROM)[0]
        tpl = [r for r in w.world_table("mission_skill_config") if r["skill_group_id"] == models.FAIRY_MAP_TEMPLATE]
        tpl_buff = w.world_index("mission_buff_config")[str(models._ints(tpl[0]["mission_buff_add"])[0])]
        rows, buff = models.fairy_map_rows(m, group, buff_id, tpl, tpl_buff)
        rows = [w.coerce_row("mission_skill_config", r) for r in rows]
        buff = w.coerce_row("mission_buff_config", buff)
        text = {"name": m.get("name") or d.get("name") or "", "description": m.get("description") or ""}
        w.own_texts("mission_skill_config", rows[-1], dict(text, lvup_description=""), mod)
        for r in rows[:-1]:
            for f in ("name", "description", "lvup_description"):
                r[f] = rows[-1][f]
        w.own_texts("mission_buff_config", buff, text, mod)
        _drop_fairy_map(mod, own)
        w.put_rows(mod, "mission_skill_config", [w.stored_row("mission_skill_config", r, t["id"], mod_name) for r, t in
                                                 zip(rows, sorted(tpl, key=lambda r: r["level"]))])
        w.put_rows(mod, "mission_buff_config", [w.stored_row("mission_buff_config", buff, tpl_buff["id"], mod_name)])
    else:
        _drop_fairy_map(mod, own)
    row = w.coerce_row("fairy", models.fairy_row(w, d, base, group))
    w.own_texts("fairy", row, {"name": d.get("name", ""), "description": d.get("quote", ""), "introduce": d.get("intro", "")}, mod)
    _save_row(mod, mod_name, "fairy", row, d.get("copy"))
    w.set_grant(mod, "fairies", row["id"], dict(GRANT_MAX, id=row["id"]) if d.get("give") else None)


def _save_hoc(mod, mod_name, d):
    base = _base_row("squad", d)
    row = w.coerce_row("squad", models.hoc_row(w, d, base))
    name = d.get("name", "")
    w.own_texts("squad", row, {"name": name, "en_name": name, "introduce": d.get("intro", "")}, mod)
    _save_row(mod, mod_name, "squad", row, d.get("copy"))
    hid = row["id"]
    if not any(int(c["squad_id"]) == hid for c in w.world_table("squad_chip")):
        # a new HOC gets copies of its template's chips (each HOC has its own)
        src = int(d.get("copy") or base["id"])
        chips = [c for c in w.world_table("squad_chip") if int(c["squad_id"]) == src]
        new = [w.coerce_row("squad_chip", dict(c, id=hid * 1000 + i + 1, squad_id=hid)) for i, c in enumerate(chips)]
        w.put_rows(mod, "squad_chip", [w.stored_row("squad_chip", n, c["id"], mod_name) for n, c in zip(new, chips)])
    w.set_grant(mod, "squads", hid, dict(GRANT_MAX, id=hid) if d.get("give") else None)


def _save_upgrade(mod, mod_name, d, row):
    """Save or remove a doll's Neural Upgrade row (id + 20000) and set the doll's upgrade cost.
    A game doll's own upgrade can be changed but not removed. Returns the upgrade row or None."""
    uid = row["id"] + models.MOD_OFFSET
    current = w.world_index("gun").get(str(uid))
    in_game = str(uid) in {str(r["id"]) for r in w.base().table("gun")}
    up = d.get("upgrade")
    if not up:
        if current is not None and not in_game:
            w.put_rows(mod, "gun", [], remove_keys=[str(uid)])
            for f in w.TEXT_FIELDS["gun"]:
                mod["meta"]["text"].pop(w.text_key("gun", f, uid), None)
            row["mindupdate_consume"] = ""
        return None
    urow = w.coerce_row("gun", models.upgrade_row(w, d, up, dict(current) if current else dict(row)))
    w.own_texts("gun", urow, {"name": d.get("name", ""), "en_introduce": up.get("intro") or d.get("intro", ""),
                              "extra": d.get("credits", "")}, mod)
    _save_row(mod, mod_name, "gun", urow, None if current else row["id"])
    if not str(row.get("mindupdate_consume") or "").strip():
        row["mindupdate_consume"] = models.MOD_COST
    return urow


def _save_combos(mod, d):
    """Rows for a doll's conditional skills (combos.py); their passives are added to d's skills."""
    store = mod["meta"].setdefault("combos", {})
    key = str(d["id"])
    old = store.get(key) or {}
    ids = old.get("ids") or {}
    for table in ("battle_buff", "battle_watch", "battle_watch_trigger", "battle_trigger"):
        w.put_rows(mod, table, [], remove_keys=ids.get(table) or [])
    w.put_rows(mod, "battle_skill_config", [], remove_keys=[g * 100 + lv for g in ids.get("groups") or [] for lv in range(1, 11)])
    rules = [r for r in d.get("combos") or [] if int(r.get("skill") or 0)]
    if not rules:
        store.pop(key, None)
        return
    rows, passives, made = combos.build(w, rules, ids)
    for table, lst in rows.items():
        coerced = [w.coerce_row(table, r) for r in lst]
        w.put_rows(mod, table, [w.strip_row(r, table) for r in coerced], remove_keys=[r[w.key_of(table)] for r in coerced])
    store[key] = {"rules": rules, "ids": made, "passives": passives}
    sk = d.setdefault("skills", {})
    sk["passive"] = [g for g in sk.get("passive") or [] if g not in passives] + passives


def _skill_component_ids(mod, group):
    """Ids of the component rows a mod's skill group uses (from its own rows)."""
    if not any(int(r.get("skill_group_id") or 0) == group for r in mod["tables"].get("battle_skill_config", [])):
        return {}
    tree = skills.load(w, group)
    out = {"battle_skill_config": [group * 100 + lv for lv in range(1, 11)]}
    mine = {t: {str(r.get("id")) for r in mod["tables"].get(t, [])} for t in skills.TABLES}
    for table, part in skills.PARTS.items():
        out[table] = [int(i) for i in tree.get(part) or {} if i in mine[table]]
    for table, node in (("battle_target_select_ai", tree["target"]), ("battle_action_config", tree["action"])):
        out[table] = [int(node["id"])] if node and str(node["id"]) in mine[table] else []
    my_formulas = {str(r.get("id")) for r in mod["tables"].get("battle_formula", [])}
    out["battle_formula"] = [int(i) for i in tree.get("formulas") or {} if i in my_formulas]
    return out


def delete(mod_name, kind, eid):
    if kind in scenes.KINDS:
        return scenes.delete(mod_name, kind, eid)
    if kind in content.KINDS:
        return content.delete(mod_name, kind, eid)
    with w.LOCK:
        if kind == "skill":
            mod = w.load_mod(mod_name)
            for table, ids in _skill_component_ids(mod, int(eid)).items():
                w.put_rows(mod, table, [], remove_keys=ids)
            for f in w.TEXT_FIELDS["battle_skill_config"]:
                mod["meta"]["text"].pop(w.text_key("battle_skill_config", f, int(eid) * 100 + 10), None)
            w.save_mod(mod_name, mod)
            return w.check_mod(mod_name)
        if kind == "unit":
            mod = w.load_mod(mod_name)
            _save_combos(mod, {"id": eid, "combos": []})
            uid = int(eid) + models.MOD_OFFSET
            if int(eid) < models.MOD_OFFSET and _stored(mod, "gun", uid) is not None:
                w.put_rows(mod, "gun", [], remove_keys=[str(uid)])
                for f in w.TEXT_FIELDS["gun"]:
                    mod["meta"]["text"].pop(w.text_key("gun", f, uid), None)
            w.save_mod(mod_name, mod)
            import art
            art.remove(mod_name, {"id": eid, "model": art.custom_art.new_code(eid), "slot": "all"})
        if kind == "fairy":
            mod = w.load_mod(mod_name)
            stored = _stored(mod, "fairy", eid)
            if stored:
                _drop_fairy_map(mod, _fairy_own_map(mod, w.world_index("fairy").get(str(eid)) or {}))
                w.save_mod(mod_name, mod)
        if kind == "hoc":
            mod = w.load_mod(mod_name)
            mod["tables"]["squad_chip"] = [c for c in mod["tables"].get("squad_chip", []) if int(c["id"]) // 1000 != int(eid)]
            w.save_mod(mod_name, mod)
        res = w.delete_entity(mod_name, kind, eid)
        if kind == "sangvis":
            mod = w.load_mod(mod_name)
            mod["tables"]["sangvis_resolution"] = [r for r in mod["tables"].get("sangvis_resolution", [])
                                                   if str(r.get("group_id")) != str(eid)]
            w.save_mod(mod_name, mod)
        return res
