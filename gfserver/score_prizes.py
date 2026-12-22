"""Score rewards (stc event_prize_level): rewards for reaching scores, the permanent ones by a ranking map's best score.

condition "<score>:<prize>;..." lists the levels in order; a level is claimed by its index from 0. value by type:
1 a mission (its best type5_score), 3 missions joined by "," (their bests added up), 2 an item (the count held;
388000 EventPT4 9026 matched the live reply).
  Index/getEventInfo -> [{"event_id", "num", "has_get_prize": "0,1,...", "ex_param": "{...}"}, ...]
      (RequestActivityEventPrize; ex_param is type 3's {"<mission>": best} of the missions with a score; recorded)
  Index/getEventPrize {"event_id", "prize_index"} -> {"package": <prize>} (RequestActivityGetPrize)
  Index/getEventAllPrize {"event_id"} -> <package of every level reached> (RequestActivityGetAllPrize)
Live claims are not in the account file: they come from the archived live reply (tools/live_archive.py), else none.
"""
import json
from functools import lru_cache

from . import archived, quests, squads, stc

MISSION, ITEM, MISSIONS = 1, 2, 3


@lru_cache(maxsize=1)
def _rows():
    return {int(r["id"]): r for r in stc.table("event_prize_level")}


def _levels(row):
    out = []
    for part in str(row.get("condition") or "").split(";"):
        score, _, prize = part.partition(":")
        if score.strip().isdigit() and prize.strip().isdigit():
            out.append((int(score), int(prize)))
    return out


def _claimed(state):
    """{event id: claimed level indexes}. A row with none saved yet takes its claims from the archived live
    Index/getEventInfo (every row the live reply lists, the permanent rankings among them)."""
    claimed = state.setdefault("event_prize_claimed", {})
    live = archived.read(state["user_info"].get("user_id", ""), "Index/getEventInfo")
    for r in live if isinstance(live, list) else []:
        if isinstance(r, dict) and str(r.get("event_id", "")) and str(r["event_id"]) not in claimed:
            claimed[str(r["event_id"])] = [int(i) for i in str(r.get("has_get_prize") or "").split(",") if i.strip().isdigit()]
    return claimed


def _bests(state, mids):
    best = {}
    for r in state.get("mission_with_user_info") or []:
        mid = str(r.get("mission_id"))
        if mid in mids and int(r.get("type5_score") or 0):
            best[mid] = max(best.get(mid, 0), int(r["type5_score"]))
    return best


def _progress(state, row):
    """(num, ex_param) of a row."""
    kind, ids = int(row["type"]), [x.strip() for x in str(row.get("value") or "").split(",") if x.strip()]
    if kind == ITEM:
        return sum(int(squads._item(state, i)["number"]) for i in ids[:1]), {}
    best = _bests(state, set(ids))
    return sum(best.values()), (best if kind == MISSIONS else {})


def _shown(row):
    """Permanent rows, and timed ones whose prize time hasn't ended (the client hides the others)."""
    return int(row.get("permanent_type") or 0) == 1 or not str(row.get("prize_end_time") or "").strip()


def event_info(state, body):
    out = []
    for eid, row in sorted(_rows().items()):
        if not _shown(row):
            continue
        num, ex = _progress(state, row)
        got = sorted(int(i) for i in _claimed(state).get(str(eid), []))
        out.append({"user_id": str(state["user_info"].get("user_id", "")), "event_id": str(eid), "num": str(num),
                    "has_get_prize": ",".join(map(str, got)), "ex_param": json.dumps(ex)})
    return out


def _grant(state, eid, indexes):
    """Claims the given levels that are reached and not yet claimed; returns the combined package (or None)."""
    row = _rows().get(int(eid or 0))
    if row is None:
        return None
    levels, (num, _) = _levels(row), _progress(state, row)
    got = _claimed(state).setdefault(str(eid), [])
    pkgs = []
    for i in indexes:
        if 0 <= i < len(levels) and levels[i][0] <= num and i not in got:
            got.append(i)
            pkgs.append(quests.grant(state, quests._reward(quests.prizes().get(levels[i][1], {}))))
    return _merge(pkgs) if pkgs else None


def _merge(pkgs):
    out = {}
    for p in pkgs:
        for k, v in p.items():
            if isinstance(v, list):
                out[k] = list(out.get(k) or []) + v
            elif k in quests.RES:
                out[k] = int(out.get(k) or 0) + int(v)
            elif v not in ("", None):
                out[k] = ",".join(x for x in (str(out.get(k) or ""), str(v)) if x)
    return out


def get_prize(state, body):
    body = body or {}
    pkg = _grant(state, body.get("event_id"), [int(body.get("prize_index") or 0)])
    return None if pkg is None else {"package": pkg}


def get_all_prizes(state, body):
    row = _rows().get(int((body or {}).get("event_id") or 0))
    if row is None:
        return None
    return _grant(state, row["id"], range(len(_levels(row)))) or {}
