"""Learn what maps spawn from packet logs of live runs, for missions.py to play back.

  python tools/import_spawns.py <packet.log> [<packet.log> ...] [--out <file>]

The live server chose spawns from columns the shipped tables don't have (the client's
SpotInfo.grow_enemy_team_pool and its turn and defeat columns), so the only record of them is what
it sent during play. For every run in a gf_alarm log this counts:
  grow    each grow_enemy in a Mission/startEnemyTurn reply: spot, turn, team
  start   each enemy in the Mission/startMission reply on a spot whose table entry has another team
  allies  each allied force in the Mission/startMission reply that neither the spot table nor the
          request (forces the player deployed) put there: spot, ally team
  turns   how many runs reached each turn
  enemy_turns  how many runs reached each enemy turn, which gives the chance of each spawn (a run
          abandoned before the enemy moved doesn't count against it)
  blocked each enemy turn a heliport could not spawn on: not held by the enemy, or something on it,
          as the map stood before that turn. Those turns don't count against its spawns, and a
          heliport never seen able to spawn on a turn spawns as an unrecorded one would
  other   grow_enemy in any other reply (spawns on a kill, say): counted only, not played back

Night maps (mission special_type 1) send no grow_enemy and only the enemies in sight. Their spawns come
from night_enemy, the first time each enemy is seen. One sent without its birth turn gets it from the
instance ids, which run in spawn order: dated only when the enemies just below and above it in id
were born the same turn. Born on turn 2 or later counts as a grow on its heliport: the one it came
from, else the map's only one, else the one nearest by route (none on a tie). Born on turn 1 and seen
before the enemy first moved counts as a start enemy where it stands. As the fog hides whether a
heliport was free, every night heliport is blocked on every enemy turn: what was seen spawns every
time, and turns where nothing was seen fall back to the server's heliport rule. A night run won by a
battle with no enemy ever seen above the map's own in id spawned nothing anywhere (90005-90012: won
by beating the starting enemies), so its heliports count as free and empty-handed instead.

Only mission, spot and team numbers are written, nothing about the account. Results add up in
data/live_spawns.json, and a log already imported is skipped, so several sessions can be fed in over
time. A log imported before night maps were read this way ("night_read" lacks it) has its night runs
read again when given again: its old counts are swapped for the new ones. More runs give truer chances. Restart the server to use them. A mod's own spawn rules for a map
win over these.
"""
import hashlib
import json
import os
import re
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
os.environ["GF_NO_MODS"] = "1"
os.environ.setdefault("GF_SAVE_DIR", tempfile.mkdtemp())       # nothing here reads or writes saves
from import_packet_log import read_log  # noqa: E402
from gfserver import stc  # noqa: E402

OUT = ROOT / "data" / "live_spawns.json"


def _path(entry):
    return re.sub(r"^.*?(?=/[A-Z][A-Za-z]*/[A-Za-z]+$)", "", str(entry.get("URL") or "").split("?")[0])


def _mission_id(request):
    m = re.search(r'mission_id"?\s*[:=]\s*"?(\d+)', request if isinstance(request, str) else json.dumps(request or {}))
    return int(m.group(1)) if m else 0


def _rows(spots):
    return [s for s in (spots.values() if isinstance(spots, dict) else spots or []) if isinstance(s, dict)]


HELIPORTS = (3, 7)          # spot types (missions.SPOT_HELIPORT, SPOT_HEAVY)


def _occupied(s):
    return any(str(s.get(k) or "0") not in ("0", "") for k in ("enemy_team_id", "team_id", "sangvis_team_id", "vehicle_with_user_id"))         or bool(s.get("ally_instance_ids") or s.get("squad_instance_ids"))


def night_missions():
    """Mission ids of night maps (missions.NIGHT)."""
    return {int(r["id"]) for r in stc.table("mission") if int(r.get("special_type") or 0) == 1}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


@lru_cache(maxsize=1)
def _routes():
    """{mission: {spot: [spots an enemy can move to]}} from the spot table's route."""
    out = {}
    for r in stc.table("spot"):
        out.setdefault(int(r["mission_id"]), {})[int(r["id"])] = [
            int(x) for x in re.split(r"[,;]", str(r.get("route") or "")) if x.strip().isdigit()]
    return out


