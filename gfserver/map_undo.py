"""Undo on campaign and event maps: Mission/undoOffline puts the save back as it was before the player's last action.

handlers._change_state calls before() and after() around every call. While a map is open, each player action on it
(a move, a deployment, a supply, a fairy or unit skill, ...) keeps a copy of the whole save from before it, so an undo
puts back everything: the map, the units' supplies, damage, cooldowns, resources, exp and quest counts. A battle belongs
to the move that started it and keeps no copy of its own. Calls that change nothing keep no copy. Undo stays within a
turn: endTurn drops the copies (ENDED).

Copies are kept in memory (the KEEP latest per account) and are dropped when the map starts, ends or is left, when the
server restarts, and when a call outside the map changes the save (a copy would undo that too).

A call that shows the player something hidden can't be undone, and neither can anything before it (sights()): a hidden
node opening, and on night maps any spot coming into sight that wasn't in sight earlier this turn (empty spots too: what
isn't there is news as well), an enemy or a third party / enemy-side force coming into sight where it wasn't known to
be, and every skill cast (NIGHT_FINAL: not all of their sight is modelled, a summoned clone's for one). The copies are
dropped and undo answers BLOCKED.

Mission/undoOffline (client_patch/map_tools.lua) replies {"undone": 0, "reason": <text for the player>} or
{"undone": 1, "left": <copies left>, "redraw": {...}}. redraw is what the client needs to draw the map again without
logging in: "map", the map parts of the login reply (missions.resume_info: spot_act_info, mission_act_info,
spot_trans_info), and the values to put back in the client's own records: "guns" [{id, life, exp, level, favor, ammo,
mre}], "fairies" [{id, exp, level}], "sangvis" [{id (team), ammo, mre}], "sangvis_units" [{id, life, exp, level,
favor}], "squads" [{id, ammo, mre, life, exp, level}] and "vehicles" [{id, ammo, mre, life, exp, energy, energyExr}] (life, exp and
energy where the record changed), "items" [{item_id, number}] for every item count that changed (Fairy Command points, combat reports),
"user" {mp, ammo, mre, part, gem, core, exp, level}, and "remove_guns" / "remove_equips" / "remove_sangvis", the ids of
what the undone battles gave. RECORDS lists what that covers; when the undo changed anything else, redraw is left out
and "relogin_for" names what (uncovered()). The client then logs in again, and the login reply reopens the map.
"""
import json
import threading
import zlib

from . import missions

UNDO = "Mission/undoOffline"
# Supply all (client_patch/map_tools.lua) sends this first: the supply calls after it, up to the next other call,
# keep one copy between them, so one undo takes them all back
GROUP = "Mission/undoGroupOffline"
SUPPLIES = {"Mission/supplyTeam", "Mission/supplySangvis", "Mission/supplySquad", "Mission/supplyVehicle"}
KEEP = 30
# the enemy's (and other sides') turn: from the client's endTurn chain, never an action of the player's
TURN_CHAIN = {"Mission/startEnemyTurn", "Mission/enemyTurnMove", "Mission/endEnemyTurn", "Mission/startTurn",
              "Mission/startOtherSideTurn", "Mission/othersideTurnMove", "Mission/endOtherSideTurn"}
NOT_STEPS = {"Mission/startMission", "Mission/abortMission", UNDO, GROUP}

_lock = threading.Lock()
_hist = {}      # uid -> {"mission": mission_id, "steps": [compressed save], "enemy_turn": bool, "why": reason when
#                no copies are left (ENDED, BLOCKED), "lit": spots seen this turn}
_group = {}     # uid -> "open" (GROUP sent) or "taken" (its first supply kept the copy)


def _dump(state):
    return json.dumps(state, ensure_ascii=False, separators=(",", ":"))


def _is_battle(function):
    return function.endswith("BattleFinish") or function.endswith("battleFinish")


def clear(uid):
    with _lock:
        _hist.pop(str(uid), None)
        _group.pop(str(uid), None)


def steps_left(uid):
    with _lock:
        return len((_hist.get(str(uid)) or {}).get("steps") or [])


def begin_group(uid):
    """The supply calls that follow are one undo step (see GROUP)."""
    with _lock:
        _group[str(uid)] = "open"


BLOCKED = "Can't undo: an action since then showed you more of the map."
ENDED = "Can't undo: the turn has ended. Undo only goes back within a turn."
NIGHT_FINAL = {"Mission/fairySkillPerform", "Mission/sangvisSkillPerform", "Mission/sangvisActiveSpecialSkill",
               "Mission/myforceSkillPerform", "Mission/myforceActiveSpecialSkill", "Mission/vehicleSkillPerform",
               "Mission/arbitrarySkillPerform", "Mission/buildingSkillPerform"}


