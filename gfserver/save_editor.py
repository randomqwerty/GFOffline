"""The save editor (Mod Studio's Accounts page): reads an account's save as plain sections and writes changes back.

load(uid) -> {"uid", "name", "commander": [field], "sections": {kind: {"columns", "rows"}}}
  field/column: {"key", "label", "min", "max"} (+ "check": True for a yes/no); a row: {"rid", "id", key: value,
  "limits": {key: [min, max]}} where a row's own limits differ (a doll's level cap, a missing second skill).
save(uid, body) applies {"commander": {key: n}, "sections": {kind: {"rows": [row], "add": [{"id", "count", "max"}]}}}:
  rows left out of a section's list are removed (sections with removable rows only).

The save is copied to saves/editor_backups first (the last 10 per account); restore(uid) puts the newest back.
The game server reads the save on every request, but the game keeps its own copy until the next login.
"""
import json
import shutil
import time

from . import config, factory, missions, mods, squads, stc, workshop

MOD_OFFSET = mods.MOD_OFFSET
BACKUPS = 10
COMMANDER = [("mp", "Manpower", 0, 9999999), ("ammo", "Ammo", 0, 9999999), ("mre", "Rations", 0, 9999999),
             ("part", "Parts", 0, 9999999), ("gem", "Gems", 0, 9999999), ("core", "Cores", 0, 999999),
             ("maxgun", "T-Doll storage", 1, 9999), ("maxequip", "Equipment storage", 1, 9999),
             ("max_fairy", "Fairy storage", 1, 500), ("max_sangvis", "Coalition storage", 1, 500),
             ("maxteam", "Echelons", 1, 14)]
FAVOR = {"plain": 1000000, "oath": 1500000, "oath_mod": 2000000}    # game_config favor_* top limits (100%, 150%, 200%)
COLUMNS = {
    "dolls": [("level", "Level", 1, 120), ("links", "Dummy links", 1, 5), ("skill1", "Skill 1", 1, 10),
              ("skill2", "Skill 2", 0, 10), ("mod", "Neural Upgrade", 0, 3), ("affection", "Affection %", 0, 200),
              ("oath", "Oath", 0, 1)],
    "equipment": [("level", "Level", 0, 10)],
    "fairies": [("level", "Level", 1, 100), ("stars", "Stars", 1, 5), ("skill", "Skill", 1, 10)],
    "hocs": [("level", "Level", 1, 100), ("stars", "Stars", 1, 5), ("skill1", "Skill 1", 1, 10),
             ("skill2", "Skill 2", 1, 10), ("skill3", "Skill 3", 1, 10)],
    "coalition": [("level", "Level", 1, 100)],
    "items": [("number", "Count", 0, 99999999)],
}
REMOVABLE = {"dolls", "equipment", "fairies", "coalition", "items"}
CHECKS = {("dolls", "oath")}


class EditError(ValueError):
    pass


def _values(c):
    return list(c.values()) if isinstance(c, dict) else list(c or [])