def _heliport_for(mid, spot, helis):
    """The heliport an enemy first seen on spot came from: spot itself, else the map's only one, else
    the one nearest by route, or 0 on a tie."""
    if spot in helis:
        return spot
    if len(helis) == 1:
        return helis[0]
    routes, steps = _routes().get(mid, {}), {}
    for h in helis:
        dist, todo = {h: 0}, [h]
        while todo and spot not in dist:
            cur = todo.pop(0)
            for nxt in routes.get(cur, ()):
                if nxt not in dist:
                    dist[nxt] = dist[cur] + 1
                    todo.append(nxt)
        if spot in dist:
            steps[h] = dist[spot]
    near = [h for h, d in steps.items() if d == min(steps.values())]
    return near[0] if len(near) == 1 else 0


def _night_seen(run, reply):
    """Notes each enemy the first time a night reply's night_enemy shows it."""
    for n in _rows(reply.get("night_enemy")):
        iid = _int(n.get("enemy_instance_id"))
        if iid and _int(n.get("enemy_birth_turn")):
            run["births"].setdefault(iid, _int(n.get("enemy_birth_turn")))
        if not iid or iid in run["known"]:
            continue
        run["known"].add(iid)
        if _int(n.get("enemy_team_id")):
            # latest turn it can have been born: this one once the enemy turn has begun
            latest = run["turn"] if run["enemy_phase"] else run["turn"] - 1
            run["first"][iid] = (_int(n.get("enemy_team_id")), _int(n.get("from_spot_id")), max(latest, 1),
                                 run["enemy_moved"])


def _birth_from_ids(dated, iid, latest):
    """Birth turn of an undated enemy from the dated ones around it in id, or 0 if unsure."""
    lower = [b for i, b in dated if i < iid]
    upper = [b for i, b in dated if i > iid]
    lo, hi = (lower[-1] if lower else 1), min(upper[0] if upper else latest, latest)
    return lo if lo == hi else 0


@lru_cache(maxsize=None)
def _table_enemies(mid):
    return sum(1 for r in stc.table("spot") if int(r["mission_id"]) == mid and int(r.get("enemy_team_id") or 0))


def _night_finish(run, seen, table_teams, heliports, cleared=True):
    """Counts the spawns a finished night run showed."""
    if cleared and run.get("won_by_battle") and max(run["known"] | {0}) <= _table_enemies(run["mission"]):
        for key in run["blocked"]:
            seen["blocked"][key] -= 1
    dated = sorted(run["births"].items())
    helis = heliports.get(run["mission"], [])
    for iid, (team, spot, latest, moved) in run["first"].items():
        birth = run["births"].get(iid) or _birth_from_ids(dated, iid, latest)
        if birth >= 2:
            h = _heliport_for(run["mission"], spot, helis)
            if h:
                seen["grow"][(h, birth, team)] = seen["grow"].get((h, birth, team), 0) + 1
        elif birth == 1 and not moved and spot and team != table_teams.get(spot, 0):
            seen["start"][(spot, team)] = seen["start"].get((spot, team), 0) + 1


