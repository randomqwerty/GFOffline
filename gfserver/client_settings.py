"""The player's battle tools and keys. They change the game client, not its data, so they aren't mods and need no build.

The launcher edits settings.json; at startup the server writes the result to gf_client_options.txt in the game copy, and
client_patch/00_client_options.lua reads that when the game starts.
"""
import json
from pathlib import Path

from . import config

CLIENT_OPTIONS_FILE = "gf_client_options.txt"
TOOL_SWITCHES = ("damage_log", "damage_csv", "skill_overlay", "battle_log", "simulator", "mobile_armor", "old_target_order")
SERVER_SWITCHES = ("confirm_battles",       # read by the server as it runs (gfserver/battle_hold.py), not sent to the game
                   "theater_core")                                                 # gfserver/theater.py
RULE_SWITCHES = ("same_doll_repeat",)       # client_patch/formation_rules.lua: any number of copies of a doll in an echelon
LAUNCHER_SWITCHES = {"map_ids": False, "map_buildings": True, "map_chibis": True,     # the Map tab's switches
                     "check_updates": True}                                         # look for a new release at start
# The simulator's settings, written only while it is on: (lowest, highest). 0 for the enemy team or the seed means unset.
SIM_NUMBERS = {"sim_enemy_team": (0, 2**31 - 1), "sim_runs": (1, 1000), "sim_seed": (0, 2**31 - 1),
               "sim_limit_drone_seconds": (1, 86400), "sim_limit_other_seconds": (1, 86400)}
SIM_SWITCHES = ("sim_no_random",)
# Time limit switch -> its seconds. The client gets one line, switch=seconds, while the switch is on.
SIM_LIMITS = {"sim_limit_drone": "sim_limit_drone_seconds", "sim_limit_other": "sim_limit_other_seconds"}
LIMIT_SECONDS = 60      # until the player picks another
DEFAULTS = {"damage_log": False, "damage_csv": False, "skill_overlay": False, "battle_log": False, "simulator": False, "mobile_armor": False, "old_target_order": False,
            "confirm_battles": False, "same_doll_repeat": False, "theater_core": False,
            "sim_enemy_team": 0, "sim_runs": 1, "sim_seed": 0, "sim_no_random": False,
            "sim_limit_drone": False, "sim_limit_drone_seconds": LIMIT_SECONDS,
            "sim_limit_other": False, "sim_limit_other_seconds": LIMIT_SECONDS,
            "custom_keys": False, "keys": {}, "game_config": {}, "account": "own", "new_account": 1, "sample_account": 1, "perfect_account": 1, "own_file": "",
            "target_practice": "", "theater_event": 0, "theater_start": 0, "theater_construction": 3, "theater_assaults": "daily", "theater_ap_refill": 0, "skin_gachas": [], "skin_gachas_start": 0,
            "coalition_gachas": [], "coalition_gachas_start": 0,
            **LAUNCHER_SWITCHES}
ACCOUNTS = ("own", "sample", "new", "perfect")     # gfserver/new_account.py
# Reruns (the launcher's Events tab): theater_event, a theater season (stc theater_event id) run again from
# theater_start (client_patch/theater_rerun.lua moves its dates); skin_gachas, the dorm Gashapon pools on offer in place
# of the recorded ones (gfserver/gashapon.py); coalition_gachas, the Coalition capture areas open (gfserver/recruit.py).
# Each runs RERUN_DAYS from when it was picked.
RERUN_DAYS = 14
# theater_construction: the level every Theater construction shows (0-3, the game's highest), or -1 for the level
# built with the season's materials (gfserver/theater.py)
# theater_assaults: "daily", the season's assaults each day, unused ones lost; "full", never used up.
# theater_ap_refill: a time; assaults used before it are given back (the launcher's Refill button)
THEATER_ASSAULTS = ("daily", "full")
# target_practice: enemy team ids, "1,2,3"; when set, target practice lists them in place of the saved list
# (account.target_practice_list), which stays in the save untouched.

# Game rules the player may change: catchdata game_config_info values, read by the client (client_patch/game_config.lua
# answers Data.GetInt with them) and by the server (stc.catch). (name, label, lowest, highest)
GAME_CONFIG = (
    ("collect_target_num", "Target Practice: saved enemy teams", 1, 200),
    ("targettrain_battle_timelimit", "Target Practice: fight time limit (seconds)", 10, 86400),
    ("targettrain_logmail_num", "Target Practice: records kept", 1, 200),
    ("plan_mode_limit", "Planning mode: moves per plan", 1, 999),
    ("vehicle_preset_max", "Mobile Armor presets", 1, 50),
    ("simulate_sweeping_maxnum", "Combat simulation: sweeps at once", 1, 999),
    ("max_locked_mails", "Locked mails kept", 1, 5000),
    ("support_daily_limit", "Friend echelons: uses a day", 1, 999),
    ("dorm_visit_prize_limit", "Dorm likes that pay friendship points, a day", 0, 999),
    ("sangvis_team_cost", "Coalition echelon: highest total cost", 1, 999),     # read by Data.GetSangvisTeamBasicCost
)
GAME_CONFIG_NAMES = {name: (lo, hi) for name, _, lo, hi in GAME_CONFIG}

