"""Keep what maps did on the live server from your own packet logs, for the offline server to play back.

  python tools/import_maps.py <packet.log> [<packet.log> ...] [--out <file>]

Record with a packet logging tool (GF Alarm) while you start maps. Each start counts as one run;
playing turns records what each turn brought too. From every run this keeps:
  spawns         enemies that appeared at the start and on each enemy turn, and starting allied
                 forces (as tools/import_spawns.py)
  hidden markers the special spots the live server laid itself at the start and at each turn change
                 (gfserver/recordings.py)
  map versions   each version Mission/combinationInfo sent (Dual Randomness EX's layers)
  closing nodes  the node sets a turn's start closed with a scripted effect (Operation Snake Eater 10)
  skill casts    the fogged nodes a scanner's skill opened (Mirror Stage's Carrier Wave)
Only map, node, team and marker numbers are written, nothing about the account. Results add up in
map_recordings.json next to the server, and a log already imported is skipped (one imported before
night maps were read from night_enemy has those read again, as tools/import_spawns.py; one imported before
encrypted calls were decrypted has its runs read again). The server reads the file again when it changes. A mod's own spawn rules for a map win over these.
"""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
os.environ.setdefault("GF_SAVE_DIR", tempfile.mkdtemp())       # nothing here reads or writes saves
import import_spawns  # noqa: E402
import import_packet_log  # noqa: E402
from import_packet_log import _parse, read_log  # noqa: E402
from gfserver import config, recordings, stc  # noqa: E402


def _runs(entries, tables, table_hidden):
    table_teams, table_allies, heliports, night = tables
    return (import_spawns.collect(entries, table_teams, table_allies, heliports, night),
            recordings.collect_markers(entries, import_spawns._mission_id), recordings.collect_combinations(entries),
            recordings.collect_closures(entries, import_spawns._mission_id, table_hidden))


def _reread_decrypted(data, log, tables, table_hidden):
    """Swap what a log's import read with its encrypted calls left out for what it reads now they're decrypted.
    Returns how many maps changed."""
    raw, entries = _parse(log), read_log(log)
    if raw == entries:
        return 0
    new, old = _runs(entries, tables, table_hidden), _runs(raw, tables, table_hidden)
    changed = set()
    spawns = import_spawns.diff(new[0], old[0])
    fresh = {}
    import_spawns.merge({"missions": fresh}, spawns)
    for mid, entry in fresh.items():
        recordings.add(data["missions"].setdefault(mid, {}), entry)
        changed.add(str(mid))
    for mid in set(new[1]) | set(old[1]):
        before, after = old[1].get(mid, []), new[1].get(mid, [])
        if json.loads(json.dumps(before)) == json.loads(json.dumps(after)):
            continue
        m = data["missions"].setdefault(str(mid), {})
        kept = m.setdefault("marker_runs", [])
        for run in json.loads(json.dumps(before)):
            if run in kept:
                kept.remove(run)
        kept.extend(json.loads(json.dumps(after)))
        changed.add(str(mid))
    for key, n_new, n_old in (("combinations", new[2], old[2]), ("closures", {k: v[0] for k, v in new[3].items()},
                                                                  {k: v[0] for k, v in old[3].items()})):
        for mid in set(n_new) | set(n_old):
            a, b = n_new.get(mid, {}), n_old.get(mid, {})
            if a == b:
                continue
            got = data["missions"].setdefault(str(mid), {}).setdefault(key, {})
            for info in set(a) | set(b):
                got[info] = got.get(info, 0) + a.get(info, 0) - b.get(info, 0)
                if got[info] <= 0:
                    got.pop(info)
            changed.add(str(mid))
    for mid, (_, first) in new[3].items():
        m = data["missions"].setdefault(str(mid), {})
        m["closure_from"] = min(first, m.get("closure_from") or first)
    return len(changed)