def sights(state):
    """What the player can see of what the map hides: (hidden spots, {enemy instance: spot} in sight, the enemies
    known out of sight (missions' "known"), {third party / enemy-side force: spot} in sight, the spots in sight).
    Sights only on night maps."""
    m = state.get("_mission")
    hidden = frozenset(str(s["spot_id"]) for s in m["spots"] if missions._hidden(s))
    if not missions.is_night(m["mission_id"]):
        return hidden, {}, {}, {}, frozenset()
    seen = missions.visible_spots(state, m)
    enemies = {str(s["enemy_instance_id"]): int(s["spot_id"]) for s in missions._enemy_spots(m)
               if int(s["spot_id"]) in seen}
    forces = {str(k): int(a["spot"]) for k, a in (m.get("allies") or {}).items()
              if a.get("belong") != missions.ALLY_FRIENDLY and not a.get("myside") and int(a["spot"]) in seen}
    return hidden, enemies, dict(m.get("known") or {}), forces, frozenset(seen)


def revealed(was, now, lit=frozenset()):
    """True when now (sights()) shows something was (sights() before the call) didn't, or a spot outside lit (the spots
    seen earlier this turn)."""
    hidden, enemies, known, forces, seen = was
    if hidden - now[0] or now[4] - seen - lit:
        return True
    if any(i not in enemies and str(known.get(i)) != str(sid) for i, sid in now[1].items()):
        return True
    return any(k not in forces for k in now[3])


def before(uid, function, state):
    """What after() needs to know about this call: None or (kind, save text, sights()); kind "step" (keep a copy),
    "watch" (drop the copies if the save changed) or None (only check what it showed)."""
    uid, m = str(uid), state.get("_mission")
    with _lock:
        h = _hist.get(uid)
        if m is None or function in NOT_STEPS:
            return None
        if h is not None and h["mission"] != m.get("mission_id"):
            _hist.pop(uid, None)
            h = None
        if not str(function).startswith("Mission/"):
            return ("watch", _dump(state), None) if h and h["steps"] else None
        seen = sights(state)
        if _group.get(uid):
            if function not in SUPPLIES:
                _group.pop(uid, None)
            elif _group[uid] == "taken":
                return (None, None, seen)       # the group's first supply kept the copy
            else:
                _group[uid] = "taken"
        if function in TURN_CHAIN or (h and h.get("enemy_turn")):
            return None                         # past the endTurn, which dropped the copies
        if _is_battle(function):
            return (None, None, seen)
    return ("step", _dump(state), seen)


def after(uid, function, state, token):
    uid, m = str(uid), state.get("_mission")
    with _lock:
        if m is None or function in ("Mission/startMission", "Mission/abortMission"):
            _hist.pop(uid, None)
            return
        h = _hist.setdefault(uid, {"mission": m.get("mission_id"), "steps": [], "enemy_turn": False})
        if function == "Mission/endTurn":
            h.update(enemy_turn=True, steps=[], why=ENDED, lit=frozenset())
            return
        elif function == "Mission/startTurn":
            h["enemy_turn"] = False
        if token is None:
            return
        kind, text, seen = token
        if seen is not None:
            now = sights(state)
            lit = h.get("lit") or frozenset()
            h["lit"] = lit | seen[4] | now[4]
            night = missions.is_night(m["mission_id"])
            if revealed(seen, now, lit) or (night and function in NIGHT_FINAL and text is not None and _dump(state) != text):
                h["steps"], h["why"] = [], BLOCKED
                return
        if kind is None:
            return
        same = _dump(state) == text
        if kind == "watch":
            if not same:
                _hist.pop(uid, None)
            return
        if not same:
            h["steps"].append(zlib.compress(text.encode("utf-8"), 1))
            del h["steps"][:-KEEP]


def on_login(uid):
    """A login reopens the map on the player's turn (missions.resume_info), even one closed during the enemy's."""
    with _lock:
        h = _hist.get(str(uid))
        if h is not None:
            h["enemy_turn"] = False