RENAMED = {"fight_log": "battle_log"}     # in settings.json files from before the rename
RETIRED = {"sim_vehicle", "sim_vehicle_name",      # the Mobile Armor is now chosen in the game
           "cheat_resources"}                      # replaced by the Mod Studio's account editor

# (action, what it does, group, default key). Actions of one group can't share a key. The default fight keys are in
# BattleUIController$$AddKeyboardEvent and KeyCodeUtil, the story's in AVGController$$AddKeyboardEvent.
KEY_ACTIONS = (
    ("skill1", "Manual skill 1", "Fights", "Alpha1"),
    ("skill2", "Manual skill 2", "Fights", "Alpha2"),
    ("skill3", "Manual skill 3", "Fights", "Alpha3"),
    ("skill4", "Manual skill 4", "Fights", "Alpha4"),
    ("skill5", "Manual skill 5", "Fights", "Alpha5"),
    ("pause", "Pause", "Fights", "Space"),
    ("pause2", "Pause (second key)", "Fights", "Escape"),
    ("auto", "Auto skill on / off", "Fights", "BackQuote"),
    ("vehicle", "Vehicle forward (hold)", "Fights", "F"),
    ("withdraw", "Withdraw unit", "Fights", "E"),
    ("restart", "Restart fight", "Fights", "R"),
    ("story_next", "Next line", "Story scenes", "Space"),
    ("story_next2", "Next line (second key)", "Story scenes", "Return"),
    ("menu_setup", "Set up menu keys (in the game)", "Menus", "F8"),      # client_patch/menu_keys.lua
)
MENU_SETUP_REFUSED = ("Escape",)      # some screens read it straight from Input to go back

# Unity KeyCode name -> what the screen shows
KEY_LABELS = {**{chr(c): chr(c) for c in range(ord("A"), ord("Z") + 1)},
              **{f"Alpha{n}": str(n) for n in range(10)}, **{f"Keypad{n}": f"Num {n}" for n in range(10)},
              **{f"F{n}": f"F{n}" for n in range(1, 13)},
              "Space": "SPACE", "Escape": "ESC", "Return": "ENTER", "KeypadEnter": "Num Enter", "Tab": "TAB", "Backspace": "BKSP",
              "BackQuote": "`", "Minus": "-", "Equals": "=", "LeftBracket": "[", "RightBracket": "]", "Backslash": "\\",
              "Semicolon": ";", "Quote": "'", "Comma": ",", "Period": ".", "Slash": "/",
              "UpArrow": "Up", "DownArrow": "Down", "LeftArrow": "Left", "RightArrow": "Right",
              "LeftShift": "L Shift", "RightShift": "R Shift", "LeftControl": "L Ctrl", "RightControl": "R Ctrl",
              "LeftAlt": "L Alt", "RightAlt": "R Alt", "Insert": "INS", "Delete": "DEL", "Home": "HOME", "End": "END",
              "PageUp": "PgUp", "PageDown": "PgDn"}


class SettingsError(ValueError):
    pass


def check_keys(keys):
    """Raises SettingsError on an unknown action or key, or two actions of a group on one key (defaults count)."""
    defaults = {a: (group, key) for a, _, group, key in KEY_ACTIONS}
    labels = {a: label for a, label, _, _ in KEY_ACTIONS}
    used = {}
    for action in keys:
        if action not in defaults:
            raise SettingsError(f"unknown action {action!r}")
    for action, (group, key) in defaults.items():
        key = keys.get(action) or key
        if key not in KEY_LABELS:
            raise SettingsError(f"unknown key {key!r} for {labels[action]}")
        if action == "menu_setup" and key in MENU_SETUP_REFUSED:
            raise SettingsError(f"{KEY_LABELS[key]} can't open menu key setup")
        if (group, key) in used:
            raise SettingsError(f"{KEY_LABELS[key]} is set for both {labels[used[group, key]]} and {labels[action]}")
        used[group, key] = action