def _int(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _path(uid):
    return config.SAVE_DIR / f"{int(uid)}.json"


def accounts():
    """[{"uid", "name", "level"}] for every account with a save."""
    idx = config.SAVE_DIR / "accounts.json"
    known = json.loads(idx.read_text("utf-8")).get("by_uid", {}) if idx.exists() else {}
    out = []
    for uid, acct in known.items():
        p = _path(uid)
        if not p.exists():
            continue
        try:
            ui = json.loads(p.read_text("utf-8")).get("user_info") or {}
        except (OSError, ValueError):
            continue
        out.append({"uid": uid, "name": ui.get("name") or acct.get("name") or "", "level": _int(ui.get("lv")),
                    "kind": acct.get("template") or ("own" if acct.get("player_file_sha256") else "sample")})
    return sorted(out, key=lambda a: int(a["uid"]))


def _read(uid):
    p = _path(uid)
    if not p.exists():
        raise EditError(f"no save for account {uid}")
    return json.loads(p.read_text("utf-8"))


# ---------------------------------------------------------------- reading

def _base(gun_id):
    gun_id = int(gun_id)
    return gun_id - MOD_OFFSET if gun_id >= MOD_OFFSET and gun_id - MOD_OFFSET in factory.guns() else gun_id


def _doll_row(g):
    base = _base(g["gun_id"])
    mod = _int(g.get("if_modification"))
    row = {"rid": str(g["id"]), "id": base, "level": _int(g["gun_level"]), "links": _int(g.get("number")) or 1,
           "skill1": _int(g.get("skill1")), "skill2": _int(g.get("skill2")), "mod": mod,
           "affection": _int(g.get("favor")) // 10000, "oath": 1 if _int(g.get("soul_bond")) else 0}
    limits = {"level": [1, 120 if mod else 100], "affection": [0, _favor_cap(g, mod) // 10000]}
    if base + MOD_OFFSET not in factory.guns():
        limits["mod"] = [0, 0]
    if not mod and not _int(factory.guns().get(base, {}).get("skill2")):
        limits["skill2"] = [0, 0]
    if _int(g.get("team_id")):
        row["busy"] = "in an echelon"
    row["limits"] = limits
    return row


def _favor_cap(g, mod):
    return FAVOR["oath_mod" if mod else "oath"] if _int(g.get("soul_bond")) else FAVOR["plain"]


def _equip_cap(equip_id):
    return _int(workshop.equips().get(int(equip_id), {}).get("max_level")) or 10


def _sections(state):
    out = {"dolls": [_doll_row(g) for g in state.get("gun_with_user_info") or []]}
    worn = {}
    for g in state.get("gun_with_user_info") or []:
        for k in ("equip1", "equip2", "equip3", "equip4"):
            if _int(g.get(k)):
                worn[str(g[k])] = str(g["id"])
    out["equipment"] = [{"rid": str(e["id"]), "id": _int(e["equip_id"]), "level": _int(e.get("equip_level")),
                         "limits": {"level": [0, _equip_cap(e["equip_id"])]},
                         **({"busy": "worn by a T-Doll"} if _int(e.get("gun_with_user_id")) or str(e["id"]) in worn else {})}
                        for e in _values(state.get("equip_with_user_info"))]
    out["fairies"] = [{"rid": str(f["id"]), "id": _int(f["fairy_id"]), "level": _int(f.get("fairy_lv")),
                       "stars": _int(f.get("quality_lv")), "skill": _int(f.get("skill_lv")),
                       **({"busy": "in an echelon"} if _int(f.get("team_id")) else {})}
                      for f in _values(state.get("fairy_with_user_info"))]
    out["hocs"] = [{"rid": str(q["id"]), "id": _int(q["squad_id"]), "level": _int(q.get("squad_level")),
                    "stars": _int(q.get("rank")), "skill1": _int(q.get("skill1")), "skill2": _int(q.get("skill2")),
                    "skill3": _int(q.get("skill3"))} for q in _values(state.get("squad_with_user_info"))]
    teamed = json.dumps(state.get("sangvis_team_with_user_info") or [])
    out["coalition"] = [{"rid": str(s["id"]), "id": _int(s["sangvis_id"]), "level": _int(s.get("sangvis_level")),
                         **({"busy": "in an echelon"} if f'"{s["id"]}"' in teamed else {})}
                        for s in _values(state.get("sangvis_with_user_info"))]
    items = {int(r["id"]): r for r in stc.table("item")}
    out["items"] = [{"rid": str(i["item_id"]), "id": _int(i["item_id"]), "number": _int(i.get("number")),
                     "limits": {"number": [0, _item_cap(items.get(_int(i["item_id"])))]}}
                    for i in state.get("item_with_user_info") or [] if _int(i.get("number")) > 0]
    return out


def _item_cap(row):
    return _int((row or {}).get("upper_limit")) or COLUMNS["items"][0][3]


def load(uid):
    state = _read(uid)
    ui = state.get("user_info") or {}
    sections = _sections(state)
    return {"uid": str(uid), "name": ui.get("name") or "", "level": _int(ui.get("lv")),
            "commander": [{"key": k, "label": label, "min": lo, "max": hi, "value": _int(ui.get(k))}
                          for k, label, lo, hi in COMMANDER],
            "sections": {kind: {"columns": [dict(key=k, label=label, min=lo, max=hi,
                                                 **({"check": True} if (kind, k) in CHECKS else {}))
                                            for k, label, lo, hi in COLUMNS[kind]],
                                "removable": kind in REMOVABLE, "rows": rows}
                         for kind, rows in sections.items()},
            "backups": len(_backups(uid))}


# ---------------------------------------------------------------- writing

def _clamp(v, lo, hi):
    return max(lo, min(hi, _int(v)))


def _set_doll(g, row):
    base = _base(g["gun_id"])
    opts = {k: row[k] for k in ("level", "skill1", "skill2", "mod") if k in row}
    if "links" in row:
        opts["number"] = row["links"]
    if opts.get("skill2") == 0:
        opts.pop("skill2")          # a doll without a second skill keeps 0 (_set_gun leaves it alone)
    mods._set_gun(g, base, opts)         # enhancement (pow/hit/dodge/rate fed) stays as it was
    _second_skill(g)
    if "oath" in row:
        on = bool(_int(row["oath"]))
        if on and not _int(g.get("soul_bond")):
            g["soul_bond_time"] = str(int(time.time()))
        g["soul_bond"] = "1" if on else "0"
        if not on:
            g["soul_bond_time"] = "0"
    cap = _favor_cap(g, _int(g.get("if_modification")))
    g["max_favor"] = g["favor_toplimit"] = str(cap)
    if "affection" in row:
        g["favor"] = str(_clamp(row["affection"], 0, cap // 10000) * 10000)
    g["favor"] = str(min(_int(g.get("favor")), cap))


def _second_skill(g):
    if _int(g.get("if_modification")) and not _int(g.get("skill2")):
        g["skill2"] = "1"           # the Neural Upgrade brings a second skill


def _set_equip(e, row):
    cap = _equip_cap(e["equip_id"])
    level = _clamp(row.get("level", e.get("equip_level")), 0, cap)
    if level == cap:
        stats = {k: e[k] for k in workshop.STAT_KEYS if k in e}
        workshop.max_equip(e)
        e.update(stats)             # the level only; calibration stays
    else:
        e["equip_exp"] = str(_equip_exp(e["equip_id"], level))
    e["equip_level"] = str(level)


def _equip_exp(equip_id, level):
    from .quests import _config
    rank = str(_int(workshop.equips().get(int(equip_id), {}).get("rank")) or 3)
    rate = dict(x.split(":") for x in str(_config().get("equip_exp_rate") or "").split(",") if ":" in x).get(rank, 1)
    need = [int(int(r["exp"]) * float(rate) + 0.999) for r in stc.catch("equip_exp_info") if int(r["level"]) <= level]
    return max(need, default=0)


def _set_fairy(f, row):
    exp = {int(r["id"]): int(r["exp"]) for r in stc.catch("fairy_exp_info")}
    level = _clamp(row.get("level", f.get("fairy_lv")), 1, 100)
    stars = _clamp(row.get("stars", f.get("quality_lv")), 1, 5)
    f.update(fairy_lv=str(level), fairy_exp=str(exp.get(level, 0)), quality_lv=str(stars),
             skill_lv=str(_clamp(row.get("skill", f.get("skill_lv")), 1, 10)))
    f["quality_exp"] = "3000" if stars == 5 else "0"      # progress toward the next star


def _set_hoc(state, q, row):
    exp = {int(r["lv"]): int(r["exp"]) for r in stc.table("squad_exp")}
    level = _clamp(row.get("level", q.get("squad_level")), 1, max(exp, default=100))
    q.update(squad_level=str(level), squad_exp=str(exp.get(level, 0)),
             rank=str(_clamp(row.get("stars", q.get("rank")), 1, 5)))
    for k in ("skill1", "skill2", "skill3"):
        q[k] = str(_clamp(row.get(k, q.get(k)), 1, 10))
    q["life"] = str(squads.panel_attribute(state, q, "hp"))


def _set_coalition(s, row):
    level = _clamp(row.get("level", s.get("sangvis_level")), 1, 100)
    s["sangvis_level"] = str(level)
    s["sangvis_exp"] = str(sum(int(r["exp"]) for r in stc.table("sangvis_exp") if int(r["lv"]) < level))


def _add(state, kind, entry):
    uid = str(state["user_info"].get("user_id", ""))
    unit, count, top = int(entry["id"]), _clamp(entry.get("count") or 1, 1, 99), bool(entry.get("max"))
    if kind == "dolls":
        if unit not in factory.guns():
            raise EditError(f"no T-Doll {unit}")
        base = _base(unit)
        upgraded = {"mod": 3, "level": 100} if base != unit else {}     # the picker's Neural Upgrade entry
        for _ in range(count):
            g = factory.new_gun_record(state, base, uid)
            g["max_favor"] = g["favor_toplimit"] = str(FAVOR["plain"])
            if top:
                mods._set_gun(g, base, {**upgraded, "level": 120 if upgraded else 100, "number": 5, "skill1": 10,
                                        "skill2": 10, "enhance": 1})
                mods._keep_gun(g)
            else:
                mods._set_gun(g, base, upgraded)
            _second_skill(g)
    elif kind == "equipment":
        if unit not in workshop.equips():
            raise EditError(f"no equipment {unit}")
        for _ in range(count):
            e = workshop.new_equip(state, unit)
            if top:
                workshop.max_equip(e)
    elif kind == "fairies":
        if unit not in workshop.fairies():
            raise EditError(f"no fairy {unit}")
        for _ in range(count):
            f = workshop.new_fairy(state, unit, workshop._talents()[0])
            if top:
                mods._max_fairy(f)
    elif kind == "hocs":
        if mods._squad_record(state, unit) is not None:
            return
        if unit not in mods._squads():
            raise EditError(f"no HOC {unit}")
        q = squads.add_squad(state, {"squad_id": unit})["squad_info"]
        if top:
            mods._max_squad(state, q, unit)
    elif kind == "coalition":
        if unit not in mods._sangvis():
            raise EditError(f"no Coalition unit {unit}")
        for _ in range(count):
            s = mods.new_sangvis_record(state, unit, uid)
            if top:
                mods._max_sangvis(s, unit)
    elif kind == "items":
        rec = squads._item(state, unit)
        row = next((r for r in stc.table("item") if int(r["id"]) == unit), None)
        if row is None:
            raise EditError(f"no item {unit}")
        rec["number"] = str(min(_item_cap(row), _int(rec.get("number")) + _clamp(entry.get("count") or 1, 1, 99999999)))


def _remove(state, kind, rids, busy):
    blocked = rids & busy
    if blocked:
        raise EditError(f"{len(blocked)} {kind} can't be removed while they're in use (in an echelon or worn); "
                        f"take them out in the game first")
    if not rids:
        return
    if kind == "dolls":
        state["gun_with_user_info"] = [g for g in state["gun_with_user_info"] if str(g["id"]) not in rids]
        for e in _values(state.get("equip_with_user_info")):
            if str(e.get("gun_with_user_id")) in rids:
                e["gun_with_user_id"] = "0"     # what it wore goes back to storage
    elif kind == "equipment":
        eq = state["equip_with_user_info"]
        if isinstance(eq, dict):
            for r in rids:
                eq.pop(r, None)
        else:
            state["equip_with_user_info"] = [e for e in eq if str(e["id"]) not in rids]
    elif kind == "fairies":
        from .inventory import _remove_keyed
        state["fairy_with_user_info"] = _remove_keyed(state["fairy_with_user_info"], rids)
    elif kind == "coalition":
        state["sangvis_with_user_info"] = [s for s in state["sangvis_with_user_info"] if str(s["id"]) not in rids]
    elif kind == "items":
        for i in state.get("item_with_user_info") or []:
            if str(i["item_id"]) in rids:
                i["number"] = "0" if isinstance(i["number"], str) else 0


def apply(state, body):
    """Apply the page's changes to a save (in place)."""
    ui = state["user_info"]
    for k, _, lo, hi in COMMANDER:
        v = (body.get("commander") or {}).get(k)
        if v is not None:
            n = _clamp(v, lo, hi)
            ui[k] = str(n) if isinstance(ui.get(k, ""), str) else n
    now = _sections(state)
    records = {
        "dolls": {str(g["id"]): g for g in state.get("gun_with_user_info") or []},
        "equipment": {str(e["id"]): e for e in _values(state.get("equip_with_user_info"))},
        "fairies": {str(f["id"]): f for f in _values(state.get("fairy_with_user_info"))},
        "hocs": {str(q["id"]): q for q in _values(state.get("squad_with_user_info"))},
        "coalition": {str(s["id"]): s for s in _values(state.get("sangvis_with_user_info"))},
        "items": {str(i["item_id"]): i for i in state.get("item_with_user_info") or []},
    }
    for kind, part in (body.get("sections") or {}).items():
        if kind not in COLUMNS:
            raise EditError(f"unknown section {kind}")
        before = {r["rid"]: r for r in now[kind]}
        rows = part.get("rows")
        if rows is not None:
            sent = {str(r["rid"]): r for r in rows}
            if kind in REMOVABLE:
                _remove(state, kind, set(before) - set(sent), {rid for rid, r in before.items() if r.get("busy")})
            for rid, r in sent.items():
                old, rec = before.get(rid), records[kind].get(rid)
                if old is None or rec is None:
                    continue
                change = {k: r[k] for k, *_ in COLUMNS[kind] if k in r and _int(r[k]) != _int(old.get(k))}
                if not change:
                    continue
                if kind == "dolls":
                    _set_doll(rec, change)
                elif kind == "equipment":
                    _set_equip(rec, change)
                elif kind == "fairies":
                    _set_fairy(rec, change)
                elif kind == "hocs":
                    _set_hoc(state, rec, change)
                elif kind == "coalition":
                    _set_coalition(rec, change)
                elif kind == "items":
                    lo, hi = old["limits"]["number"]
                    rec["number"] = str(_clamp(change["number"], lo, hi))
        for entry in part.get("add") or []:
            _add(state, kind, entry)
    ui["maxgun"] = str(max(_int(ui.get("maxgun")), len(state.get("gun_with_user_info") or [])))
    ui["maxequip"] = str(max(_int(ui.get("maxequip")), len(_values(state.get("equip_with_user_info")))))
    return state


def _backup_dir():
    return config.SAVE_DIR / "editor_backups"


def _backups(uid):
    d = _backup_dir()
    return sorted(d.glob(f"{int(uid)}.*.json"), key=lambda p: p.stat().st_mtime_ns) if d.is_dir() else []


def _write(uid, state):
    p = _path(uid)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), "utf-8")
    config.replace_file(tmp, p)


def save(uid, body):
    state = apply(_read(uid), body)
    d = _backup_dir()
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_path(uid), d / f"{int(uid)}.{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}.json")
    for old in _backups(uid)[:-BACKUPS]:
        old.unlink()
    _write(uid, state)
    return load(uid)


def restore(uid):
    """Put back the save as it was before the last editor save."""
    got = _backups(uid)
    if not got:
        raise EditError("there's no earlier copy to go back to")
    shutil.copyfile(got[-1], _path(uid))
    got[-1].unlink()
    return load(uid)