def collect(entries, table_teams, table_allies=None, heliports=None, night=None, cleared=True):
    """Counts per mission from one log: {mission: {"turns": {turn: runs}, "grow": {(spot, turn, team): n},
    "start": {(spot, team): n}, "other": n}}. night: mission ids of night maps; cleared: read night runs won
    with no spawns as such."""
    out, run, table_allies, heliports, night = {}, None, table_allies or {}, heliports or {}, night or set()

    def finish():
        if run is not None and run["night"]:
            _night_finish(run, out[run["mission"]], table_teams, heliports, cleared)

    for e in entries:
        path, reply = _path(e), e.get("Response")
        if not isinstance(reply, dict):
            continue
        if path == "/Mission/startMission":
            finish()
            mid = _mission_id(e.get("Request"))
            if not mid:
                run = None
                continue
            run = {"mission": mid, "turn": 1, "map": {}, "night": mid in night, "known": set(), "births": {},
                   "first": {}, "enemy_moved": False, "enemy_phase": False, "blocked": []}
            seen = out.setdefault(mid, {"turns": {}, "enemy_turns": {}, "grow": {}, "start": {}, "allies": {}, "blocked": {}, "other": 0})
            seen["turns"][1] = seen["turns"].get(1, 0) + 1
            for s in _rows(reply.get("spot_act_info")):
                run["map"][int(s.get("spot_id") or 0)] = s
                spot, team = int(s.get("spot_id") or 0), int(s.get("enemy_team_id") or 0)
                if team and team != table_teams.get(spot, 0):
                    seen["start"][(spot, team)] = seen["start"].get((spot, team), 0) + 1
                if team:
                    run["known"].add(_int(s.get("enemy_instance_id")))
                    run["births"][_int(s.get("enemy_instance_id"))] = _int(s.get("enemy_birth_turn")) or 1
            req = e.get("Request") if isinstance(e.get("Request"), dict) else {}
            deployed = {(int(d.get("spot_id") or 0), int(d.get("ally_team_id") or 0))
                        for d in (req.get("mission_ally_spots") or []) + (req.get("ally_spots") or []) if isinstance(d, dict)}
            teams = {str(k): int(v.get("ally_team_id") or 0) for k, v in (reply.get("ally_instance_info") or {}).items()
                     if isinstance(v, dict)}
            for s in _rows(reply.get("spot_act_info")):
                for iid in s.get("ally_instance_ids") or []:
                    key = (int(s.get("spot_id") or 0), teams.get(str(iid), 0))
                    if key[1] and key[1] != table_allies.get(key[0], 0) and key not in deployed:
                        seen["allies"][key] = seen["allies"].get(key, 0) + 1
            if run["night"]:
                _night_seen(run, reply)
            continue
        if run is None:
            continue
        seen = out[run["mission"]]
        if path == "/Mission/startTurn":
            run["turn"] += 1
            run["enemy_phase"] = False
            seen["turns"][run["turn"]] = seen["turns"].get(run["turn"], 0) + 1
        if path == "/Mission/startEnemyTurn":
            seen["enemy_turns"][run["turn"]] = seen["enemy_turns"].get(run["turn"], 0) + 1
            run["enemy_phase"] = True
            # the map as the last reply before this turn left it (spawns come before the enemy moves)
            for sid in heliports.get(run["mission"], ()):
                s = run["map"].get(sid)
                if run["night"] or s is not None and (str(s.get("belong")) != "2" or _occupied(s)):
                    key = (sid, run["turn"])
                    seen["blocked"][key] = seen["blocked"].get(key, 0) + 1
                    if run["night"]:
                        run["blocked"].append(key)
        for g in _rows(reply.get("grow_enemy")):
            if path == "/Mission/startEnemyTurn":
                key = (int(g.get("spot_id") or 0), run["turn"], int(g.get("enemy_team_id") or 0))
                seen["grow"][key] = seen["grow"].get(key, 0) + 1
            else:
                seen["other"] += 1
        if run["night"]:
            _night_seen(run, reply)
            if path == "/Mission/startEnemyTurn":
                run["enemy_moved"] = True
        for s in _rows(reply.get("spot_act_info")):
            run["map"][int(s.get("spot_id") or 0)] = s
        # every live map reply carries both keys, empty until the map ends
        if path == "/Mission/abortMission" or reply.get("mission_win_result") or reply.get("mission_lose_result"):
            run["won_by_battle"] = bool(reply.get("mission_win_result")) and path.lower().endswith("battlefinish")
            finish()
            run = None
    finish()
    return out


def heliport_spots():
    """{mission: [heliport spot ids]} from the spot table."""
    out = {}
    for r in stc.table("spot"):
        if abs(int(r["type"] or 0)) in HELIPORTS:
            out.setdefault(int(r["mission_id"]), []).append(int(r["id"]))
    return out


def reread(entries, table_teams, table_allies, heliports, night, since="night"):
    """Counts to add to a log's import from before night maps were read (since "night"), or before won night
    runs were read as spawning nothing ("cleared"): its counts now minus those the old import added, maps with
    no change left out."""
    new = collect(entries, table_teams, table_allies, heliports, night)
    old = (collect(entries, table_teams, table_allies, heliports, set()) if since == "night"
           else collect(entries, table_teams, table_allies, heliports, night, cleared=False))
    return diff(new, old)


