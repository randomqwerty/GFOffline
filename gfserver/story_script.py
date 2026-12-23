"""Story scenes as the game's story script (avgtxt/<file>.txt): written for scenes made in Mod Studio, and read from
and written back to the game's own story files when a mod changes them.

A scene (mods/<mod>/scenes/<key>.json) is {"title", "plays": [{"map": <mission id>, "when": "start" | "end" | "fail"}],
"lines": [line, ...]}. A line:
  stage      [{"code": AVGPicPrefabs code, "face": n, "marks": [mark, ...]}, ...] left to right
  speaking   index in stage, or -1 (nobody on stage speaks)
  name       shown speaker name ("" = narration)
  radio, shake   the speaker in the radio (call) box; the speaker's picture shakes (true, or a strength)
  background profiles.txt name or null (keep); music: BGM file name, "" = silence, null = keep; sound: AVG.acb cue or ""
  effects    [effect, ...] (EFFECTS, plus TEXT_EFFECTS written after the text)
  text       [{"t": str, "b", "i", "color": "#rrggbb(aa)", "size": SIZES key or number} | {"br": 1} | {"pause": 1}
              | {"raw": "<tag>"} (a tag of the game's kept as it is)]
  choices    [str, ...] answers the player picks from, choice_style "c" (buttons), "t" (labels) or "r" (a quiz, with
             correct = the right answer's number); branch: shown only after answer n of the last choice (null = always)
Effects and marks are {"id": key, "value": ...} (or just the key); "other" with "tag" holds any tag not listed.
Values: text, or for "params" kinds {"pairs": [[name, value], ...], "end": bool}, for "nested" {"pairs": [...]}.
A line read from a game file also has "raw": its original {"chars", "cues", "text", "sep"}; a part whose fields
are unchanged is written back exactly as it was (some of the game's lines use a full-width ：). A line the game wrote without "||" is {"locked": text} and kept.

A script line is "<characters>||<stage cues>:<text>" (AVGController.DecodeLine):
  characters  "Code(face)<Speaker>name</Speaker><marks>;Code(face)<marks>": the one with <Speaker> is lit;
              "()" = nobody shown
  cues        <BIN>n</BIN> background (line n of avgtxt/profiles.txt, from 0), <BGM>file</BGM> music
              (BGM_Empty = silence), <SE1>cue</SE1> a sound of AVG.acb, then effect tags
  text        Unity rich text; "+" starts a new text box (a click) with the same settings (AVGController.
              InitDialogueContent splits on it), "//n" breaks the line within a box; <c>, <t>, <r> start the
              player's choices
A pause ({"pause": 1}) is written as "+", a line break ({"br": 1}) as "//n".
Labels and descriptions come from the game's own use of each tag, not from its code.
"""
import re

