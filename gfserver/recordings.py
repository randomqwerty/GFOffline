"""What live maps did that no table holds, from recorded runs (tools/import_maps.py, tools/import_spawns.py).

Two files, the same layout, added together: data/live_spawns.json ships with the server, and
config.MAP_RECORDINGS (map_recordings.json) is the player's own, read again whenever it changes.
  {"logs": [sha256 of each imported log], "night_read": [those imported with night maps read from
  night_enemy], "cleared_read": [those with won night runs read as spawning nothing], "closures_read": [those
  with closing nodes read], "decrypted_read": [those read with their encrypted calls decrypted],
  "arrivals_read": [those with arrival triggers read], "casts_read": [those with skill casts read],
  "missions": {"<mission id>": entry}}
An entry's spawns (import_spawns.py): turns, enemy_turns, grow, start, allies, blocked, other. Its markers:
  marker_runs   one per recorded run: {"reached": {phase: last turn}, "packages": the version's spot_package
                (maps with versions only), "markers": [[spot, special spot,
                skill, turn, phase, copies]]}, each hidden marker (a special spot of source 99910, the
                server's own) the first time a PHASES reply showed it. Markers that first showed in
                the reply to something the player did (a battle, a building's skill) aren't kept:
                the server makes those itself.
  combinations  {"<mission_combination_info>": times}: each version of the map the live Mission/combinationInfo
                sent (spot packages, win steps, drop keys: Dual Randomness EX's layers)
  closures      {"<trigger>|<node>,<node>...": times}: the nodes a startTurn reply closed (belong 99) together
                with the mission_trigger_engine id it played, a new set each turn (Operation Snake Eater 10, Pollinosis 5);
                closure_from: the first turn one came
  arrivals      {"<node>": {"trigger": id, "trans": {"<node>": belong}}}: a teamMove onto the node played the
                mission_trigger_engine id and changed those nodes (spot_trans), Dual Randomness EX's gates
  casts         {"<node>:<mission skill>": {"<node>": {"belong", "type"}}}: a myforceSkillPerform from the node opened
                those nodes (spot_trans), the Mirror Stage scanners' "Carrier Wave" 440011-440091
"""
import json
import os
import re

from . import config

PHASES = ("startMission", "startTurn", "startEnemyTurn", "startOtherSideTurn")
MARKER_SOURCE = 99910
_FILES = {}


def _read(path):
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    got = _FILES.get(path)
    if got is None or got[0] != mtime:
        try:
            data = json.loads(path.read_text("utf-8")).get("missions") or {}
        except (OSError, ValueError, AttributeError):
            data = {}
        got = _FILES[path] = (mtime, data if isinstance(data, dict) else {})
    return got[1]


def _own():
    """The player's recordings; tests (GF_NO_MODS) only read one they name with GF_MAP_RECORDINGS."""
    if os.environ.get("GF_NO_MODS") and "GF_MAP_RECORDINGS" not in os.environ:
        return {}
    return _read(config.MAP_RECORDINGS)


def mission(shipped, mid):
    """The map's entry from both files, counts added."""
    out = {}
    for data in (_read(shipped), _own()):
        add(out, data.get(str(mid)) or {})
    return out


def add(into, entry):
    """Add a stored entry's counts and runs to another."""
    for key in ("turns", "enemy_turns"):
        for turn, n in (entry.get(key) or {}).items():
            into.setdefault(key, {})[turn] = into.get(key, {}).get(turn, 0) + int(n)
    for key, width in (("grow", 3), ("start", 2), ("allies", 2), ("blocked", 2)):
        counts = {tuple(x[:width]): x[width] for x in into.get(key, [])}
        for x in entry.get(key) or []:
            counts[tuple(x[:width])] = counts.get(tuple(x[:width]), 0) + x[width]
        if counts or key in into:
            into[key] = [[*k, n] for k, n in sorted(counts.items()) if n]
    if entry.get("other"):
        into["other"] = into.get("other", 0) + int(entry["other"])
    if entry.get("marker_runs"):
        into.setdefault("marker_runs", []).extend(entry["marker_runs"])
    for key in ("combinations", "closures"):
        for info, n in (entry.get(key) or {}).items():
            got = into.setdefault(key, {})
            got[info] = got.get(info, 0) + int(n)
    for node, plan in (entry.get("arrivals") or {}).items():
        into.setdefault("arrivals", {}).setdefault(node, plan)
    for key, trans in (entry.get("casts") or {}).items():
        into.setdefault("casts", {}).setdefault(key, trans)
    if entry.get("closure_from"):
        into["closure_from"] = min(int(entry["closure_from"]), int(into.get("closure_from") or 999))
    return into