def undo(uid, state):
    """Mission/undoOffline: replace state with the copy from before the last action."""
    uid = str(uid)
    with _lock:
        h = _hist.get(uid)
        m = state.get("_mission")
        if m is None:
            return {"undone": 0, "reason": "No map is open."}
        if h is None or h["mission"] != m.get("mission_id") or not h["steps"]:
            return {"undone": 0, "reason": (h or {}).get("why") or "Nothing to undo."}
        if h.get("enemy_turn"):
            return {"undone": 0, "reason": "Wait for your turn."}
        old = json.loads(zlib.decompress(h["steps"].pop()).decode("utf-8"))
        left = len(h["steps"])
    now = json.loads(_dump(state))
    state.clear()
    state.update(old)
    m = state.get("_mission") or {}
    m["resume_sent"], m["resume_seen"] = False, False      # for a login: the map is sent again (missions.resume_info)
    reply = {"undone": 1, "left": left}
    missing = uncovered(now, state)
    if not missing:
        reply["redraw"] = redraw(now, state)
        m["resume_sent"], m["resume_seen"] = False, False  # the client draws it from this reply
    else:
        reply["relogin_for"] = missing[:20]                  # logged by the client (mod_errors.txt)
    return reply


# what the redraw puts back; anything else that changed needs a login
GUN_FIELDS = {"life", "gun_exp", "gun_level", "favor", "ammo", "mre"}
FAIRY_FIELDS = {"fairy_exp", "fairy_lv"}
USER_FIELDS = {"mp", "ammo", "mre", "part", "gem", "core", "experience", "lv",
               "last_recover_time", "last_bp_recover_time", "last_favor_recover_time"}
# save key -> (the field records are keyed by, the fields the redraw puts back)
RECORDS = {"gun_with_user_info": ("id", GUN_FIELDS), "fairy_with_user_info": ("id", FAIRY_FIELDS),
           "equip_with_user_info": ("id", set()),
           "sangvis_with_user_info": ("id", {"life", "sangvis_exp", "sangvis_level", "favor"}),
           "sangvis_team_with_user_info": ("team_id", {"ammo", "mre"}),
           "squad_with_user_info": ("id", {"life", "squad_exp", "squad_level", "ammo", "mre"}),
           "vehicle_with_user_info": ("id", {"life", "exp", "ammo", "mre", "energy", "energy_bak"}),
           # every item's count (Fairy Command points spent by fairy skills, combat reports from free exp, drops)
           "item_with_user_info": ("item_id", {"number", "last_recover_time"})}
# what an undone battle gave (taken out on the client); items gained or spent are set to their count
DROPPED = {"gun_with_user_info": "remove_guns", "equip_with_user_info": "remove_equips",
           "sangvis_with_user_info": "remove_sangvis", "item_with_user_info": None}


def _by_id(records, key="id"):
    records = records.values() if isinstance(records, dict) else records or []
    return {str(r.get(key)): r for r in records if isinstance(r, dict)}


def _changed(a, b):
    return {k for k in set(a) | set(b) if a.get(k) != b.get(k)}


def uncovered(now, old):
    """What the save went back in that the client's map redraw doesn't put back ([] when it covers it all)."""
    out = []
    for key in sorted(_changed(now, old)):
        if key.startswith("_"):
            continue            # the server's own (the map, quest counts, mail): read by the client only when shown
        if key == "user_info":
            out += [f"user_info.{k}" for k in sorted(_changed(now[key], old[key]) - USER_FIELDS)]
        elif key in RECORDS:
            field, fields = RECORDS[key]
            a, b = _by_id(now.get(key), field), _by_id(old.get(key), field)
            if set(b) - set(a) and key != "item_with_user_info":
                out.append(f"{key}: given back")
            if set(a) - set(b) and key not in DROPPED:
                out.append(f"{key}: taken back")
            out += sorted({f"{key}.{k}" for i in set(a) & set(b) for k in _changed(a[i], b[i]) - fields})
        else:
            out.append(key)
    return out


def redraw_covers(now, old):
    """True when the save went back only in what the client's map redraw puts back."""
    return not uncovered(now, old)


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _reset_skills(act, m, was):
    """The client keeps a skill's cooldown on its unit (MissionAction$$LoadFairySkillPerform sets the ones listed and
    leaves the rest), so a cooldown the undo took away is listed as ready (next_skill_cd_turn = last turn: one used
    this turn carries this turn and stays spent, ZLS's Ai Mizuno after an undo). Effect sets
    the undo emptied are sent empty ("[]", as resume_info sends an empty one), where resume_info leaves them out."""
    if not isinstance(act, dict):
        return
    cds = m.get("cooldowns") or {}
    gone = [dict(c, next_skill_cd_turn=int(m["turn"]) - 1) for k, c in (was.get("cooldowns") or {}).items() if k not in cds]
    if gone:
        act["fairy_skill_perform"] = json.dumps(list(cds.values()) + gone, separators=(",", ":"))
    if (was.get("effects") or {}).get("specials") or (was.get("effects") or {}).get("buffs"):
        for key in ("fairy_skill_on_spot",) + tuple(missions._EFFECT_KEYS.values()):
            act.setdefault(key, "[]")