def clean(settings):
    """The settings checked and complete, with keys left at their default dropped. Raises SettingsError."""
    out = {**DEFAULTS, "keys": {}}
    defaults = {a: key for a, _, _, key in KEY_ACTIONS}
    for k, v in settings.items():
        k = RENAMED.get(k, k)
        if k in RETIRED:
            continue
        if k == "keys":
            out[k] = {a: key for a, key in (v or {}).items() if key != defaults.get(a)}
        elif k in TOOL_SWITCHES or k in RULE_SWITCHES or k in SERVER_SWITCHES or k in SIM_SWITCHES or k in SIM_LIMITS or k in LAUNCHER_SWITCHES or k == "custom_keys":
            out[k] = bool(v)
        elif k == "game_config":
            out[k] = {}
            for name, value in (v or {}).items():
                if name not in GAME_CONFIG_NAMES:
                    raise SettingsError(f"unknown game rule {name!r}")
                if value in (None, ""):
                    continue
                lo, hi = GAME_CONFIG_NAMES[name]
                try:
                    n = int(value)
                except (TypeError, ValueError):
                    raise SettingsError(f"{name} must be a whole number, not {value!r}")
                if not lo <= n <= hi:
                    raise SettingsError(f"{name} must be from {lo} to {hi}")
                out[k][name] = n
        elif k == "target_practice":
            ids = [x.strip() for x in str(v or "").replace(";", ",").replace(" ", ",").split(",") if x.strip()]
            bad = [x for x in ids if not x.isdigit()]
            if bad:
                raise SettingsError(f"target practice: {bad[0]!r} is not an enemy team id")
            out[k] = ",".join(dict.fromkeys(ids))
        elif k == "account":
            if v not in ACCOUNTS:
                raise SettingsError(f"account must be one of {', '.join(ACCOUNTS)}, not {v!r}")
            out[k] = v
        elif k in ("new_account", "sample_account", "perfect_account"):
            try:
                out[k] = max(1, int(v or 1))
            except (TypeError, ValueError):
                raise SettingsError(f"{k} must be a whole number, not {v!r}")
        elif k == "theater_assaults":
            if v not in THEATER_ASSAULTS:
                raise SettingsError(f"theater_assaults must be one of {', '.join(THEATER_ASSAULTS)}, not {v!r}")
            out[k] = v
        elif k in ("theater_event", "theater_start", "theater_ap_refill", "skin_gachas_start", "coalition_gachas_start"):
            try:
                out[k] = max(0, int(v or 0))
            except (TypeError, ValueError):
                raise SettingsError(f"{k} must be a whole number, not {v!r}")
        elif k == "theater_construction":
            try:
                out[k] = max(-1, min(3, int(v)))
            except (TypeError, ValueError):
                raise SettingsError(f"{k} must be a whole number, not {v!r}")
        elif k in ("skin_gachas", "coalition_gachas"):
            try:
                out[k] = sorted({int(x) for x in (v or [])})
            except (TypeError, ValueError):
                raise SettingsError(f"{k} must be a list of ids, not {v!r}")
        elif k == "own_file":
            v = str(v or "").strip()
            if v and (v != Path(v).name or not v.endswith(".json")):
                raise SettingsError(f"own_file must be the name of a .json file in player/, not {v!r}")
            out[k] = v
        elif k in SIM_NUMBERS:
            lo, hi = SIM_NUMBERS[k]
            try:
                n = int(v or 0)
            except (TypeError, ValueError):
                raise SettingsError(f"{k} must be a whole number, not {v!r}")
            if n and not lo <= n <= hi:
                raise SettingsError(f"{k} must be from {lo} to {hi}")
            out[k] = n
        else:
            raise SettingsError(f"unknown setting {k!r}")
    out["sim_runs"] = out["sim_runs"] or 1
    for seconds in SIM_LIMITS.values():
        out[seconds] = out[seconds] or LIMIT_SECONDS
    check_keys(out["keys"])
    return out


def load(path=None):
    """What's saved, or the defaults when nothing is. Raises SettingsError on a damaged file."""
    f = Path(path or config.SETTINGS_FILE)
    if not f.is_file():
        return clean({})
    try:
        return clean(json.loads(f.read_text("utf-8")))
    except ValueError as e:     # also SettingsError
        raise SettingsError(f"{f.name}: {e}")


def save(settings, path=None):
    """Check and write the settings. Nothing is written when they're refused."""
    good = clean(settings)
    f = Path(path or config.SETTINGS_FILE)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(good, ensure_ascii=False, indent=1) + "\n", "utf-8")
    config.replace_file(tmp, f)
    return good