def import_logs(logs, out=None, say=print):
    """Add the logs' runs to out (config.MAP_RECORDINGS); returns {mission: runs} for the new ones."""
    out = Path(out or config.MAP_RECORDINGS)
    logs = list(logs)
    import_packet_log.SIGN_LOGS[:] = logs        # a session begun in one of them opens another's encrypted calls
    data = json.loads(out.read_text("utf-8")) if out.exists() else {}
    data.setdefault("logs", [])
    data.setdefault("missions", {})
    table_teams = {int(r["id"]): int(r["enemy_team_id"] or 0) for r in stc.table("spot")}
    table_allies = {int(r["id"]): int(r["ally_team_id"] or 0) for r in stc.table("spot")}
    heliports, night = import_spawns.heliport_spots(), import_spawns.night_missions()
    got = {}
    night_read = data.setdefault("night_read", [])
    closures_read = data.setdefault("closures_read", [])
    cleared_read = data.setdefault("cleared_read", [])
    decrypted_read = data.setdefault("decrypted_read", [])
    arrivals_read = data.setdefault("arrivals_read", [])
    casts_read = data.setdefault("casts_read", [])
    table_hidden = frozenset(int(r["id"]) for r in stc.table("spot") if str(r.get("belong")) == recordings.CLOSED)
    for log in logs:
        digest = hashlib.sha256(Path(log).read_bytes()).hexdigest()
        if digest in data["logs"] and digest not in decrypted_read:     # imported before encrypted calls were read
            n = _reread_decrypted(data, log, (table_teams, table_allies, heliports, night), table_hidden)
            decrypted_read.append(digest)
            if n:
                say(f"{Path(log).name}: encrypted calls read again, {n} maps changed")
        if digest in data["logs"] and digest not in arrivals_read:     # imported before arrival triggers were kept
            found = recordings.collect_arrivals(read_log(log), import_spawns._mission_id)
            for mid, plans in found.items():
                recordings.add(data["missions"].setdefault(str(mid), {}), {"arrivals": plans})
            arrivals_read.append(digest)
            if found:
                say(f"{Path(log).name}: arrival triggers read again, {len(found)} maps")
        if digest in data["logs"] and digest not in casts_read:     # imported before skill casts were kept
            found = recordings.collect_casts(read_log(log), import_spawns._mission_id)
            for mid, casts in found.items():
                recordings.add(data["missions"].setdefault(str(mid), {}), {"casts": casts})
            casts_read.append(digest)
            if found:
                say(f"{Path(log).name}: skill casts read again, {len(found)} maps")
        if digest in data["logs"] and digest not in closures_read:     # imported before closures were kept
            found = recordings.collect_closures(read_log(log), import_spawns._mission_id, table_hidden)
            for mid, (sets, first) in found.items():
                recordings.add(data["missions"].setdefault(str(mid), {}), {"closures": sets, "closure_from": first})
            closures_read.append(digest)
            say(f"{Path(log).name}: closing nodes read again, {len(found)} maps")
        if digest in night_read and digest not in cleared_read:    # imported before won night runs were read
            fresh = {}
            import_spawns.merge({"missions": fresh}, import_spawns.reread(read_log(log), table_teams, table_allies,
                                                                            heliports, night, since="cleared"))
            for mid, entry in fresh.items():
                recordings.add(data["missions"].setdefault(mid, {}), entry)
            cleared_read.append(digest)
            say(f"{Path(log).name}: won night maps read again, {len(fresh)} changed")
            continue
        if digest in night_read:
            say(f"{Path(log).name}: already imported")
            continue
        if digest in data["logs"]:
            fresh = {}
            import_spawns.merge({"missions": fresh}, import_spawns.reread(read_log(log), table_teams, table_allies, heliports, night))
            for mid, entry in fresh.items():
                recordings.add(data["missions"].setdefault(mid, {}), entry)
            night_read.append(digest)
            cleared_read.append(digest)
            say(f"{Path(log).name}: night maps read again, {len(fresh)} changed")
            continue
        entries = read_log(log)
        spawns = import_spawns.collect(entries, table_teams, table_allies, heliports, night)
        fresh = {}
        import_spawns.merge({"missions": fresh}, spawns)
        for mid, runs in recordings.collect_markers(entries, import_spawns._mission_id).items():
            fresh.setdefault(str(mid), {"turns": {}, "grow": [], "start": [], "other": 0})["marker_runs"] = runs
        for mid, combos in recordings.collect_combinations(entries).items():
            fresh.setdefault(str(mid), {"turns": {}, "grow": [], "start": [], "other": 0})["combinations"] = combos
        for mid, (sets, first) in recordings.collect_closures(entries, import_spawns._mission_id, table_hidden).items():
            fresh.setdefault(str(mid), {"turns": {}, "grow": [], "start": [], "other": 0}).update(closures=sets, closure_from=first)
        for mid, plans in recordings.collect_arrivals(entries, import_spawns._mission_id).items():
            fresh.setdefault(str(mid), {"turns": {}, "grow": [], "start": [], "other": 0})["arrivals"] = plans
        for mid, casts in recordings.collect_casts(entries, import_spawns._mission_id).items():
            fresh.setdefault(str(mid), {"turns": {}, "grow": [], "start": [], "other": 0})["casts"] = casts
        closures_read.append(digest)
        arrivals_read.append(digest)
        casts_read.append(digest)
        for mid, entry in fresh.items():
            recordings.add(data["missions"].setdefault(mid, {}), entry)
            got[int(mid)] = got.get(int(mid), 0) + int((entry.get("turns") or {}).get("1") or 0)
        data["logs"].append(digest)
        night_read.append(digest)
        cleared_read.append(digest)
        decrypted_read.append(digest)
        say(f"{Path(log).name}: {sum(int((e.get('turns') or {}).get('1') or 0) for e in fresh.values())} "
            f"map starts on {len(fresh)} maps")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1), "utf-8")
    for mid in sorted(got):
        m = data["missions"][str(mid)]
        markers = {(x[0], x[1]) for r in m.get("marker_runs", []) for x in r["markers"]}
        say(f"  map {mid}: {m['turns'].get('1', 0)} starts kept, {len(m.get('grow', []))} turn spawns, "
            f"{len(m.get('start', []))} start spawns, {len(markers)} hidden markers")
    return got


def main():
    args, out, logs = sys.argv[1:], None, []
    while args:
        a = args.pop(0)
        if a == "--out":
            out = args.pop(0)
        else:
            logs.append(a)
    if not logs:
        raise SystemExit(__doc__)
    import_logs(logs, out)
    print(f"wrote {out or config.MAP_RECORDINGS}")


if __name__ == "__main__":
    main()