def redraw(now, state):
    """The undo reply's "redraw" (see the module docstring)."""
    view = missions.resume_info(state)
    m = state["_mission"]
    out = {"map": {k: view[k] for k in ("spot_act_info", "mission_act_info", "spot_trans_info") if k in view}}
    _reset_skills(out["map"].get("mission_act_info"), m, now.get("_mission") or {})
    teams = {str(t) for t in m.get("team_pos") or {}} | {str(t) for t in (now.get("_mission") or {}).get("team_pos") or {}}
    then = _by_id(now.get("gun_with_user_info"))
    guns = []
    for gid, g in _by_id(missions._with_res(m, state.get("gun_with_user_info"), "gun", "id") or state.get("gun_with_user_info")).items():
        if str(g.get("team_id")) in teams or then.get(gid) != _by_id(state.get("gun_with_user_info")).get(gid):
            guns.append({"id": _int(gid), "life": _int(g.get("life")), "exp": _int(g.get("gun_exp")), "level": _int(g.get("gun_level"), 1),
                         "favor": _int(g.get("favor")), "ammo": _int(g.get("ammo")), "mre": _int(g.get("mre"))})
    out["guns"] = guns
    then = _by_id(now.get("fairy_with_user_info"))
    out["fairies"] = [{"id": _int(fid), "exp": _int(f.get("fairy_exp")), "level": _int(f.get("fairy_lv"), 1)}
                      for fid, f in _by_id(state.get("fairy_with_user_info")).items() if then.get(fid) != f]
    # every unit with supplies on the map, now or before the undo: its supplies as they were
    keys = set(m.get("res") or {}) | set((now.get("_mission") or {}).get("res") or {})
    for kind, name in (("sangvis", "sangvis"), ("squad", "squads"), ("vehicle", "vehicles")):
        rows = []
        for key in sorted(k for k in keys if k.startswith(kind + ":")):
            uid = key.split(":", 1)[1]
            res = (m.get("res") or {}).get(key)
            if res is None:
                rec = missions._res_record(state, kind, uid) or {}
                full = missions.FULL[kind]
                res = {"ammo": _int(rec.get("ammo"), full[0]), "mre": _int(rec.get("mre"), full[1])}
            rows.append({"id": _int(uid), "ammo": _int(res["ammo"]), "mre": _int(res["mre"])})
        out[name] = rows
    # the records' own values (life, exp, level) where they changed: Coalition dolls, squads, vehicles
    for key, name, fields in (("sangvis_with_user_info", "sangvis_units", {"life": "life", "exp": "sangvis_exp", "level": "sangvis_level", "favor": "favor"}),
                              ("squad_with_user_info", "squads", {"life": "life", "exp": "squad_exp", "level": "squad_level"}),
                              ("vehicle_with_user_info", "vehicles", {"life": "life", "exp": "exp", "energy": "energy", "energyExr": "energy_bak"})):
        then, rows = _by_id(now.get(key)), {str(r["id"]): r for r in out.get(name, [])}
        for rid, rec in _by_id(state.get(key)).items():
            if then.get(rid) is not None and then[rid] != rec:
                row = rows.setdefault(rid, {"id": _int(rid)})
                row.update({k: _int(rec.get(f)) for k, f in fields.items() if f in rec})
        out[name] = list(rows.values())
    then = _by_id(now.get("item_with_user_info"), "item_id")
    back = _by_id(state.get("item_with_user_info"), "item_id")
    out["items"] = [{"item_id": _int(i), "number": _int((back.get(i) or {}).get("number"))}
                    for i in sorted(set(then) | set(back), key=_int) if then.get(i) != back.get(i)]
    for key, name in DROPPED.items():
        if name:
            out[name] = sorted(_int(i) for i in set(_by_id(now.get(key))) - set(_by_id(state.get(key))))
    u = state.get("user_info") or {}
    out["user"] = {"mp": _int(u.get("mp")), "ammo": _int(u.get("ammo")), "mre": _int(u.get("mre")), "part": _int(u.get("part")),
                   "gem": _int(u.get("gem")), "core": _int(u.get("core")), "exp": _int(u.get("experience")), "level": _int(u.get("lv"), 1)}
    return out