def options_text(settings):
    """The file the client reads."""
    lines = [f"{k}=1" for k in TOOL_SWITCHES + RULE_SWITCHES if settings.get(k)]
    if settings.get("simulator"):
        lines += [f"{k}={settings[k]}" for k in SIM_NUMBERS if settings.get(k) and k not in SIM_LIMITS.values()]
        lines += [f"{k}=1" for k in SIM_SWITCHES if settings.get(k)]
        lines += [f"{k}={settings[seconds]}" for k, seconds in SIM_LIMITS.items() if settings.get(k)]
    lines += [f"config.{name}={value}" for name, value in sorted((settings.get("game_config") or {}).items())]
    if settings.get("theater_event") and settings.get("theater_start"):
        lines += [f"theater.event={settings['theater_event']}", f"theater.start={settings['theater_start']}"]
    if settings.get("custom_keys"):
        for action, key in sorted((settings.get("keys") or {}).items()):
            lines += [f"key.{action}={key}", f"label.{action}={KEY_LABELS[key]}"]
    return "".join(line + "\n" for line in lines)


# Menu keys (client_patch/menu_keys.lua): keys that click a spot on a screen outside fights, set in the game and kept
# in the game copy, screen,key,x,y a line. screen is the game's screen name (CommonSceneManagerController.currentSceneName); x and y run
# from 0 to 1 across the window from its bottom left. A line MENU_LABELS_OFF hides the key labels the game draws.
MENU_KEYS_FILE = "gf_menu_keys.txt"
MENU_LABELS_OFF = "labels=off"
MENU_RESERVED = ("Escape",)                 # and the setup key
SCREEN_NAMES = {"Home": "Home screen", "Deployment": "Map", "MissionSelection": "Combat (mission list)",
                "Formation": "Echelons", "Factory": "Factory", "Research": "Research", "Dorm": "Dorm", "Mall": "Shop",
                "Squad": "HOC", "Theater": "Theater", "Repair": "Repair", "Login": "Login"}


def screen_name(scene):
    return SCREEN_NAMES.get(scene, scene)


def read_menu_keys(game_dir=None):
    """The menu keys saved in the game copy: [{"screen", "key", "x", "y"}], lines the game wouldn't read left out."""
    f = Path(game_dir or config.GAME_DIR) / MENU_KEYS_FILE
    if not f.is_file():
        return []
    out = []
    for line in f.read_text("utf-8", "replace").splitlines():
        parts = line.strip().split(",")
        if len(parts) != 4 or parts[0] == "*" or parts[1] not in KEY_LABELS or parts[1] in MENU_RESERVED:    # * was every screen
            continue
        try:
            x, y = float(parts[2]), float(parts[3])
        except ValueError:
            continue
        if parts[0] and 0 <= x <= 1 and 0 <= y <= 1:
            out.append({"screen": parts[0], "key": parts[1], "x": x, "y": y})
    return out


def read_menu_labels(game_dir=None):
    """Whether the game shows the menu keys' labels (on unless the file says off)."""
    f = Path(game_dir or config.GAME_DIR) / MENU_KEYS_FILE
    return not (f.is_file() and MENU_LABELS_OFF in (line.strip() for line in f.read_text("utf-8", "replace").splitlines()))


def write_menu_keys(binds, game_dir=None, labels=None):
    """Write the menu keys into the game copy (never a Steam install), with labels shown or not (None: as they were).
    Returns the file, or None when not written."""
    game = Path(game_dir or config.GAME_DIR)
    if not game.is_dir() or "steamapps" in str(game.resolve()).lower():
        return None
    if labels is None:
        labels = read_menu_labels(game)
    f = game / MENU_KEYS_FILE
    f.write_text("".join(f"{b['screen']},{b['key']},{b['x']:.4f},{b['y']:.4f}\n" for b in binds) + ("" if labels else MENU_LABELS_OFF + "\n"), "utf-8")
    return f


def upgrades_text():
    """The mod-made Neural Upgrades (upgrades.plain_upgrades), for client_patch/mod_upgrade_art.lua."""
    from . import upgrades
    try:
        ids, codes = upgrades.plain_upgrades(), upgrades.plain_codes()
    except (OSError, ValueError, KeyError):
        return ""
    if not ids:
        return ""
    return f"plain_upgrades={','.join(map(str, ids))}\nplain_codes={','.join(codes)}\n"


def mods_text():
    """The mods in the game data now (none when they are off), for patches that belong to one (collab_events)."""
    from . import mods
    m = mods.manifest()
    names = [x["name"] for x in (m or {}).get("mods") or []]
    return f"mods={','.join(names)}\n" if names else ""


def sync(game_dir=None, settings=None):
    """Write the options file into the game copy, for the next time the game starts. Returns its path when written.
    The Steam install is never written to, and nothing is written when the file is already right."""
    game = Path(game_dir or config.GAME_DIR)
    target = game / CLIENT_OPTIONS_FILE
    if not game.is_dir() or "steamapps" in str(game.resolve()).lower():
        return None
    text = options_text(clean(settings) if settings is not None else load()) + upgrades_text() + mods_text()
    if (target.read_text("utf-8") if target.is_file() else "") == text:
        return None
    target.write_text(text, "utf-8")
    return target