# key: (tag, label, kind, group, what it does). kind: "" no value, "opt" an optional value, "timing" optional
# "a,b" timing, "seconds", "number", "text", "sound" (an AVG.acb cue), "params" (%%name=value%%),
# "nested" (<name>value</name> inside), "pair" (always written <tag></tag>)
EFFECTS = {
    "fade_in_black": ("黑屏1", "Fade in from black", "timing", "Screen", "The screen starts black and fades in. Opens most scenes."),
    "through_black": ("黑屏2", "Fade through black", "timing", "Screen", "A short fade to black and back, for a change of place or time."),
    "black": ("黑屏", "Black screen", "timing", "Screen", "Written once by the game; looks like the black fades."),
    "fade_in_white": ("白屏1", "Fade in from white", "timing", "Screen", "The screen starts white and fades in."),
    "through_white": ("白屏2", "Fade through white", "timing", "Screen", "A fade through white, as for an explosion or a bright light."),
    "white3": ("白屏3", "White fade 3", "timing", "Screen", "A white fade the game has but its stories don't use."),
    "white4": ("白屏4", "White fade 4", "timing", "Screen", "A white fade the game has but its stories don't use."),
    "white_flash": ("白屏闪光", "Bright flash", "", "Screen", "A quick bright flash, as for stage lights coming on."),
    "dots_in": ("黑点1", "Dot transition in", "timing", "Screen", "The screen closes with the game's dotted black transition."),
    "dots_out": ("黑点2", "Dot transition out", "timing", "Screen", "The dotted black transition opens onto the picture."),
    "bg_slow": ("BIN_SlowIn", "Background fades in slowly", "", "Screen", "The new background comes in slowly."),
    "wake": ("睁眼", "Opening eyes", "", "Screen", "The picture opens like eyes waking up."),
    "wake2": ("睁眼2", "Opening eyes 2", "", "Screen", "Another version of opening eyes."),
    "memory": ("回忆", "Flashback", "", "Screen", "A faded memory look over the picture, until removed."),
    "night": ("Night", "Night", "", "Screen", "A dark blue night tint over the background, until removed."),
    "night_small": ("night", "Night (small n)", "", "Screen", "Written once in lower case by the game; may do nothing."),
    "tint_off": ("关闭蒙版", "Remove the tint", "opt", "Screen", "Ends a flashback or night look."),
    "scratch": ("刮花", "Scratched picture", "", "Screen", "Scratches and noise, like a bad video feed."),
    "stretch": ("拉伸", "Stretch", "", "Screen", "The picture stretches suddenly, as for a lunge."),
    "sparks": ("火花", "Sparks", "opt", "Screen", "Sparks fly over the picture until stopped."),
    "sparks_off": ("关闭火花", "Stop sparks", "", "Screen", "Ends the sparks."),
    "sparks_off2": ("火花关闭", "Stop sparks (other spelling)", "", "Screen", "Another spelling the game uses to end sparks."),
    "effect": ("common_effect", "Animated effect", "params", "Screen", "One of the game's effect animations: rain, snow, fire, video noise and more."),
    "effect_clear": ("common_effect_clear", "Clear an animated effect", "params", "Screen", "Ends an animated effect started earlier."),
    "close_effects": ("CloseOldEffect", "Clear earlier effects", "", "Screen", "Ends effects left from earlier lines."),
    "montage": ("闪屏", "Picture montage", "nested", "Screen", "Flashes quickly through story pictures or characters."),
    "pan": ("平移", "Pan", "", "Camera", "The view slides across the background."),
    "run": ("快跑", "Running", "", "Camera", "The view bobs as if running."),
    "gunfire": ("开火", "Gunfire flashes", "", "Camera", "Muzzle flashes over the picture."),
    "shake": ("震屏", "Screen shake", "opt", "Camera", "The whole picture shakes once."),
    "shake1": ("震屏1", "Screen shake 1", "", "Camera", "Written once by the game; a shake."),
    "shake_strong": ("震屏3", "Strong screen shake", "", "Camera", "A longer, harder shake."),
    "shake_custom": ("controll_shake", "Custom shake", "params", "Camera", "A shake with its own kind, length, delay and strength."),
    "zoom": ("bg_move", "Zoom the background", "params", "Camera", "Zooms to a point of the background (0.5, 0.5 = the middle), at once or over some seconds."),
    "pictures_shake": ("立绘振动", "Characters shake", "", "Characters", "The characters' pictures shake."),
    "pictures_shake2": ("立绘震动", "Characters shake (other spelling)", "", "Characters", "Another spelling the game uses."),
    "speaker_shake": ("Shake", "Speaker shakes", "opt", "Characters", "The speaker's picture shakes; the value is the strength."),
    "all_dark": ("同时置暗", "Darken everyone", "", "Characters", "Every character on stage is shown darker (nobody is lit)."),
    "pictures_late": ("立绘延迟", "Characters appear late", "", "Characters", "The characters show up a moment after the line starts."),
    "pictures_fade": ("GradientShow", "Characters fade in", "number", "Characters", "The pictures fade in over this many seconds."),
    "move": ("Position", "Move the speaker's picture", "text", "Characters", "Across, up in pixels, e.g. 0,100."),
    "radio_box": ("通讯框", "Radio box", "", "Text box", "The text shows in the radio (call) box."),
    "frame": ("边框", "Text box style", "number", "Text box", "The text box's frame; the game uses 2."),
    "narrator": ("narrator", "Narrator box", "", "Text box", "The text shows in the narrator's box."),
    "hide_box": ("hide_dialogue", "Hide the text box", "", "Text box", "No text box on this line (for choices, password boxes and the like)."),
    "name_cue": ("Speaker", "Speaker name", "text", "Text box", "A name shown for the line, written among the effects."),
    "tips": ("tips", "Hint", "text", "Choices", "A hint shown with the choices."),
    "choice_look": ("branchstyle", "Choice look", "text", "Choices", "Shows the choices as labels."),
    "choice_mark": ("t", "Label choices start", "pair", "Choices", "Marks a line that starts label choices."),
    "wait_text": ("CGDelay", "Wait before the text", "seconds", "Timing", "Seconds before the text appears (the picture shows first)."),
    "wait": ("Delay", "Wait", "opt", "Timing", "Waits before the line goes on (seconds)."),
    "wait_typo": ("Dealy", "Wait (misspelt)", "opt", "Timing", "Written this way once by the game; probably does nothing."),
    "sound_more": ("SE1", "Another sound", "sound", "Sound", "Another sound at the same time, e.g. stopping a loop."),
    "sound2": ("SE2", "Sound, second channel", "sound", "Sound", "A sound under the others, e.g. gunfire in the distance."),
    "sound3": ("SE3", "Sound, third channel", "sound", "Sound", "A third sound at the same time."),
    "sound_old": ("SE", "Sound (old tag)", "sound", "Sound", "An older way the game wrote a sound."),
    "credits": ("名单", "Credits roll", "", "Special", "Rolls the credits."),
    "credits2": ("名单2", "Credits or video", "text", "Special", "Plays one of the game's credits rolls or videos."),
    "seagulls": ("打海猫2", "Chapter 0 animation", "", "Special", "A one-off animation from chapter 0-4."),
    "password": ("InputBox", "Password box", "params", "Special", "Asks the player for a password before going on."),
    "shooting": ("ShootPanel", "Shooting scene", "params", "Special", "A one-off shooting scene with a Live2D character."),
}
TEXT_EFFECTS = {        # written after the line's text
    "snow": ("下雪", "Snow", "pair", "Screen", "Snow falls."),
    "flames_out": ("火焰销毁", "Fire goes out", "pair", "Screen", "Ends a fire effect."),
}
MARKS = {               # a character's own marks
    "move": ("Position", "Moved", "text", "Across, up in pixels, e.g. 0,100."),
    "move_small": ("position", "Moved (small p)", "text", "Written once in lower case by the game."),
    "scale": ("Scale", "Size", "number", "1 is normal, 1.3 a third bigger."),
    "dark": ("同时置暗", "Darker", "", "Shown darker even when speaking."),
    "lit": ("同时点亮", "Lit", "", "Shown lit even when not speaking."),
    "lit2": ("同时置亮", "Lit (other spelling)", "", "Shown lit even when not speaking."),
    "grey": ("Grey", "Grey", "", "Shown in grey."),
    "radio": ("通讯框", "In the radio box", "", "Shown in the radio (call) box."),
    "shake": ("Shake", "Shakes", "opt", "The picture shakes; the value is the strength."),
    "fade_in": ("GradientShow", "Fades in", "number", "Fades in over this many seconds."),
    "fade_out": ("GradientHide", "Fades out", "number", "Fades out over this many seconds."),
}
PARAMS = {              # labels for params of params / nested effects
    "type_id": "Kind", "duration": "Seconds", "delay": "Delay (seconds)", "range": "Strength", "pivot_x": "Point across (0-1)",
    "pivot_y": "Point up (0-1)", "scale": "Zoom", "code": "Effect", "wait": "Wait (seconds)", "rate": "Speed",
    "Pic": "Characters", "CG": "Story pictures", "password": "Password", "errormsg": "Wrong-answer messages", "bgnum": "Background",
}
PARAM_DEFAULTS = {
    "shake_custom": [["type_id", "2"], ["duration", "1"], ["delay", "0.1"], ["range", "8"]],
    "zoom": [["pivot_x", "0.5"], ["pivot_y", "0.5"], ["scale", "1.2"], ["duration", "1"]],
    "effect": [["code", "CJ_rain"]], "effect_clear": [["code", "CJ_rain"]],
    "montage": [["duration", "5"], ["rate", "10"], ["CG", ""]],
    "password": [["code", "UGUIPrefabs/AVG/InputBox"], ["password", "0000"], ["errormsg", ""]],
}
USUAL_VALUE = {"frame": "2", "wait_text": "1", "pictures_fade": "1", "fade_in": "1", "fade_out": "1", "scale": "1"}   # for tags left empty
CHOICES = {"c": "Buttons", "t": "Labels", "r": "Quiz"}
SIZES = {"small": 30, "big": 55, "huge": 65}          # the game's own story text uses 25-65
STOP_LOOP = "Stop_AVG_loop"          # the sound cue that stops a looping sound
SILENCE = "BGM_Empty"
WHEN = ("start", "end", "fail")
COLOR = re.compile(r"#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})")
CODE_BAD = re.compile(r"[()<>|;:\r\n]")
NAME_BAD = re.compile(r"[<>|;:\r\n]")
VALUE_BAD = re.compile(r"[<>:|\r\n]")
TAG_OK = re.compile(r"[^<>/:|\r\n]+")
SLOT = re.compile(r"^\s*([^()<>]*)\((\d*)\)(.*)$", re.S)
SPEAKER = re.compile(r"<Speaker>(.*?)</Speaker>", re.I | re.S)
OPEN = re.compile(r"<([^<>/]+)>")
PAIR = re.compile(r"<([^<>/]+)>(.*?)</\1>", re.S)
RICH = re.compile(r"<(/?)([A-Za-z]+)(?:=([^<>]*))?>")
CHOICE = re.compile(r"<([ctr])>")