def diff(new, old):
    """collect() counts new minus old, maps with no change left out."""
    out = {}
    for mid in set(new) | set(old):
        a, b, d = new.get(mid, {}), old.get(mid, {}), {}
        for key in ("turns", "enemy_turns", "grow", "start", "allies", "blocked"):
            got = {k: a.get(key, {}).get(k, 0) - b.get(key, {}).get(k, 0) for k in set(a.get(key, {})) | set(b.get(key, {}))}
            d[key] = {k: n for k, n in got.items() if n}
        d["other"] = a.get("other", 0) - b.get("other", 0)
        if d["other"] or any(d[k] for k in d if k != "other"):
            out[mid] = d
    return out


def merge(data, counts):
    missions = data.setdefault("missions", {})
    for mid, seen in counts.items():
        m = missions.setdefault(str(mid), {"turns": {}, "grow": [], "start": [], "other": 0})
        for key, empty in (("turns", {}), ("grow", []), ("start", []), ("other", 0)):
            m.setdefault(key, empty)
        allies = {tuple(x[:2]): x[2] for x in m.get("allies", [])}
        for key, n in seen.get("allies", {}).items():
            allies[key] = allies.get(key, 0) + n
        if allies or "allies" in m:
            m["allies"] = [[*k, n] for k, n in sorted(allies.items()) if n]
        for turn, n in seen["turns"].items():
            m["turns"][str(turn)] = m["turns"].get(str(turn), 0) + n
        for turn, n in seen.get("enemy_turns", {}).items():
            et = m.setdefault("enemy_turns", {})
            et[str(turn)] = et.get(str(turn), 0) + n
        blocked = {tuple(x[:2]): x[2] for x in m.get("blocked", [])}
        for key, n in seen.get("blocked", {}).items():
            blocked[key] = blocked.get(key, 0) + n
        if blocked or "blocked" in m:
            m["blocked"] = [[*k, n] for k, n in sorted(blocked.items()) if n]
        grow = {tuple(x[:3]): x[3] for x in m["grow"]}
        for key, n in seen["grow"].items():
            grow[key] = grow.get(key, 0) + n
        m["grow"] = [[*k, n] for k, n in sorted(grow.items()) if n]
        start = {tuple(x[:2]): x[2] for x in m["start"]}
        for key, n in seen["start"].items():
            start[key] = start.get(key, 0) + n
        m["start"] = [[*k, n] for k, n in sorted(start.items()) if n]
        m["other"] += seen["other"]
    return data


def main():
    args, out, logs = sys.argv[1:], OUT, []
    while args:
        a = args.pop(0)
        if a == "--out":
            out = Path(args.pop(0))
        else:
            logs.append(a)
    if not logs:
        raise SystemExit(__doc__)
    data = json.loads(out.read_text("utf-8")) if out.exists() else {"logs": [], "missions": {}}
    table_teams = {int(r["id"]): int(r["enemy_team_id"] or 0) for r in stc.table("spot")}
    table_allies = {int(r["id"]): int(r["ally_team_id"] or 0) for r in stc.table("spot")}
    heliports, night = heliport_spots(), night_missions()
    night_read = data.setdefault("night_read", [])
    cleared_read = data.setdefault("cleared_read", [])
    for log in logs:
        digest = hashlib.sha256(Path(log).read_bytes()).hexdigest()
        if digest in night_read and digest not in cleared_read:
            changed = reread(read_log(log), table_teams, table_allies, heliports, night, since="cleared")
            merge(data, changed)
            cleared_read.append(digest)
            print(f"{log}: won night runs read again, {len(changed)} changed")
            continue
        if digest in night_read:
            print(f"{log}: already imported")
            continue
        if digest in data["logs"]:
            changed = reread(read_log(log), table_teams, table_allies, heliports, night)
            merge(data, changed)
            night_read.append(digest)
            cleared_read.append(digest)
            print(f"{log}: night maps read again, {len(changed)} changed")
            continue
        counts = collect(read_log(log), table_teams, table_allies, heliports, night)
        merge(data, counts)
        data["logs"].append(digest)
        night_read.append(digest)
        cleared_read.append(digest)
        print(f"{log}: {sum(s['turns'].get(1, 0) for s in counts.values())} runs on {len(counts)} maps")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1), "utf-8")
    for mid, m in sorted(data["missions"].items(), key=lambda kv: int(kv[0])):
        print(f"  map {mid}: {m['turns'].get('1', 0)} runs, {len(m.get('grow', []))} turn spawns, "
              f"{len(m.get('start', []))} start spawns, {len(m.get('allies', []))} starting allied forces, "
              f"{m.get('other', 0)} spawns from other causes")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