def _path(entry):
    return re.sub(r"^.*?(?=/[A-Z][A-Za-z]*/[A-Za-z]+$)", "", str(entry.get("URL") or "").split("?")[0])


def _on_spot(reply):
    fs = reply.get("fairy_skill_on_spot")
    if isinstance(fs, str):
        try:
            fs = json.loads(fs)
        except ValueError:
            return {}
    return fs if isinstance(fs, dict) else {}


def collect_markers(entries, mission_id):
    """{mission: [run]} from one log's entries (packet log order). mission_id(request) -> id or 0."""
    out, run, version = {}, None, {}
    for e in entries:
        path, reply = _path(e), e.get("Response")
        if not path.startswith("/Mission/") or not isinstance(reply, dict):
            continue
        name = path.rsplit("/", 1)[-1]
        if name == "combinationInfo" and isinstance(e.get("Request"), dict):
            try:
                info = json.loads(reply.get("mission_combination_info") or "{}")
            except ValueError:
                info = {}
            if isinstance(info, dict) and info.get("spot_package") is not None:
                version[str(e["Request"].get("mission_id"))] = str(info["spot_package"])
        if name == "startMission":
            mid = mission_id(e.get("Request"))
            run = None
            if mid:
                run = {"turn": 1, "seen": set(), "copies": {}, "reached": {"startMission": 1},
                       "packages": version.get(str(mid))}
                out.setdefault(mid, []).append(run)
        if run is None:
            continue
        if name == "startTurn":
            run["turn"] += 1
        if name in PHASES:
            run["reached"][name] = run["turn"]
        for spot, insts in _on_spot(reply).items():
            for iid, v in (insts or {}).items() if isinstance(insts, dict) else ():
                if iid in run["seen"] or not isinstance(v, dict):
                    continue
                run["seen"].add(iid)
                if int(v.get("source_type") or 0) != MARKER_SOURCE or name not in PHASES:
                    continue
                key = (int(spot), int(v.get("special_spot_config_id") or 0),
                       int(v.get("mission_skill_config_id") or 0), run["turn"], name)
                if key[1]:
                    run["copies"][key] = run["copies"].get(key, 0) + 1
        if name == "abortMission" or reply.get("mission_win_result") or reply.get("mission_lose_result"):
            run = None
    return {mid: [dict({"reached": r["reached"], "markers": [[*k, n] for k, n in sorted(r["copies"].items())]},
                       **({"packages": r["packages"]} if r["packages"] is not None else {}))
                  for r in runs] for mid, runs in out.items()}


CLOSED = "99"


def _belongs(reply):
    rows = reply.get("night_spots") or reply.get("spot_act_info") or []
    return {int(r["spot_id"]): str(r.get("belong")) for r in rows if isinstance(r, dict) and str(r.get("spot_id", "")).isdigit()}