class SceneError(ValueError):
    pass


def file_stem(mod_dir_name, key):
    """The scene's story file name (without .txt): <mod folder>-<key>, lower case."""
    return f"{mod_dir_name}-{key}".lower()


def _plain(s):
    """User text made safe for the script: no tags, no line breaks or ':' splits of its own."""
    s = str(s or "").replace("\r", "")
    return s.replace("<", "＜").replace(">", "＞").replace("+", "＋").replace("\n", "//n")


def _value(v):
    return VALUE_BAD.sub("", str(v))


# ---------------------------------------------------------------------------- tags

def _elements(s):
    """[(tag, value or None, raw)] of a run of tags; stray text is (None, None, raw)."""
    out, i = [], 0
    while i < len(s):
        m = OPEN.match(s, i)
        if not m:
            j = s.find("<", i + 1)
            j = len(s) if j < 0 else j
            out.append((None, None, s[i:j]))
            i = j
            continue
        tag, close = m.group(1), f"</{m.group(1)}>"
        k = s.find(close, m.end())
        nxt = OPEN.search(s, m.end())
        if k >= 0 and (not nxt or nxt.group(1) != tag or nxt.start() >= k):
            out.append((tag, s[m.end():k], s[i:k + len(close)]))
            i = k + len(close)
        else:
            out.append((tag, None, m.group(0)))
            i = m.end()
    return out


