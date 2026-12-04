"""New accounts: the launcher's Account choice, and the start of a new account.

Account (settings.json "account"), and which one of that kind ("own_file", "sample_account", "new_account",
"perfect_account"):
  own     your account file in player/ (gfserver/player.py): own_file, else the newest; the sample account when
          there is none
  sample  the sample account (data/player_template.json), with most things unlocked
  new     a new account (data/new_account.json, made by tools/make_new_account.py): the game asks for a name
          (Index/getUidEnMicaQueue "is_username_exist": false, then Index/setUserName) and runs the tutorial
          from the start (guide_info all 0). "new_account" numbers it: Start over moves to the next number,
          a new uid with its own save; earlier ones are kept.
  perfect the sample account's progress with one maxed copy of every unit and everything opened (gfserver/perfect.py)

A new account's times near its creation (reg_time, recover times, the seven-day sign-in start, ...) are moved to
when it is made: every number within a day of the recorded reg_time (BASE_KEY) in the sections below.
"""
import json
import time

from . import config

BASE_KEY = "_new_account_base"
SHIFTED = ("user_info", "user_record", "outhouse_establish_info", "commander_uniform_info", "item_with_user_info")
DAY = 86400


# Keyed by id ({"<id>": row}) once they hold anything; the live server sends them empty as [].
KEYED = ("equip_with_user_info", "skin_with_user_info", "fairy_with_user_info", "mission_key_with_user_info",
         "squad_with_user_info", "chip_with_user_info", "theater_with_user_info", "mission_guide_info",
         "vehicle_with_user_info", "vehicle_component_with_user_info")


def keyed(state):
    """Empty keyed sections as {}, so rows can be added by id."""
    for k in KEYED:
        if state.get(k) == []:
            state[k] = {}
    return state


NUMBER = {"sample": "sample_account", "new": "new_account", "perfect": "perfect_account"}   # settings key


def openid(mode, number, login_openid):
    """The account key a login maps to, or None for "own" (player file, else the login's own key).
    `number` picks one of several accounts of the kind; number 1 keeps the key earlier versions used."""
    n = int(number or 1)
    if mode == "sample":
        return f"sample:{login_openid}" + (f":{n}" if n > 1 else "")
    if mode == "new":
        return f"new:{n}"
    if mode == "perfect":
        return "perfect" + (f":{n}" if n > 1 else "")
    return None


def number_of(mode, key):
    """The account number in a login key of kind `mode`, or None when the key is another kind."""
    parts = key.split(":")
    if mode == "perfect" and parts[0] == "perfect" and len(parts) <= 2:
        return int(parts[1]) if len(parts) == 2 and parts[1].isdigit() else 1
    if mode == "new" and parts[0] == "new" and len(parts) == 2 and parts[1].isdigit():
        return int(parts[1])
    if mode == "sample" and parts[0] == "sample":
        return int(parts[2]) if len(parts) == 3 and parts[2].isdigit() else 1
    return None


def _summary(path):
    """Name and commander level of a save or player file; None when it can't be read."""
    try:
        ui = json.loads(path.read_bytes().decode("utf-8-sig", "replace")).get("user_info") or {}
        return {"name": str(ui.get("name") or ""), "level": int(ui.get("lv") or 0), "uid": str(ui.get("user_id") or "")}
    except (OSError, ValueError, AttributeError):
        return None


def listing(mode):
    """The accounts of a kind, for the launcher's switcher: [{"number" (or "file"), "name", "level"}], by number.
    Accounts made but never played (no save yet) show without a name or level."""
    index_path = config.SAVE_DIR / "accounts.json"
    try:
        index = json.loads(index_path.read_text("utf-8")) if index_path.exists() else {}
    except (OSError, ValueError):
        index = {}
    by_uid = index.get("by_uid") or {}
    if mode == "own":
        out = []
        files = sorted(config.PLAYER_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) \
            if config.PLAYER_DIR.exists() else []
        for f in files:
            info = _summary(f)
            if info is None:
                continue
            played = _summary(config.SAVE_DIR / f"{info['uid']}.json") if info["uid"].isdigit() else None
            out.append(dict(info, **(played or {}), file=f.name))
        return out
    seen = {}
    for key, uid in (index.get("by_openid") or {}).items():
        n = number_of(mode, key)
        if n is None or n in seen:
            continue
        info = _summary(config.SAVE_DIR / f"{int(uid)}.json") or {"name": "", "level": 0}
        info["name"] = info["name"] or (by_uid.get(str(uid)) or {}).get("name", "")
        seen[n] = dict(info, number=n, uid=str(uid))
    return [seen[n] for n in sorted(seen)]


def template(acct):
    return config.NEW_ACCOUNT_TEMPLATE if (acct or {}).get("template") == "new" else config.PLAYER_TEMPLATE


def fresh(state, now=None):
    """Move the template's creation-time numbers to now; a no-op for other templates."""
    base = state.pop(BASE_KEY, None)
    if not base:
        return state
    delta = int(now or time.time()) - int(base)

    def shift(o):
        if isinstance(o, dict):
            for k, v in o.items():
                o[k] = shift(v)
        elif isinstance(o, list):
            return [shift(x) for x in o]
        elif isinstance(o, (int, str)) and not isinstance(o, bool) and str(o).isdigit() and abs(int(o) - base) <= DAY:
            return type(o)(int(o) + delta)
        return o

    for key in SHIFTED:
        if key in state:
            state[key] = shift(state[key])
    return state