def collect_closures(entries, mission_id, table_hidden=frozenset()):
    """{mission: ({"<trigger>|<nodes>": times}, first turn)}: per run, each startTurn reply that played a
    mission_trigger_engine id and closed a different set of nodes (belong 99, leaving out nodes the spot table
    itself hides) than the reply before."""
    out, run = {}, None
    for e in entries:
        path, reply = _path(e), e.get("Response")
        if not path.startswith("/Mission/") or not isinstance(reply, dict):
            continue
        name = path.rsplit("/", 1)[-1]
        if name == "startMission":
            mid = mission_id(e.get("Request"))
            run = {"mid": mid, "turn": 1, "closed": frozenset()} if mid else None
            continue
        if run is None:
            continue
        if name == "startTurn":
            run["turn"] += 1
            closed = frozenset(k for k, v in _belongs(reply).items() if v == CLOSED and k not in table_hidden)
            trig = [str(t) for t in reply.get("mission_trigger_engine") or () if str(t).isdigit()]
            if trig and closed and closed != run["closed"]:
                got, first = out.setdefault(run["mid"], ({}, run["turn"]))
                key = f"{trig[0]}|{','.join(str(x) for x in sorted(closed))}"
                got[key] = got.get(key, 0) + 1
                out[run["mid"]] = (got, min(first, run["turn"]))
            run["closed"] = closed
        if name == "abortMission" or reply.get("mission_win_result") or reply.get("mission_lose_result"):
            run = None
    return out


def collect_arrivals(entries, mission_id):
    """{mission: {"<node>": {"trigger", "trans"}}}: each teamMove reply that played a mission_trigger_engine id
    with spot_trans (every node's was the same each time, 77 nodes in 2026-12's logs)."""
    out, mid = {}, 0
    for e in entries:
        path, reply, req = _path(e), e.get("Response"), e.get("Request")
        if path == "/Mission/startMission":
            mid = mission_id(req)
        if path != "/Mission/teamMove" or not mid or not isinstance(reply, dict) or not isinstance(req, dict):
            continue
        trig = [str(t) for t in reply.get("mission_trigger_engine") or () if str(t).isdigit()]
        trans = reply.get("spot_trans")
        if trig and isinstance(trans, dict) and trans and str(req.get("to_spot_id") or "").isdigit():
            out.setdefault(mid, {}).setdefault(str(req["to_spot_id"]), {
                "trigger": trig[0], "trans": {str(k): str(v.get("belong")) for k, v in trans.items()
                                              if isinstance(v, dict) and v.get("belong") is not None}})
    return out


def collect_casts(entries, mission_id):
    """{mission: {"<node>:<skill>": {"<node>": {"belong", "type"}}}}: each myforceSkillPerform of one skill whose reply
    changed nodes (spot_trans); the same cast gave the same nodes each time (10654's seven scanners, two runs)."""
    out, mid = {}, 0
    for e in entries:
        path, reply, req = _path(e), e.get("Response"), e.get("Request")
        if path == "/Mission/startMission":
            mid = mission_id(req)
        if path != "/Mission/myforceSkillPerform" or not mid or not isinstance(reply, dict) or not isinstance(req, dict):
            continue
        skills, trans = req.get("active_mission_skills"), reply.get("spot_trans")
        node = str(req.get("person_spot") or "")
        if not isinstance(skills, dict) or len(skills) != 1 or not node.isdigit() or not isinstance(trans, dict) or not trans:
            continue
        out.setdefault(mid, {}).setdefault(f"{node}:{next(iter(skills))}", {
            str(k): {f: str(v[f]) for f in ("belong", "type") if v.get(f) is not None}
            for k, v in trans.items() if isinstance(v, dict) and str(k).isdigit()})
    return out


def collect_combinations(entries):
    """{mission: {"<mission_combination_info>": times}} from one log's Mission/combinationInfo replies."""
    out = {}
    for e in entries:
        reply, req = e.get("Response"), e.get("Request")
        if _path(e) != "/Mission/combinationInfo" or not isinstance(reply, dict) or not isinstance(req, dict):
            continue
        info = reply.get("mission_combination_info")
        mid = int(req.get("mission_id") or 0) if str(req.get("mission_id") or "").isdigit() else 0
        if mid and isinstance(info, str) and info.strip():
            got = out.setdefault(mid, {})
            got[info] = got.get(info, 0) + 1
    return out