def _parse_value(kind, v):
    if v is None:
        return None
    if kind == "params" and v.startswith("%%"):
        body, end = v[2:], v.endswith("%%") and len(v) > 2
        body = body[:-2] if end else body
        pairs = [p.split("=", 1) if "=" in p else [p, ""] for p in body.split("%%")] if body else []
        return {"pairs": pairs, "end": end}
    if kind == "nested":
        pairs = [[m.group(1), m.group(2)] for m in PAIR.finditer(v)]
        if "".join(f"<{a}>{b}</{a}>" for a, b in pairs) == v:
            return {"pairs": pairs}
    return v


def _write_value(v):
    if isinstance(v, dict):
        pairs = [(_value(a), _value(b)) for a, b in v.get("pairs") or [] if str(a)]
        if "end" in v:
            return "%%" + "%%".join(f"{a}={b}" for a, b in pairs) + ("%%" if v.get("end") else "")
        return "".join(f"<{a}>{b}</{a}>" for a, b in pairs)
    return None if v is None else _value(v)


def _from_tag(tag, v, table):
    """A tag as an effect or mark: {"id", "value"} from table, else "other"."""
    for key, spec in table.items():
        if spec[0] == tag:
            kind = spec[2]
            if kind == "" and v is not None:
                break
            val = _parse_value(kind, v)
            if kind == "pair" and v != "":
                break
            return {"id": key} if val is None or kind == "pair" else {"id": key, "value": val}
    return {"id": "other", "tag": tag, "value": v}


def _to_tag(e, table):
    """An effect or mark as its tag ("" if unknown)."""
    if isinstance(e, str):
        e = {"id": e}
    if not isinstance(e, dict):
        return ""
    if e.get("id") == "other":
        tag, kind = str(e.get("tag") or ""), "opt"
        if not tag:                 # stray text among the tags, kept as it was
            return VALUE_BAD.sub("", str(e.get("value") or "")) if "<" not in str(e.get("value") or "") else ""
        if not TAG_OK.fullmatch(tag):
            return ""
    elif e.get("id") in table:
        tag, kind = table[e["id"]][0], table[e["id"]][2]
    else:
        return ""
    v = _write_value(e.get("value"))
    if kind == "pair":
        return f"<{tag}></{tag}>"
    if kind in ("number", "text", "seconds") and (v is None or v == ""):
        # never left open: the game's parser takes an unclosed <边框> and the like up to a later closer
        v = USUAL_VALUE.get(e.get("id"))
        if v is None:
            return ""
    if kind == "" or v is None or (v == "" and kind != "opt"):
        return f"<{tag}>"
    return f"<{tag}>{v}</{tag}>"


# ---------------------------------------------------------------------------- writing

def _merge(runs):
    out = []
    for r in runs or []:
        if not isinstance(r, dict):
            continue
        if "t" in r and not r.get("t"):
            continue
        fmt = lambda x: (_size(x.get("size")), str(x.get("color") or "").upper())      # bold/italic aren't written
        if "t" in r and out and "t" in out[-1] and fmt(out[-1]) == fmt(r):
            out[-1] = dict(out[-1], t=out[-1]["t"] + r["t"])
        else:
            out.append(r)
    return out


def _size(v):
    if v in SIZES:
        return SIZES[v]
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 300 else None


def text_of(runs):
    """[[script text], ...]: one per click (a pause starts the next). The game's typewriter (AVGController.
    CheckContainsRichText) handles one formatted stretch per step: it wraps each letter between the first opening
    tag and its closer in all the step's tags. So only the first formatted stretch of a step keeps its colour and size
    (colour outside, size inside, as the game writes them); later ones are written plain. A line break ("//n")
    stays in the step."""
    out, cur, used = [], [], False
    for r in _merge(runs):
        if r.get("pause"):
            out.append("".join(cur))
            cur, used = [], False
            continue
        if r.get("br"):
            cur.append("//n")
            continue
        if "raw" in r:
            if re.fullmatch(r"<[^<>\r\n]*>", str(r["raw"])):
                cur.append(r["raw"])
                used = True
            continue
        t = _plain(r.get("t"))
        if not t:
            continue
        c = str(r.get("color") or "").upper()
        c, n = (c if COLOR.fullmatch(c) else None), _size(r.get("size"))
        if (c or n) and not used:
            used = True
            t = f"<size={n}>{t}</size>" if n else t
            t = f"<color={c}>{t}</color>" if c else t
        cur.append(t)
    out.append("".join(cur))
    return out


def text_parts(line):
    """The line's text per click, with its text effects and the player's choices."""
    parts = text_of(line.get("text"))
    parts[0] += "".join(_to_tag(e, TEXT_EFFECTS) for e in line.get("effects") or []
                        if (e if isinstance(e, str) else (e or {}).get("id")) in TEXT_EFFECTS)
    style = line.get("choice_style") if line.get("choice_style") in CHOICES else "c"
    parts[-1] += "".join(f"<{style}>{str(c).replace(chr(13), '').replace(chr(10), '+')}" for c in line.get("choices") or [])
    return parts


def characters(line):
    stage = [s for s in (line.get("stage") or []) if s and s.get("code")]
    name = NAME_BAD.sub("", str(line.get("name") or "")).strip()
    speaking = int(line.get("speaking", -1) if line.get("speaking") is not None else -1)
    if not stage:
        return f"()<Speaker>{name}</Speaker>"
    parts = []
    for i, s in enumerate(stage):
        code = CODE_BAD.sub("", str(s["code"]))
        p = f"{code}({max(0, int(s.get('face') or 0))})"
        if i == speaking or (speaking not in range(len(stage)) and i == 0):
            p += f"<Speaker>{name}</Speaker>"
            if i == speaking and line.get("radio"):
                p += "<通讯框>"
            shake = line.get("shake")
            if i == speaking and shake:
                p += "<Shake>" if shake is True else f"<Shake>{_value(shake)}</Shake>"
        p += "".join(_to_tag(m, MARKS) for m in s.get("marks") or [])
        parts.append(p)
    return ";".join(parts)


def _off_stage(line):
    stage = [s for s in (line.get("stage") or []) if s and s.get("code")]
    sp = line.get("speaking", -1)
    return bool(stage) and (sp is None or int(sp) not in range(len(stage)))


def cues(line, backgrounds, auto=True):
    out = ""
    if line.get("branch") not in (None, ""):
        out += f"<分支>{int(line['branch'])}</分支>"
    if line.get("correct") not in (None, ""):
        out += f"<true>{int(line['correct'])}</true>"
    bg = line.get("background")
    if bg:
        if bg not in backgrounds:
            raise SceneError(f"the game has no story background {bg}")
        out += f"<BIN>{backgrounds.index(bg)}</BIN>"
    music = line.get("music")
    if music is not None:
        out += f"<BGM>{CODE_BAD.sub('', str(music)) or SILENCE}</BGM>"
    if line.get("sound"):
        out += f"<SE1>{CODE_BAD.sub('', str(line['sound']))}</SE1>"
    effects = [e for e in line.get("effects") or [] if (e if isinstance(e, str) else (e or {}).get("id")) not in TEXT_EFFECTS]
    out += "".join(_to_tag(e, EFFECTS) for e in effects)
    if auto and _off_stage(line) and "<同时置暗>" not in out:
        out += "<同时置暗>"      # someone off stage (or nobody) speaks: nobody is lit
    return out


def line_script(line, backgrounds):
    """A line's script line, in a list. Parts of a game line left as they were stay exact."""
    if line.get("locked") is not None:
        return [str(line["locked"])]
    raw = line.get("raw") or {}
    was = parse_line(f"{raw['chars']}||{raw['cues']}{raw.get('sep', ':')}{raw['text']}", backgrounds) if raw else None
    head = characters(line)
    if was and (line.get("fixed_chars") is not None or ("stage" in was and characters(was) == head)):
        head = raw["chars"]
    cue = cues(line, backgrounds)
    if was and cues(was, backgrounds, False) == cues(line, backgrounds, False):
        cue = raw["cues"] + ("<同时置暗>" if head != raw["chars"] and _off_stage(line) and "<同时置暗>" not in raw["cues"] else "")
    parts = text_parts(line)
    if was and text_parts(was) == parts:
        parts = [raw["text"]]
    sep = raw.get("sep", ":") if raw and len(parts) == 1 and parts[0] == raw["text"] else ":"
    return [f"{head}||{cue}{sep}{'+'.join(parts)}"]


CLEAR = "()||:"
DOTS_CLEAR, DOTS_OPEN = "()||<黑点1>:", "<黑点2>"


def script_lines(scene, backgrounds):
    """The scene as script lines (str)."""
    out, before = [], None
    for n, line in enumerate(scene.get("lines") or [], 1):
        now = [s["code"] for s in (line.get("stage") or []) if s and s.get("code")]
        dots = False
        if before and now and len(before) != len(now) and not set(before) & set(now) and not line.get("raw"):
            # AVGController.PicInfoDistribution swaps pictures between one and two on stage only through a
            # character they share. Two place by left/right, so an empty line first clears a lone one. One
            # is placed only on an empty stage or over a middle picture, so the fading pair must be gone:
            # the game's files close with the dotted transition there (an empty line plays without a click)
            dots = len(now) < len(before)
            out.append(DOTS_CLEAR if dots else CLEAR)
        before = now
        try:
            got = line_script(line, backgrounds)
            if dots and got and DOTS_OPEN not in got[0].split(":", 1)[0]:
                head, sep, cues = got[0].partition("||")
                got[0] = head + sep + DOTS_OPEN + cues
            out += got
        except SceneError as e:
            raise SceneError(f"line {n}: {e}")
    if not out:
        raise SceneError("the scene has no lines")
    return out


def script(scene, backgrounds):
    """The story file's bytes (UTF-8, CRLF like the game's)."""
    return ("\r\n".join(script_lines(scene, backgrounds)) + "\r\n").encode("utf-8")


# ---------------------------------------------------------------------------- reading the game's files

def parse_chars(chars):
    """{"stage", "speaking", "name", "radio", "shake"} or None if the game wrote it some other way."""
    out = {"stage": [], "speaking": -1, "name": "", "radio": False, "shake": False}
    parts = chars.split(";")
    for part in parts:
        sp = SPEAKER.search(part)
        if sp:
            out["name"] = sp.group(1)
            part = part[:sp.start()] + part[sp.end():]
        m = SLOT.match(part)
        if not m:
            return None
        code, face, rest = m.group(1).strip(), m.group(2), m.group(3)
        if not code:
            if rest.strip() or len(parts) > 1:
                return None
            continue
        marks = []
        for tag, v, raw in _elements(rest):
            if tag is None:
                return None
            if sp and tag == "通讯框" and v is None and not out["radio"]:
                out["radio"] = True
            elif sp and tag == "Shake" and not out["shake"]:
                out["shake"] = True if v is None else v
            else:
                marks.append(_from_tag(tag, v, MARKS))
        if sp:
            out["speaking"] = len(out["stage"])
        out["stage"].append({"code": code, "face": int(face or 0), "marks": marks})
    return out


def parse_cues(cue, backgrounds):
    out = {"background": None, "music": None, "sound": "", "effects": [], "branch": None, "correct": None}
    for tag, v, raw in _elements(cue):
        if tag is None:
            if raw.strip():
                out["effects"].append({"id": "other", "tag": "", "value": raw})
        elif tag == "BIN" and out["background"] is None and v and v.strip().isdigit() and int(v) < len(backgrounds) \
                and backgrounds[int(v)] and backgrounds.index(backgrounds[int(v)]) == int(v):
            out["background"] = backgrounds[int(v)]
        elif tag == "BGM" and out["music"] is None and v:
            out["music"] = "" if v == SILENCE else v
        elif tag == "SE1" and not out["sound"] and v:
            out["sound"] = v
        elif tag == "分支" and out["branch"] is None and v and v.isdigit():
            out["branch"] = int(v)
        elif tag == "true" and out["correct"] is None and v and v.isdigit():
            out["correct"] = int(v)
        else:
            out["effects"].append(_from_tag(tag, v, EFFECTS))
    return out


def parse_text(text):
    """{"text": runs, "choices", "choice_style", "effects" (text effects)}."""
    out = {"text": [], "choices": [], "choice_style": "c", "effects": []}
    m = CHOICE.search(text)
    if m:
        out["choice_style"] = m.group(1)
        items = re.split(r"<[ctr]>", text[m.start():])[1:]
        if "".join(f"<{m.group(1)}>{x}" for x in items) == text[m.start():]:
            out["choices"] = items
            text = text[:m.start()]
    for key, spec in TEXT_EFFECTS.items():
        pair = f"<{spec[0]}></{spec[0]}>"
        if text.endswith(pair):
            out["effects"].insert(0, {"id": key})
            text = text[:-len(pair)]
    runs, stack, pos = out["text"], [], 0

    def emit(t):
        for k, piece in enumerate(re.split(r"(\+|//n)", t)):
            if k % 2:
                runs.append({"pause": 1} if piece == "+" else {"br": 1})
                continue
            if piece:
                r = {"t": piece}
                for name, val in stack:
                    if name in ("b", "i"):
                        r[name] = 1
                    elif name == "size":
                        n = int(val)
                        r["size"] = next((s for s, v in SIZES.items() if v == n), n)
                    else:
                        r["color"] = val.upper()
                runs.append(r)

    for m in re.finditer(r"<[^<>]*>", text):
        emit(text[pos:m.start()])
        pos = m.end()
        tm = RICH.fullmatch(m.group(0))
        name = tm.group(2).lower() if tm else ""
        if tm and not tm.group(1) and ((name in ("b", "i") and tm.group(3) is None)
                                       or (name == "size" and (tm.group(3) or "").isdigit())
                                       or (name == "color" and COLOR.fullmatch(tm.group(3) or ""))):
            stack.append((name, tm.group(3)))
            continue
        if tm and tm.group(1) and tm.group(3) is None and stack and stack[-1][0] == name:
            stack.pop()
            continue
        runs.append({"raw": m.group(0)})
    emit(text[pos:])
    return out


def check_line(line, backgrounds):
    """Plain-language problems the game would have with a hand-written script line ([] when fine)."""
    out = []
    if "||" not in line:
        return ["it has no || between who is on stage and the effects, so the game can't read it"]
    head, rest = line.split("||", 1)
    m = re.search(r"[:：]", re.sub(r"<[^<>]*>", lambda t: "x" * len(t.group(0)), rest))
    if not m:
        return ["it has no : before the text"]
    cues, text = rest[:m.start()], rest[m.end():]
    needs = {v[0] for v in EFFECTS.values() if v[2] in ("number", "text", "seconds", "params", "nested", "sound")} | {"BIN", "BGM", "分支", "true"}
    known = {v[0] for v in list(EFFECTS.values()) + list(TEXT_EFFECTS.values())} | {"BIN", "BGM", "分支", "true", "SE1"}
    for tag in re.findall(r"<([^<>/]+)>", cues):
        t = tag.split("=")[0]
        if t in needs and f"</{t}>" not in cues:
            out.append(f"<{t}> is not closed with </{t}>: the game reads on to a later closer and the scene can end early")
        elif t not in known and f"</{t}>" not in cues and not any(t == v[0] for v in MARKS.values()):
            out.append(f"<{t}> is not a tag the game's stories use")
    for n in re.findall(r"<BIN>([^<]*)</BIN>", cues):
        if not n.strip().isdigit() or int(n) >= len(backgrounds) or not backgrounds[int(n)]:
            out.append(f"background number {n} doesn't exist")
    for part in re.split(r"<[ctr]>", text)[0].split("+"):
        d = spans = 0
        for t in re.finditer(r"<(/?)(color|size)\b[^>]*>", part):
            if t.group(1):
                d -= 1
            else:
                spans += d == 0
                d += 1
        if spans > 1:
            out.append("more than one coloured or sized part in one text box: the game types the tags out letter by letter")
            break
    return out


def parse_line(line, backgrounds):
    """A line of a game story file as a scene line (with "raw")."""
    bar = line.find("||")
    seps = [i for i in (line.find(":", bar), line.find("：", bar)) if i >= 0] if bar >= 0 else []
    if not seps:
        return {"locked": line}
    cut = min(seps)
    chars, cue, text = line[:bar], line[bar + 2:cut], line[cut + 1:]
    if ":" in chars:
        return {"locked": line}
    out = {"raw": {"chars": chars, "cues": cue, "text": text, "sep": line[cut]}}
    c = parse_chars(chars)
    if c is None:
        out.update(stage=[], speaking=-1, name=(SPEAKER.search(chars) or [None, ""])[1], radio=False, shake=False, fixed_chars=chars)
    else:
        out.update(c)
    out.update(parse_cues(cue, backgrounds))
    t = parse_text(text)
    out["effects"] += t.pop("effects")
    out.update(t)
    return out


def read_backgrounds(raw):
    """profiles.txt's lines: the story backgrounds in <BIN> order."""
    text = raw.decode("utf-8-sig", "replace") if isinstance(raw, bytes) else raw
    return [l.strip() for l in text.replace("\r\n", "\n").split("\n")]


# ---------------------------------------------------------------------------- playing scenes on maps

def hooks(scenes, mod_dir_name):
    """{mission id: {"start" | "end" | "fail": file stem}} from {key: scene}; one scene per moment of a map."""
    out, who = {}, {}
    for key, sc in sorted(scenes.items()):
        for p in sc.get("plays") or []:
            mid, when = int(p.get("map") or 0), p.get("when")
            if not mid or when not in WHEN:
                continue
            if (mid, when) in who and who[(mid, when)] != key:
                raise SceneError(f"map {mid} already has scene {who[(mid, when)]} for that moment; scene {key} can't be there too")
            who[(mid, when)] = key
            out.setdefault(mid, {})[when] = file_stem(mod_dir_name, key)
    return out


def story_util_row(mid, moments, mission, row_id):
    """The story_util row that plays a map's scenes (AVGPlayBackInfo: mission_id links it to the map;
    start at the map's start, end and first after a win, fail on a loss)."""
    start, end, fail = moments.get("start", ""), moments.get("end", ""), moments.get("fail", "")
    return {"id": int(row_id), "mission_id": str(mid), "description": str(mission.get("mission_describe") or ""),
            "scripts": ",".join(x for x in (start, end) if x), "campaign": int(mission.get("campaign") or 0),
            "bgm": "", "title": str(mission.get("name") or ""), "is_util": 1, "start": start, "round": "", "point": "",
            "first": end, "mid": "", "end": end, "fail": fail, "step_start_story": "", "step_end_story": "",
            "story_playback_sub_id": 0, "background_code": ""}
