"""Mod Studio: story scenes, new ones for a mod's own maps and the game's own story files, in one editor.

A new scene is mods/<mod>/scenes/<key>.json (format in gfserver/story_script.py). Saving one also writes the mod's
story_util rows, which make the game play the scenes at a map's start, after a win or after a loss; build_mods.py
turns the scenes into story files. A game file opens as the same lines (story_script.parse_line) and is saved to
mods/<mod>/story/<file>.txt (content.py), parts left unchanged exactly as the game had them. The pickers come from the game's own story files and resource config:
  speakers     AVGPicPrefabs/<code>.prefab (the faces are its picture list), named after who speaks with them
  backgrounds  AVGTexture/<name>.png, in avgtxt/profiles.txt order (<BIN> numbers)
  music        bytesData .acb files (BGM...), sounds: the cues of AVG.acb
Pictures and sounds for listening are made once and kept in build/modstudio/story/ (sounds need ffmpeg: the game's
music is HCA, which browsers can't play).
"""
import collections
import hashlib
import io
import json
import re
import subprocess
import threading

from gfserver import config, mods, story_script as ss
import studio as w

KINDS = ("story",)
KEY = re.compile(r"scene\d+")
CACHE = w.CACHE / "story"
ROW_FROM = 90001                # first story_util id for scene rows (the game's end at 1403)
SPEAKER = re.compile(r"<Speaker>(.*?)</Speaker>")
POSITION = re.compile(r"<Position>(.*?)</Position>")
TAG = re.compile(r"<(BIN|BGM|SE1|SE2|SE)>(.*?)</\1>")
DABAO = "Assets/Resources/DaBao/"
_MEM = {}
_RENDER = threading.RLock()        # one picture or sound made at a time (bundle loads are large)
CATALOG_VERSION = 10


class NoFfmpeg(FileNotFoundError):
    """ffmpeg was not found (studio.ffmpeg)."""


# ---------------------------------------------------------------------------- what the game has

def _tree():
    import custom_art
    return custom_art._config_tree()


def _avg_acb():
    hits = config.original_bundles("AVG.acb.bytes")
    return hits[0] if hits else None


def catalog():
    """{"portraits", "backgrounds", "music", "sounds", "effects"}: [{id, name, uses}], most used first."""
    if "catalog" not in _MEM:
        f = CACHE / "catalog.json"
        try:
            _MEM["catalog"] = json.loads(f.read_text("utf-8"))
            if _MEM["catalog"].get("version") != CATALOG_VERSION:
                raise ValueError("old catalog")
        except (OSError, ValueError):
            _MEM["catalog"] = _build_catalog()
            CACHE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(_MEM["catalog"], ensure_ascii=False), "utf-8")
    out = dict(_MEM["catalog"])
    out["effects"] = [{"id": k, "tag": v[0], "name": v[1], "kind": v[2], "group": v[3], "desc": v[4]}
                      for k, v in list(ss.EFFECTS.items()) + list(ss.TEXT_EFFECTS.items())]
    out["marks"] = [{"id": k, "tag": v[0], "name": v[1], "kind": v[2], "desc": v[3]} for k, v in ss.MARKS.items()]
    out["params"], out["param_defaults"], out["choice_styles"] = ss.PARAMS, ss.PARAM_DEFAULTS, ss.CHOICES
    out["sizes"] = ss.SIZES
    out["listen"] = bool(w.ffmpeg())
    return out


def _build_catalog():
    import build_mods
    import cri
    story = build_mods.read_story()
    backgrounds = ss.read_backgrounds(story.get("profiles.txt", b""))
    names, uses = collections.defaultdict(collections.Counter), collections.Counter()
    places = collections.defaultdict(collections.Counter)     # code -> its <Position> on the lines that show it
    bg_uses, music_uses, sound_uses = collections.Counter(), collections.Counter(), collections.Counter()
    for fname, raw in story.items():
        if "/" in fname or fname == "profiles.txt":
            continue
        for line in raw.decode("utf-8-sig", "replace").splitlines():
            head = line.split(":", 1)[0]
            chars, _, cues = head.partition("||")
            for part in chars.split(";"):
                code = part.split("(", 1)[0].strip()
                if code:
                    uses[code.lower()] += 1
                    at = POSITION.search(part)
                    places[code.lower()][at.group(1).strip() if at else ""] += 1
                    who = SPEAKER.search(part)
                    if who and who.group(1).strip():
                        names[code.lower()][who.group(1).strip()] += 1
            for tag, v in TAG.findall(cues):
                if tag == "BIN" and v.strip().isdigit() and int(v) < len(backgrounds):
                    bg_uses[backgrounds[int(v)]] += 1
                elif tag == "BGM":
                    music_uses[v.strip()] += 1
                elif tag != "BIN":
                    sound_uses[v.strip()] += 1
    tree = _tree()
    paths = {a["pathKey"][len(DABAO):] for s in ("BaseAssetBundles", "AddAssetBundles") for e in tree[s] for a in e["assetAllRes"]
             if a["pathKey"].startswith(DABAO)}
    lower = {p.lower() for p in paths}
    portraits = []
    for p in paths:
        m = re.fullmatch(r"AVGPicPrefabs/([^/]+)\.prefab", p)
        if not m or m.group(1).upper().endswith("_HE"):
            continue
        code = m.group(1)
        named = names.get(code.lower())
        name = next((n for n, _ in named.most_common() if not n.startswith("?")), "") if named else ""
        portraits.append({"id": code, "name": name or code, "uses": uses.get(code.lower(), 0), **_lift(places.get(code.lower()))})
    bgs, seen = [], set()
    for b in backgrounds:
        if b and b.lower() not in seen and f"avgtexture/{b.lower()}.png" in lower:
            seen.add(b.lower())
            bgs.append({"id": b, "name": _pretty(b), "uses": bg_uses.get(b, 0)})
    music, files = [], set()
    for b in tree.get("bytesData") or []:      # every music file (the other .acb files are dolls' voices and sounds)
        key = b["fileName"][:-4] if b["fileName"].lower().endswith(".acb") else None
        if key and (MUSIC_FILE.match(key) or key in music_uses) and key != ss.SILENCE:
            files.add(key.lower())
            music.append({"id": key, "name": _pretty(key.removeprefix("BGM_")), "uses": music_uses.get(key, 0)})
    real = {k: next(m for m in music if m["id"].lower() == k) for k in files}
    alias = music_aliases()
    for key in [*music_uses, *alias]:   # every other name for a track (textdata/AudioTemplate.txt): numbers, BGM_Wake ...
        if not key or key.lower() in files or key == ss.SILENCE or ss.CODE_BAD.search(key):
            continue
        to = real.get(alias.get(key, "").lower())
        if not to and key not in music_uses:
            continue
        files.add(key.lower())
        label = to["name"] if to else (f"Track {key}" if key.isdigit() else _pretty(key.removeprefix("BGM_")))
        music.append({"id": key, "name": f"{label} (as {key})" if to else f"{label} (game's own name)",
                      "uses": music_uses.get(key, 0), **({"plays": to["id"]} if to else {"nofile": True})})
    sounds = []
    acb = _avg_acb()
    if acb:
        for cue in cri.acb_info(acb.read_bytes())["cues"]:
            if cue != ss.STOP_LOOP:
                sounds.append({"id": cue, "name": _pretty(cue.removeprefix("AVG_")), "uses": sound_uses.get(cue, 0),
                               "loop": "loop" in cue.lower()})
    order = lambda lst: sorted(lst, key=lambda x: (-x["uses"], x["name"].lower()))
    fairy = _fairy_prefabs(tree)
    lifts = collections.Counter(r["lift"] for r in portraits if r.get("lift") and r["id"].lower() in fairy)
    portraits += _new_portraits(lifts.most_common(1)[0][0] if lifts else "")
    return {"version": CATALOG_VERSION, "portraits": order(portraits), "backgrounds": order(bgs), "music": order(music),
            "sounds": order(sounds), "values": _game_values(story, backgrounds)}


MUSIC_FILE = re.compile(r"^(BGM|GF_|DJMAX_|m_|GUN_|OP_|event_|bluestar|20\d\d|AMB_|home_)|^(dorm|Battle)$")
WHOLE = ("shooting",)       # effects whose settings only work together, as the game wrote them


def _game_values(story, backgrounds):
    """{effect or mark key: [values the game uses, most used first]}; params kinds per param: "key.param"."""
    seen = collections.defaultdict(collections.Counter)

    def note(e, prefix=""):
        if not isinstance(e, dict) or e.get("id") == "other":
            return
        v = e.get("value")
        if isinstance(v, dict) and e["id"] in WHOLE and not prefix:      # kept whole: the game's own versions to pick from
            seen[e["id"] + ".whole"][json.dumps(v["pairs"])] += 1
        if isinstance(v, dict):
            for a, b in v.get("pairs") or []:
                seen[f"{prefix}{e['id']}.{a}"][b] += 1
        elif v not in (None, ""):
            seen[prefix + e["id"]][v] += 1
    for fname, raw in story.items():
        if fname == "profiles.txt":
            continue
        for line in raw.decode("utf-8-sig", "replace").splitlines():
            if "||" not in line:
                continue
            p = ss.parse_line(line, backgrounds)
            for e in p.get("effects") or []:
                note(e)
            for c in p.get("stage") or []:
                for m in c.get("marks") or []:
                    note(m, "mark:")
    out = {k: [v for v, _ in c.most_common(40)] for k, c in seen.items()}
    for k in ("effect.code", "credits2"):          # every one, with its count (pickers show how often the game uses each)
        out[k + ".all"] = dict(seen.get(k, {}))
    for k in WHOLE:
        out[k + ".whole"] = [json.loads(x) for x in out.pop(k + ".whole", [])]
    return out


def _pretty(key):
    return re.sub(r"\s+", " ", re.sub(r"[_]+", " ", str(key))).strip()


def music_aliases():
    """{name a story can play: music file} from the game's textdata/AudioTemplate.txt (AudioBGM rows)."""
    if "aliases" not in _MEM:
        import build_mods, UnityPy
        out = {}
        try:
            env = UnityPy.load(build_mods.pristine_text_bundle(build_mods.TEXTES_BUNDLE_SUFFIX).read_bytes())
            obj = next(o for p, o in env.container.items() if p.lower().endswith("textdata/audiotemplate.txt"))
            text = obj.read().m_Script
            text = text if isinstance(text, str) else bytes(text).decode("utf-8", "replace")
        except (OSError, StopIteration, ValueError):
            text = ""
        for row in text.splitlines():
            f = [x.strip() for x in row.split("|")]
            if len(f) >= 3 and f[0] == "AudioBGM" and f[1] and f[2] and f[1] != f[2]:
                out[f[1]] = f[2]
        _MEM["aliases"] = out
    return _MEM["aliases"]


def _known(kind):
    if ("known", kind) not in _MEM:
        _MEM[("known", kind)] = {x["id"] for x in catalog()[kind]}
    return _MEM[("known", kind)]


def backgrounds():
    """profiles.txt lines (the <BIN> numbers)."""
    if "profiles" not in _MEM:
        import build_mods
        _MEM["profiles"] = ss.read_backgrounds(build_mods.read_story({"profiles.txt"})["profiles.txt"])
    return _MEM["profiles"]


# ---------------------------------------------------------------------------- pictures

def _safe(name):
    return hashlib.md5(str(name).encode("utf-8")).hexdigest()


def _bundle_file(entry):
    import custom_art
    return custom_art._find_original(entry["resname"] + ".ab")


def _entry_of(rel):
    hit = _index().get((DABAO + rel).lower())
    return hit[1] if hit else None


def _index():
    if "index" not in _MEM:
        tree = _tree()
        _MEM["index"] = {a["pathKey"].lower(): (s, e) for s in ("BaseAssetBundles", "AddAssetBundles")
                         for e in tree[s] for a in e["assetAllRes"]}
        _MEM["bundles"] = {e["assetBundleName"]: e for s in ("BaseAssetBundles", "AddAssetBundles") for e in tree[s]}
    return _MEM["index"]


def _jpeg(img, width):
    img = img.convert("RGB")
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def background_picture(name):
    """JPEG of a story background (640 wide)."""
    if name not in _known("backgrounds"):
        raise KeyError(f"the game has no story background {name}")
    f = CACHE / "bg" / (_safe(name) + ".jpg")
    with _RENDER:
        if not f.is_file():
            _make_background(name, f)
    return f.read_bytes()


def _make_background(name, f):
    import game_assets as ga
    e = _entry_of(f"AVGTexture/{name}.png")
    path = _bundle_file(e) if e else None
    if path is None:
        raise FileNotFoundError(f"the picture {name} is not on this computer")
    tex = ga._textures(ga._env(path), f"AVGTexture/{name}.png")
    if not tex:
        raise FileNotFoundError(f"the picture {name} is not on this computer")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(_jpeg(tex[0].read().image, 640))


def faces(code):
    """How many faces a speaker's picture has (its pictures are made on the way)."""
    return face_info(code)["count"]


def face_info(code):
    """{"count", "place": [{"box": [left, top, width, height] of the cut-out face in its picture (0..1), "scale",
    "offset": [x, y]}]}: where the game draws each face (a square of 1024 x scale game pixels, centred PIC_Y below
    the screen's middle, moved by offset)."""
    d = CACHE / "faces" / _safe(code)
    meta = d / "faces.json"
    with _RENDER:
        if not meta.is_file() or "place" not in json.loads(meta.read_text("utf-8")):
            _render_faces(code, d)
    return json.loads(meta.read_text("utf-8"))


def face_picture(code, face):
    d = CACHE / "faces" / _safe(code)
    face_info(code)
    f = d / f"{int(face)}.png"
    if not f.is_file():
        raise FileNotFoundError(f"{code} has no face {face}")
    return f.read_bytes()


def _cut(img, scale=1.4, offset=(0, 0)):
    """The face cut to what it shows (360 high at most) and where that sits in the whole picture."""
    img = img.convert("RGBA")
    w0, h0 = img.size
    box = img.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox() or (0, 0, w0, h0)   # faint edges left out
    img = img.crop(box)
    if img.height > 360:
        img = img.resize((max(1, round(img.width * 360 / img.height)), 360))
    place = {"box": [box[0] / w0, box[1] / h0, (box[2] - box[0]) / w0, (box[3] - box[1]) / h0],
             "scale": scale, "offset": list(offset)}
    return img, place


def _planned():
    """{code: look} of the story pictures the mod build adds (tools/story_portraits.py)."""
    if "planned" not in _MEM:
        import story_portraits
        _MEM["planned"] = {x["code"]: x for x in story_portraits.plan(_tree())}
    return _MEM["planned"]


def _lift(places):
    """{"lift": "x,y"} when most of the game's lines showing a portrait move it to the same place."""
    if not places:
        return {}
    at, n = places.most_common(1)[0]
    return {"lift": at} if at and n * 2 > sum(places.values()) else {}


def _fairy_prefabs(tree):
    """Lower-case codes of the game's story pictures drawn from fairy art."""
    paths = {a["hashCode"]: a["pathKey"] for s in ("BaseAssetBundles", "AddAssetBundles") for e in tree[s] for a in e["assetAllRes"]}
    return {a["pathKey"].rsplit("/", 1)[1][:-7].lower() for s in ("BaseAssetBundles", "AddAssetBundles") for e in tree[s]
            for a in e["assetAllRes"] if "/AVGPicPrefabs/" in a["pathKey"] and a["pathKey"].endswith(".prefab")
            and any("/Pics/Fairy/" in paths.get(h, "") for h in a.get("hasCodes") or [])}


def _new_portraits(fairy_lift=""):
    """Catalogue rows for the story pictures the mod build adds, named after the unit (and skin); fairies take
    the place the game's own fairy pictures usually get."""
    text = w.world_text()
    tables = {"doll": "gun", "coalition": "sangvis", "fairy": "fairy"}
    names = {}
    for kind, table in tables.items():
        for r in w.world_table(table):
            if r.get("code"):
                names.setdefault((kind, str(r["code"]).lower()), w.plain_text(w.text_of(text, r.get("name"))) or str(r["code"]))
    skins = {str(r["id"]): w.plain_text(w.text_of(text, r.get("name"))) for r in w.world_table("skin")}
    out = []
    for code, x in _planned().items():
        name = names.get((x["kind"], x["unit"].lower()), x["unit"])
        if x["skin"]:
            name += " – " + (skins.get(x["skin"]) or x["skin"].replace("_", " "))
        out.append({"id": code, "name": name, "uses": 0, "added": True, "faces": [_face_label(f["path"]) for f in x["faces"] or x["he"]],
                    **({"lift": fairy_lift} if x["kind"] == "fairy" and fairy_lift else {})})
    return out


def _face_label(path):
    """Regular, Damaged (_D; Coalition _LL_1) or a fairy's stage."""
    stem = path.rsplit("/", 1)[1][:-4]
    if re.search(r"(_D|_LL_1)$", stem):
        return "Damaged"
    m = re.search(r"_(\d+)$", stem) if "/pics/fairy/" in path.lower() else None
    return f"Stage {m.group(1)}" if m else "Regular"


def _render_planned(code, out):
    """Faces of a story picture the mod build adds: the unit's own pictures, read from their art bundles."""
    import UnityPy
    from PIL import Image
    x = _planned()[code]
    out.mkdir(parents=True, exist_ok=True)
    count, place = 0, []
    for i, f in enumerate(x["faces"] or x["he"]):
        hit = _index().get(f["path"].lower())
        path = _bundle_file(hit[1]) if hit else None
        img = None
        if path is not None:
            env = UnityPy.load(str(path))
            ab = next(o for o in env.objects if o.type.name == "AssetBundle").read_typetree()
            want = {i["asset"]["m_PathID"] for p, i in ab["m_Container"] if p == f["path"].lower()}
            sprite = next((o for o in env.objects if o.path_id in want and o.type.name == "Sprite"), None)
            img = sprite.read().image if sprite is not None else None
            if img is not None and f.get("alpha"):
                ah = _index().get(f["alpha"].lower())
                ap = _bundle_file(ah[1]) if ah else None
                if ap is not None:
                    aenv = UnityPy.load(str(ap))
                    aab = next(o for o in aenv.objects if o.type.name == "AssetBundle").read_typetree()
                    aw = {i["asset"]["m_PathID"] for p, i in aab["m_Container"] if p == f["alpha"].lower()}
                    tex = next((o for o in aenv.objects if o.path_id in aw and o.type.name == "Texture2D"), None)
                    if tex is not None:
                        # the alpha covers the sprite's whole texture: applied there, then the sprite's rect cut out
                        sd = sprite.read()
                        full = sd.m_RD.texture.read().image.convert("RGB")
                        mask = tex.read().image
                        # the mask sits in the alpha channel when the texture has one, else in its grey
                        mask = mask.getchannel("A") if "A" in mask.getbands() and mask.getchannel("A").getextrema()[0] < 255 else mask.convert("L")
                        full.putalpha(mask.resize(full.size))
                        r = sd.m_Rect
                        img = full.crop((round(r.x), full.height - round(r.y + r.height), round(r.x + r.width), full.height - round(r.y)))
        if img is None:
            img = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        img, p = _cut(img, x["scale"])
        img.save(out / f"{i}.png")
        place.append(p)
        count = i + 1
    (out / "faces.json").write_text(json.dumps({"code": code, "count": count, "place": place}), "utf-8")


def _render_faces(code, out):
    """Each face of AVGPicPrefabs/<code>.prefab as a PNG (360 high): the sprites of its picture list, read from the
    character bundles the prefab's bundle depends on."""
    import UnityPy
    from PIL import Image
    if code not in _known("portraits"):
        raise KeyError(f"the game has no story picture {code}")
    if code in _planned():
        return _render_planned(code, out)
    rel = f"AVGPicPrefabs/{code}.prefab"
    e = _entry_of(rel)
    path = _bundle_file(e) if e else None
    if path is None:
        raise FileNotFoundError(f"the pictures of {code} are not on this computer")
    env = UnityPy.Environment()
    env.load_file(str(path))

    def files(bf):
        return {k.lower(): f for k, f in bf.files.items() if "." not in k}
    cabs = {}
    for bf in list(env.files.values()):
        cabs.update(files(bf))
    sf = next(iter(cabs.values()))
    ab = next(o for o in sf.objects.values() if o.type.name == "AssetBundle").read_typetree()
    bundles = _MEM["bundles"]
    known = _cab_index()
    key = re.sub(r"[^a-z0-9]", "", code.lower())
    # the bundle named most like the code first: most faces sit in the doll's own character bundle
    pending = sorted(ab["m_Dependencies"], key=lambda d: (key not in re.sub(r"[^a-z0-9]", "", d.lower()), len(d)))

    def load(dep):
        de = bundles.get(dep)
        p = _bundle_file(de) if de else None
        pending.remove(dep)
        if p:
            before = set(env.files)
            env.load_file(str(p))
            for k in set(env.files) - before:
                for cab, f in files(env.files[k]).items():
                    cabs[cab] = f
                    known[cab] = dep

    def resolve(owner, ptr):
        fid, pid = ptr["m_FileID"], ptr["m_PathID"]
        if fid == 0:
            return owner.objects.get(pid)
        if fid - 1 >= len(owner.externals):
            return None
        cab = owner.externals[fid - 1].path.rsplit("/", 1)[-1].lower()
        if cab not in cabs and known.get(cab) in pending:
            load(known[cab])
        while cab not in cabs and pending:          # bundles loaded until the one holding it turns up
            load(pending[0])
        tf = cabs.get(cab)
        return tf.objects.get(pid) if tf else None
    root = dict((p, i) for p, i in ab["m_Container"]).get((DABAO + rel).lower())
    if root is None:
        raise FileNotFoundError(f"the pictures of {code} are not on this computer")
    pics, order = [], {}
    todo = [sf.objects[root["asset"]["m_PathID"]]]
    while todo and not pics:                      # the picture list sits on the prefab or one of its children
        go = todo.pop(0).read_typetree()
        for c in go.get("m_Component") or []:
            o = resolve(sf, c["component"])
            if o is None:
                continue
            if o.type.name == "MonoBehaviour":
                t = o.read_typetree()
                if "pic" in t:
                    pics = list(zip(t["pic"], t.get("picAlpha") or [None] * len(t["pic"])))
                    order = {str(e.get("picname")): e for e in t.get("orderScale") or []}
                    break
            elif o.type.name in ("RectTransform", "Transform"):
                for ch in o.read_typetree().get("m_Children") or []:
                    tr = resolve(sf, ch)
                    if tr is not None:
                        g = resolve(sf, tr.read_typetree()["m_GameObject"])
                        if g is not None:
                            todo.append(g)
    out.mkdir(parents=True, exist_ok=True)
    count, place = 0, []
    for i, (pic, alpha) in enumerate(pics):
        img, name = None, ""
        o = resolve(sf, pic)
        try:
            if o is not None and o.type.name in ("Sprite", "Texture2D"):
                d = o.read()
                img, name = d.image, d.m_Name
        except Exception:       # noqa: BLE001 - a picture in a bundle that isn't here: an empty face
            img = None
        if img is None:
            img = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        e = order.get(name) or {}
        off = e.get("avgOffset") or {}
        img, p = _cut(img, float(e.get("scale") or 1.4), (float(off.get("x") or 0), float(off.get("y") or 0)))
        img.save(out / f"{i}.png")
        place.append(p)
        count = i + 1
    (out / "faces.json").write_text(json.dumps({"code": code, "count": count, "place": place}), "utf-8")
    (CACHE / "cabs.json").write_text(json.dumps(known), "utf-8")


def _cab_index():
    """{CAB name: bundle name} of bundles loaded before (kept on disk)."""
    if "cabs" not in _MEM:
        try:
            _MEM["cabs"] = json.loads((CACHE / "cabs.json").read_text("utf-8"))
        except (OSError, ValueError):
            _MEM["cabs"] = {}
    return _MEM["cabs"]


# ---------------------------------------------------------------------------- animated effects (common_effect codes)

FX_DIR = "AVGPicPrefabs/Effects/"
FX_NAMES = [            # (pattern in the lower-case code, plain name); first match wins, numbers are kept
    (r"_destroy$", "{} ends"), (r"^cj_rain", "Rain"), (r"^cj_snow|^avg_xiaxue", "Snowfall"), (r"^snowstorm", "Snowstorm"),
    (r"^cj_fire", "Fire"), (r"^cj_piaodai", "Floating ribbons"), (r"^cj_suduxian", "Speed lines"), (r"^cj_wc_piaofu", "Floating dust"),
    (r"^cj_zidan", "Flying bullets"), (r"^cjx_bl_yanhua|^cjx_yanhua", "Fireworks"), (r"^cjx_guanyun", "Glow"),
    (r"^cjx_xm_yan|^202412_kx_yan", "Smoke"), (r"^cjx_avg_hb", "Light burst"), (r"^avg_chuxian_yan", "Puff of smoke"), (r"^avg_hui", "Falling ash"),
    (r"^avg_ink", "Ink splash"), (r"^avg_niuqubw", "Black and white distortion"), (r"^avg_qipao", "Bubbles"),
    (r"^avg_yinghua_bai", "White blossoms"), (r"^avg_yinghua", "Cherry blossoms"), (r"^avg_zhayan", "Blink"),
    (r"^changjing_huafen", "Pollen"), (r"^fdj_dianji", "Magnifier click"), (r"^noisevideo", "Video noise"), (r"^redscreen", "Red screen"),
    (r"^npc_tv_", "TV picture"), (r"^medal_item", "Medal"), (r"^saga_(\w+?)_item", "Picture of {}"), (r"^doomsdayclock", "Doomsday clock"),
    (r"^allseeingeye", "All-seeing eye"), (r"^avgvideo_test", "Test video"), (r"_hit$", "Hit"), (r"_hudie", "Butterflies"),
    (r"_lunasia", "Lunasia"), (r"_rpkdeath", "RPK-16's end"), (r"_ak12tv", "AK-12 on TV"), (r"_ak12", "AK-12"), (r"_henshin", "Transformation"),
    (r"_stealth", "Stealth"), (r"_tvoff", "TV switching off"), (r"_city", "City"), (r"_frontsight", "Gun sight"), (r"_nele", "Nele"),
    (r"_jet", "Jet"), (r"_live", "Live broadcast"), (r"_uav", "Drone"),
]
FALLS, RISES = re.compile(r"rain|snow|xiaxue|yinghua|huafen|hui|piaofu"), re.compile(r"yan|fire|qipao|guanyun")


def _fx_name(code):
    low = code.lower()
    num = re.search(r"(\d+)$", re.sub(r"_destroy$", "", low))
    for pat, name in FX_NAMES:
        m = re.search(pat, low)
        if not m:
            continue
        if "{}" in name:
            inner = _fx_name(re.sub(pat, "", code)) if pat == r"_destroy$" else m.group(1).capitalize()
            return name.format(inner)
        return name + (f" {int(num.group(1))}" if num and not re.match(r"^20\d\d", low[num.start():]) and pat not in (r"_hit$",) else "")
    return _pretty(code)


def effect_codes():
    """The game's animated story effects: [{id, name, uses, motion}], those its stories use first."""
    if "fx" not in _MEM:
        uses = collections.Counter(catalog()["values"].get("effect.code.all") or {})
        index = _index()
        codes = sorted({k[len((DABAO + FX_DIR).lower()):-7]: k for k in index if k.startswith((DABAO + FX_DIR).lower()) and k.endswith(".prefab")}.items())
        proper = {}                     # the config keeps the codes' own case
        for e in _MEM["bundles"].values():
            for a in e["assetAllRes"]:
                if a["pathKey"].lower().startswith((DABAO + FX_DIR).lower()) and a["pathKey"].endswith(".prefab"):
                    proper[a["pathKey"][len(DABAO + FX_DIR):-7].lower()] = a["pathKey"][len(DABAO + FX_DIR):-7]
        out = []
        for low, _ in codes:
            code = proper.get(low, low)
            motion = "fall" if FALLS.search(low) else "rise" if RISES.search(low) else "still"
            out.append({"id": code, "name": _fx_name(code), "uses": uses.get(code, 0), "motion": motion})
        _MEM["fx"] = sorted(out, key=lambda x: (-x["uses"], x["name"].lower(), x["id"]))
    return _MEM["fx"]


def effect_picture(code):
    """(bytes, type) of an animated effect: a moving WebP of the video it plays (needs ffmpeg), else a PNG still
    (320x180) made from its own pictures, particles scattered and panels shown whole. An effect that ends another
    shows that one's picture in grey."""
    if code not in {x["id"] for x in effect_codes()}:
        raise KeyError(f"the game has no story effect {code}")
    ends = re.match(r"(.+)_destroy$", code, re.I)
    base = next((x["id"] for x in effect_codes() if ends and x["id"].lower() == ends.group(1).lower()), None)
    with _RENDER:
        for f, make in ((CACHE / "fx" / (_safe(code) + ".webp"), lambda f: _video_clip(_video_of(code), f)),
                        (CACHE / "fx" / (_safe(code) + ".png"), lambda f: _make_effect_picture(base or code, f, grey=bool(base)))):
            if f.is_file():
                return f.read_bytes(), "image/" + f.suffix[1:]
            # a failure is remembered, except one for want of ffmpeg (an empty mark predates that rule: retried
            # once ffmpeg is found)
            fail = CACHE / "fx" / (_safe(code) + f.suffix + ".none")
            if fail.is_file() and (fail.stat().st_size or f.suffix != ".webp" or not w.ffmpeg()):
                continue
            try:
                make(f)
                fail.unlink(missing_ok=True)
                return f.read_bytes(), "image/" + f.suffix[1:]
            except NoFfmpeg:
                continue
            except FileNotFoundError:
                fail.parent.mkdir(parents=True, exist_ok=True)
                fail.write_text("tried", "utf-8")
    raise FileNotFoundError(f"the effect {code} has no picture to show")


def _video_of(code):
    """The game's .usm video an effect plays (the video effects run Scripts/AVGVideoPlayer on it), or None."""
    import custom_art
    for name in (code, re.sub(r"^AVG_", "", code), re.sub(r"^AVGVideo_", "", code)):
        f = custom_art._find_original(name + ".usm.bytes")
        if f:
            return f
    return None


def _video_clip(src, f, seconds=4):
    """A short moving WebP (320 wide) of a .usm video, made with ffmpeg."""
    ffmpeg = w.ffmpeg()
    if src is None:
        raise FileNotFoundError("no video to show")
    if not ffmpeg:
        raise NoFfmpeg("showing a video needs ffmpeg")
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".part.webp")
    p = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(src), "-t", str(seconds), "-an", "-vf", "fps=10,scale=320:-2",
                        "-loop", "0", "-q:v", "60", str(tmp)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode or not tmp.is_file() or tmp.stat().st_size < 100:
        tmp.unlink(missing_ok=True)
        raise FileNotFoundError(f"ffmpeg could not read {src.name}")
    tmp.replace(f)


def credits_picture(name):
    """(bytes, type): a moving WebP of a credits video, when it is one (credits rolls have none)."""
    if name not in {x["id"] for x in credits_list()}:
        raise KeyError(f"the game has no credits {name}")
    f = CACHE / "fx" / ("credits_" + _safe(name) + ".webp")
    with _RENDER:
        if not f.is_file():
            _video_clip(_video_of(name), f, seconds=6)
    return f.read_bytes(), "image/webp"


def radio_frame():
    """PNG of the game's radio (call) box frame, LayerBord in resources.assets (UGUIPrefabs/AVG/AVG通讯框)."""
    f = CACHE / "radio_frame.png"
    with _RENDER:
        if not f.is_file():
            import UnityPy
            env = UnityPy.load(str(config.GAME_DIR / "GirlsFrontLine_Data" / "resources.assets"))
            sprite = next((o for o in env.objects if o.type.name == "Sprite" and o.read_typetree().get("m_Name") == "LayerBord"), None)
            if sprite is None:
                raise FileNotFoundError("the radio box picture is not on this computer")
            f.parent.mkdir(parents=True, exist_ok=True)
            sprite.read().image.save(f, "PNG")
    return f.read_bytes()


def _fx_env():
    """The effects bundle, loading the bundles it needs as pictures are asked for: (env, resolve(owner, ptr) -> (file, obj))."""
    if "fx_env" in _MEM:
        return _MEM["fx_env"]
    import UnityPy
    env, cabs, loaded, pending = UnityPy.Environment(), {}, set(), []
    bundles = _MEM["bundles"] if "bundles" in _MEM else (_index(), _MEM["bundles"])[1]

    def load(name):
        if name in loaded:
            return
        loaded.add(name)
        e = bundles.get(name)
        path = _bundle_file(e) if e else None
        if path is None:
            return
        before = set(env.files)
        env.load_file(str(path))
        for k in set(env.files) - before:
            for cab, sf in ((c.lower(), x) for c, x in env.files[k].files.items() if "." not in c):
                cabs[cab] = sf
                for o in sf.objects.values():
                    if o.type.name == "AssetBundle":
                        pending.extend(o.read_typetree()["m_Dependencies"])

    def resolve(owner, ptr):
        fid, pid = ptr.get("m_FileID", 0), ptr.get("m_PathID", 0)
        if not pid:
            return None, None
        if fid == 0:
            return owner, owner.objects.get(pid)
        if fid - 1 >= len(owner.externals):
            return None, None
        cab = owner.externals[fid - 1].path.rsplit("/", 1)[-1].lower()
        while cab not in cabs and pending:
            load(pending.pop(0))
        sf = cabs.get(cab)
        return (sf, sf.objects.get(pid)) if sf else (None, None)
    load("avgpicprefabs_effects")
    _MEM["fx_env"] = (cabs, resolve)
    return _MEM["fx_env"]


def _make_effect_picture(code, f, grey=False):
    import random
    from PIL import Image, ImageOps
    cabs, resolve = _fx_env()
    root = None
    for sf in cabs.values():
        for o in sf.objects.values():
            if o.type.name == "AssetBundle":
                cont = {c: i["asset"] for c, i in o.read_typetree()["m_Container"]}
                ptr = cont.get((DABAO + FX_DIR + code + ".prefab").lower())
                if ptr:
                    root = (sf, sf.objects.get(ptr["m_PathID"]))
    if not root or root[1] is None:
        raise FileNotFoundError(f"the effect {code} is not on this computer")
    panels, particles = [], []          # (image, colour), (image, colour, count)
    todo, seen = [root], set()
    while todo:
        owner, go = todo.pop(0)
        for c in go.read_typetree().get("m_Component") or []:
            cf, o = resolve(owner, c["component"])
            if o is None:
                continue
            t, kind = o.read_typetree(), o.type.name
            if kind in ("ParticleSystemRenderer", "MeshRenderer", "SpriteRenderer"):
                system = next((x for x in (resolve(owner, cc["component"])[1] for cc in go.read_typetree()["m_Component"]) if x is not None and x.type.name == "ParticleSystem"), None)
                ps = system.read_typetree() if system is not None else {}
                im = ps.get("InitialModule") or {}
                col = (im.get("startColor") or {}).get("maxColor") or {"r": 1, "g": 1, "b": 1, "a": 1}
                rate = ((ps.get("EmissionModule") or {}).get("rateOverTime") or {}).get("scalar", 10) or 10
                life = (im.get("startLifetime") or {}).get("scalar", 2) or 2
                uv = ps.get("UVModule") or {}
                tiles = (int(uv.get("tilesX") or 1), int(uv.get("tilesY") or 1)) if uv.get("enabled") else (1, 1)
                for m in t.get("m_Materials") or []:
                    mf, mat = resolve(cf, m)
                    if mat is None:
                        continue
                    for name, te in mat.read_typetree()["m_SavedProperties"]["m_TexEnvs"]:
                        if name == "_MainTex":
                            _, tex = resolve(mf, te["m_Texture"])
                            img = _image(tex)
                            if img is not None:
                                w, h_ = img.width // tiles[0], img.height // tiles[1]
                                img = img.crop((0, 0, w, h_)) if tiles != (1, 1) else img
                                (particles if system is not None else panels).append(
                                    (img, col, max(6, min(40, int(rate * life)))) if system is not None else (img, col))
            elif kind == "MonoBehaviour":
                col = t.get("m_Color") if isinstance(t.get("m_Color"), dict) else {"r": 1, "g": 1, "b": 1, "a": 1}
                for k in ("m_Sprite", "m_Texture"):
                    if isinstance(t.get(k), dict):
                        img = _image(resolve(cf, t[k])[1])
                        if img is not None:
                            panels.append((img, col))
            elif kind in ("Transform", "RectTransform"):
                for ch in t.get("m_Children") or []:
                    tf, tr = resolve(cf, ch)
                    if tr is None:
                        continue
                    gf, g = resolve(tf, tr.read_typetree()["m_GameObject"])
                    if g is not None and (id(gf), g.path_id) not in seen:
                        seen.add((id(gf), g.path_id))
                        todo.append((gf, g))
    out = Image.new("RGBA", (320, 180), (20, 22, 26, 255))

    def tinted(img, col):
        img = img.convert("RGBA")
        if img.getextrema()[3][0] == 255:           # no alpha of its own: brightness is the shape (additive particles)
            img.putalpha(ImageOps.grayscale(img))
        r, g, b, a = img.split()
        mul = lambda ch, v: ch.point(lambda x: int(x * max(0.0, min(1.0, v))))
        return Image.merge("RGBA", (mul(r, col.get("r", 1)), mul(g, col.get("g", 1)), mul(b, col.get("b", 1)), mul(a, col.get("a", 1))))
    for img, col in sorted(panels, key=lambda x: -x[0].width * x[0].height)[:3]:
        if img.width <= 16 and img.height <= 16:
            img = img.resize((320, 180))
        else:
            img = ImageOps.contain(img, (320, 180))
        layer = tinted(img, col)
        out.alpha_composite(layer, ((320 - layer.width) // 2, (180 - layer.height) // 2))
    rnd = random.Random(code)
    for img, col, n in particles[:6]:
        base = tinted(img, col)
        for _ in range(n):
            size = rnd.randint(14, 56)
            p_ = base.resize((size, max(1, round(size * base.height / max(1, base.width)))))
            out.alpha_composite(p_, (rnd.randint(-10, 310), rnd.randint(-10, 170)))
    if not panels and not particles:
        raise FileNotFoundError(f"the effect {code} has no picture to show")
    f.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    (ImageOps.grayscale(out).convert("RGB") if grey else out.convert("RGB")).save(buf, "PNG")
    f.write_bytes(buf.getvalue())


def _image(obj):
    try:
        return obj.read().image if obj is not None and obj.type.name in ("Sprite", "Texture2D") else None
    except Exception:       # noqa: BLE001 - a picture in a bundle that isn't on this computer
        return None


def credits_list():
    """The credits rolls and videos the game's stories can play: [{id, uses}]."""
    uses = collections.Counter(catalog()["values"].get("credits2.all") or {})
    names = sorted({k.rsplit("/", 1)[1][:-7] for k in _index() if k.startswith((DABAO + "AVGLanguage/Credits/").lower()) and k.endswith(".prefab")})
    proper = {a["pathKey"].rsplit("/", 1)[1][:-7].lower(): a["pathKey"].rsplit("/", 1)[1][:-7] for e in _MEM["bundles"].values()
              for a in e["assetAllRes"] if a["pathKey"].lower().startswith((DABAO + "AVGLanguage/Credits/").lower())}
    out = [{"id": proper.get(n, n), "name": _pretty(proper.get(n, n)), "uses": uses.get(proper.get(n, n), 0)} for n in names]
    return sorted(out, key=lambda x: (-x["uses"], x["id"]))


# ---------------------------------------------------------------------------- listening

def sound(kind, name):
    """OGG of a music track (its first 90 s) or a story sound, decoded from the game's HCA with ffmpeg."""
    if kind == "music":         # another name for a track plays that track
        name = next((m.get("plays", name) for m in catalog()["music"] if m["id"] == name), name)
    if kind not in ("music", "sounds") or name not in _known(kind):
        raise KeyError(f"the game has no {'music' if kind == 'music' else 'sound'} {name}")
    f = CACHE / "sound" / f"{kind}_{_safe(name)}.ogg"
    with _RENDER:
        if not f.is_file():
            _make_sound(kind, name, f)
    return f.read_bytes()


def _make_sound(kind, name, f):
    import cri
    import game_assets as ga
    ffmpeg = w.ffmpeg()
    if not ffmpeg:
        raise NoFfmpeg("listening needs ffmpeg (https://ffmpeg.org): add its bin folder to PATH, or unzip it into "
                       "a folder named ffmpeg in the app folder")
    if kind == "music":
        raw = ga.find_sound(ga.sound_entry(_tree(), name))
        hca = cri.read_afs2(bytes(cri.read_utf(raw).get(0, "AwbFile")))["files"][0]
    else:
        hca = _cue_hca(_avg_acb().read_bytes(), name)
    f.parent.mkdir(parents=True, exist_ok=True)
    src = f.with_suffix(".hca")
    src.write_bytes(bytes(hca))
    try:
        p = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(src), "-t", "90", "-ac", "2", str(f)],
                           capture_output=True, text=True, timeout=120)
    finally:
        src.unlink(missing_ok=True)
    if p.returncode or not f.is_file():
        raise FileNotFoundError(f"ffmpeg could not play {name}: {p.stderr.strip()[:200]}")


def _cue_hca(raw, cue):
    """The HCA of a cue in an .acb: cue -> sequence -> track -> synth -> waveform (its memory AWB id)."""
    import cri
    import struct
    acb = cri.read_utf(raw)
    t = {n: cri.read_utf(acb.get(0, n)) for n in ("CueNameTable", "CueTable", "SequenceTable", "TrackTable",
                                                    "TrackEventTable", "SynthTable", "WaveformTable")}
    idx = next((t["CueNameTable"].get(i, "CueIndex") for i in range(len(t["CueNameTable"].rows))
                if t["CueNameTable"].get(i, "CueName") == cue), None)
    if idx is None:
        raise KeyError(f"no sound {cue}")
    rtype, ref = t["CueTable"].get(idx, "ReferenceType"), t["CueTable"].get(idx, "ReferenceIndex")

    def synth_wave(si):
        items = bytes(t["SynthTable"].get(si, "ReferenceItems"))
        for k in range(0, len(items) - 3, 4):
            typ, i = struct.unpack_from(">HH", items, k)
            if typ == 1:
                return i
            if typ == 2:
                return synth_wave(i)
        return None
    wave = None
    if rtype == 1:
        wave = ref
    elif rtype == 2:
        wave = synth_wave(ref)
    elif rtype == 3:
        tracks = bytes(t["SequenceTable"].get(ref, "TrackIndex"))
        for k in range(0, len(tracks) - 1, 2):
            ev = t["TrackTable"].get(struct.unpack_from(">H", tracks, k)[0], "EventIndex")
            cmd, j = bytes(t["TrackEventTable"].get(ev, "Command")), 0
            while j + 3 <= len(cmd) and wave is None:
                code, size = struct.unpack_from(">HB", cmd, j)
                if code == 0x07D0 and size >= 4:
                    typ, i = struct.unpack_from(">HH", cmd, j + 3)
                    wave = i if typ == 1 else synth_wave(i) if typ == 2 else None
                j += 3 + size
            if wave is not None:
                break
    if wave is None:
        raise FileNotFoundError(f"the sound {cue} can't be played here")
    awb_id = t["WaveformTable"].get(wave, "MemoryAwbId")
    arc = cri.read_afs2(bytes(acb.get(0, "AwbFile")))
    return arc["files"][arc["ids"].index(awb_id)]


# ---------------------------------------------------------------------------- scenes

def scene_dir(mod_name):
    return w.mod_dir(mod_name) / "scenes"


def _read(mod_name):
    d = scene_dir(mod_name)
    out = {}
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            out[f.stem] = json.loads(f.read_text("utf-8"))
        except ValueError:
            out[f.stem] = {"title": f.stem, "lines": [], "broken": True}
    return out


def own_maps(mod_name):
    """The mod's own maps (not the game's): [{id, name}]."""
    if not mod_name:
        return []
    mod = w.load_mod(mod_name)
    base = {str(r["id"]) for r in w.base().table("mission")}
    text = w.world_text()
    idx = w.world_index("mission")
    return [{"id": int(r["id"]), "name": w.text_of(text, (idx.get(str(r["id"])) or {}).get("name")) or f"Map {r['id']}"}
            for r in mod["tables"].get("mission", []) if not r.get("_delete") and str(r["id"]) not in base]


def blank_line():
    return {"stage": [], "speaking": -1, "name": "", "radio": False, "shake": False, "background": None,
            "music": None, "sound": "", "effects": [], "text": [{"t": ""}]}


def get(mod_name, kind, eid):
    if not KEY.fullmatch(str(eid)):
        return game_get(mod_name, str(eid))
    sc = _read(mod_name).get(str(eid))
    if sc is None:
        raise KeyError(f"no scene {eid}")
    return dict(sc, kind="story", source="new", id=str(eid), name=sc.get("title") or str(eid), in_mod=True, in_base=False)


def new(kind, template=None):
    """A blank scene, or (template = a story file's name) the game's file to change."""
    if template:
        return game_get(None, str(template))
    return {"kind": "story", "source": "new", "id": "", "title": "", "name": "", "plays": [], "in_mod": False,
            "in_base": False, "lines": [dict(blank_line(), background="black", effects=["fade_in_black"])]}


# ---------------------------------------------------------------------------- the game's own story files

def titles():
    """{story file stem in lower case: what plays it, e.g. "Chapter title (after winning)"} from story_util."""
    if "titles" not in _MEM:
        text, out = w.world_text(), {}
        words = {"start": "before the battle", "first": "after winning", "end": "after winning", "mid": "during the battle",
                 "fail": "after losing"}
        for r in w.world_table("story_util"):
            t = re.sub(r"\s+", " ", w.text_of(text, r.get("title")) or "").strip()
            for k, word in words.items():
                for stem in str(r.get(k) or "").split(","):
                    if stem.strip() and t:
                        out.setdefault(stem.strip().lower(), f"{t} ({word})")
        _MEM["titles"] = out
    return _MEM["titles"]


def title_of(name):
    stem = name[:-4] if name.lower().endswith(".txt") else name
    return titles().get(stem.lower(), "")


def game_get(mod_name, name):
    """A game story file as scene lines (the mod's changed copy if it has one)."""
    import content
    content._check_name(name)
    original = content.originals()[name.lower()]
    f = content._story_file(mod_name, name) if mod_name else None
    raw = f.read_bytes() if f else original
    bgs = backgrounds()
    lines = [ss.parse_line(l, bgs) for l in mods.story_lines(raw)]
    if f:       # the game's text beside each changed line, for translating
        mine = [content._split(l) for l in mods.story_lines(raw)]
        theirs = [content._split(l) for l in mods.story_lines(original)]
        same = len(mine) == len(theirs)        # lines whose cues changed don't line up by cues: by place then
        for k, (line, now, was) in enumerate(zip(lines, mine, content._pairs(mine, theirs))):
            was = was or (theirs[k] if same else None)
            if was and was["text"] != now["text"]:
                line["original"] = re.sub(r"<[^<>]*>", "", was["text"]).replace("+", " ")
    shown = f.name if f else name
    return {"kind": "story", "source": "game", "id": shown, "name": shown[:-4] if shown.lower().endswith(".txt") else shown,
            "title": title_of(name), "in_mod": bool(f), "in_base": True, "lines": lines,
            "problems": mods.story_problems(raw)}


def game_save(mod_name, d):
    import content
    name = str(d.get("id") or "")
    content._check_name(name)
    bgs = backgrounds()
    out = []
    for n, line in enumerate(d.get("lines") or [], 1):
        if not isinstance(line, dict):
            continue
        line = {k: v for k, v in line.items() if k != "original"}
        try:
            out += ss.line_script(line, bgs)
        except ss.SceneError as e:
            raise ValueError(f"line {n}: {e}")
    if not out:
        raise ValueError("a story needs at least one line")
    with w.LOCK:
        problems = content.write_story(mod_name, name, "".join(x + "\r\n" for x in out))
        res = w.check_mod(mod_name)
        res["id"] = (content._story_file(mod_name, name) or content.story_dir(mod_name) / name).name
        res["problems"] = problems + res["problems"]
        return res


LINE_KEYS = ("effects", "choices", "choice_style", "branch", "correct", "fixed_chars", "pieces", "sep")


def _clean(d):
    """The stored form of a scene, checked against what the game has."""
    lines = []
    for n, l in enumerate(d.get("lines") or [], 1):
        if isinstance(l, dict) and l.get("locked") is not None:
            lines.append({"locked": str(l["locked"])})      # a line the game can't split, kept as written
            continue
        stage = [{"code": str(s["code"]), "face": max(0, int(s.get("face") or 0)), "marks": list(s.get("marks") or [])}
                 for s in (l.get("stage") or []) if s and s.get("code")]
        for s in stage:
            if s["code"] not in _known("portraits"):
                raise ValueError(f"line {n}: the game has no story picture {s['code']}")
        bg, music, snd = l.get("background") or None, l.get("music"), str(l.get("sound") or "")
        if bg and bg not in _known("backgrounds"):
            raise ValueError(f"line {n}: the game has no story background {bg}")
        if music not in (None, "") and music not in _known("music"):
            raise ValueError(f"line {n}: the game has no music {music}")
        if snd and snd != ss.STOP_LOOP and snd not in _known("sounds"):
            raise ValueError(f"line {n}: the game has no sound {snd}")
        speaking = int(l.get("speaking") if l.get("speaking") is not None else -1)
        shake = l.get("shake")
        line = {"stage": stage, "speaking": speaking if speaking in range(len(stage)) else -1,
                "name": str(l.get("name") or ""), "radio": bool(l.get("radio")),
                "shake": shake if isinstance(shake, str) and shake else bool(shake),
                "background": bg, "music": music if music is None else str(music), "sound": snd,
                "text": [r for r in l.get("text") or [] if isinstance(r, dict)]}
        line.update({k: l[k] for k in LINE_KEYS if l.get(k) not in (None, "", [])})
        lines.append(line)
    if not lines:
        raise ValueError("a scene needs at least one line")
    plays = [{"map": int(p["map"]), "when": p["when"]} for p in d.get("plays") or []
             if int(p.get("map") or 0) and p.get("when") in ss.WHEN]
    sc = {"title": str(d.get("title") or "").strip(), "plays": plays, "lines": lines}
    ss.script(sc, backgrounds())          # raises on anything the script can't hold
    return sc


def _free_key(mod_name):
    have = set(_read(mod_name))
    n = 1
    while f"scene{n}" in have:
        n += 1
    return f"scene{n}"


def _sync_rows(mod_name, mod, scenes):
    """The mod's story_util rows for its maps' scenes (one per map, kept on its id)."""
    own = {m["id"] for m in own_maps(mod_name)}
    hooks = {mid: v for mid, v in ss.hooks(scenes, mod_name).items() if mid in own}
    prefix = mod_name.lower() + "-"
    rows = mod["tables"].get("story_util", [])
    ours = [r for r in rows if any(str(r.get(k) or "").startswith(prefix) for k in ("start", "end", "fail"))]
    by_map = {int(str(r.get("mission_id") or "0").split(",")[0] or 0): r["id"] for r in ours}
    fresh = iter(w.free_ids("story_util", len(hooks), start=ROW_FROM))
    idx = w.world_index("mission")
    out = []
    for mid, moments in sorted(hooks.items()):
        rid = by_map.get(mid) or next(fresh)
        row = ss.story_util_row(mid, moments, idx.get(str(mid)) or {}, rid)
        out.append(w.strip_row(w.coerce_row("story_util", row), "story_util"))
    w.put_rows(mod, "story_util", out, remove_keys=[r["id"] for r in ours])


def as_text(d):
    """The scene's story file as text, for editing it directly."""
    lines = [{k: v for k, v in ln.items() if k != "original"} for ln in d.get("lines") or [] if isinstance(ln, dict)]
    return {"text": "\n".join(ss.script_lines({"lines": lines}, backgrounds()))}


def from_text(text):
    """A story file typed by hand back into lines, with what the game would have trouble with."""
    bgs, lines, problems = backgrounds(), [], []
    for n, raw in enumerate(str(text or "").replace("\r", "").split("\n"), 1):
        if not raw.strip():
            continue
        problems += [f"Line {len(lines) + 1}: {p}" for p in ss.check_line(raw, bgs)]
        lines.append(ss.parse_line(raw, bgs))
    return {"lines": lines, "problems": problems + ss.stage_warnings({"lines": lines})}


def export(d, how="text", notes=True):
    """A scene as a text file to share: {"name", "text"}. how "game": the game's story script (what the game reads);
    "text": the words as a play script (Name: line), with stage notes in [brackets] when notes is on."""
    lines = [{k: v for k, v in ln.items() if k != "original"} for ln in d.get("lines") or [] if isinstance(ln, dict)]
    title = str(d.get("title") or d.get("name") or d.get("id") or "story")
    safe = re.sub(r'[\\/:*?"<>|]+', "_", title).strip() or "story"
    if how == "game":
        return {"name": safe + ".txt", "text": "\r\n".join(ss.script_lines({"lines": lines}, backgrounds())) + "\r\n"}
    fx_names = {f["id"]: f["name"] for f in effect_codes()}
    credits = {c["id"]: c["name"] for c in credits_list()}

    def plain(runs):
        out = ""
        for r in runs or []:
            out += "\n" if r.get("br") or r.get("pause") else str(r.get("raw") or r.get("t") or "")
        return re.sub(r"<[^<>]*>", "", out).replace("+", "\n").strip()

    def effect_words(effects):
        out = []
        for e in effects or []:
            e = {"id": e} if isinstance(e, str) else e
            spec = ss.EFFECTS.get(e.get("id")) or ss.TEXT_EFFECTS.get(e.get("id"))
            if not spec or e.get("id") == "frame":         # the usual text box: not worth a note
                continue
            v = e.get("value")
            code = dict(v.get("pairs") or []).get("code") if isinstance(v, dict) else None
            word = spec[1] + (f": {fx_names.get(code, code)}" if code and e["id"].startswith("effect") else "")
            if e["id"] == "credits2" and isinstance(v, str):
                word += f": {credits.get(v, v)}"
            out.append(word)
        return out
    out, bg, music = [title, "=" * len(title), ""], None, None
    for ln in lines:
        if ln.get("locked") is not None:
            continue
        if notes:
            stage = [c for c in ln.get("stage") or [] if c and c.get("code")]
            if ln.get("background") and ln["background"] != bg:
                bg = ln["background"]
                out.append(f"[Background: {_pretty(bg)}]")
            if ln.get("music") is not None and ln.get("music") != music:
                music = ln["music"]
                out.append(f"[Music: {_pretty(music) if music else 'silence'}]")
            if ln.get("sound"):
                out.append("[Sound: " + ("a looping sound stops" if ln["sound"] == ss.STOP_LOOP else _pretty(ln["sound"].removeprefix("AVG_"))) + "]")
            if stage:
                out.append("[On stage: " + ", ".join(_portrait_name(c["code"]) for c in stage) + "]")
            fx = effect_words(ln.get("effects"))
            if fx:
                out.append("[" + ", ".join(fx) + "]")
            if ln.get("branch"):
                out.append(f"[Only after choice {ln['branch']}]")
        words = plain(ln.get("text"))
        name = str(ln.get("name") or "").strip()
        if words:
            body = words.replace("\n", "\r\n" + " " * (len(name) + 2 if name else 0))
            out.append(f"{name}: {body}" if name else body)
        for k, c in enumerate(ln.get("choices") or [], 1):
            out.append(f"  {k}) {re.sub(r'<[^<>]*>', '', str(c)).replace('+', ' ')}")
        out.append("")
    return {"name": safe + (" (text).txt" if notes else " (words).txt"), "text": "\r\n".join(out).rstrip() + "\r\n"}


def _portrait_name(code):
    return next((p["name"] for p in catalog()["portraits"] if p["id"] == code), code)


def save(mod_name, kind, d):
    if d.get("source") == "game":
        return game_save(mod_name, d)
    with w.LOCK:
        sc = _clean(d)
        key = str(d.get("id") or "")
        if not KEY.fullmatch(key):
            key = _free_key(mod_name)
        scenes = _read(mod_name)
        scenes[key] = sc
        try:
            ss.hooks(scenes, mod_name)
        except ss.SceneError as e:
            raise ValueError(str(e))
        mod = w.load_mod(mod_name)
        d_ = scene_dir(mod_name)
        d_.mkdir(parents=True, exist_ok=True)
        (d_ / f"{key}.json").write_text(json.dumps(sc, ensure_ascii=False, indent=1) + "\n", "utf-8")
        _sync_rows(mod_name, mod, scenes)
        w.save_mod(mod_name, mod)
        res = w.check_mod(mod_name)
        res["problems"] = ss.stage_warnings(sc) + res["problems"]
        res["id"] = key
        return res


def delete(mod_name, kind, eid):
    if not KEY.fullmatch(str(eid)):
        import content
        return content.delete(mod_name, "story", eid)      # the game's file goes back to the game's own
    with w.LOCK:
        f = scene_dir(mod_name) / f"{eid}.json"
        if KEY.fullmatch(str(eid)) and f.is_file():
            f.unlink()
        mod = w.load_mod(mod_name)
        _sync_rows(mod_name, mod, _read(mod_name))
        w.save_mod(mod_name, mod)
        return w.check_mod(mod_name)


WHEN_WORDS = {"start": "before", "end": "after winning", "fail": "after losing"}


def summary(mod_name, mod, files=()):
    """The sidebar's story entries: new scenes, then the game's files the mod changes (content.summary's)."""
    maps = {m["id"]: m["name"] for m in own_maps(mod_name)}
    out = []
    for key, sc in _read(mod_name).items():
        where = ", ".join(f"{WHEN_WORDS[p['when']]} {maps.get(p['map'], p['map'])}" for p in sc.get("plays") or []
                          if p.get("when") in WHEN_WORDS)
        out.append({"id": key, "show": sc.get("title") or key, "name": where or "not played yet"})
    return out + [dict(f, name=title_of(f["id"]) or "the game's story, changed") for f in files]


def owned_rows(mod_name, mod):
    """story_util rows written for scenes (shown with them, not as raw rows)."""
    prefix = mod_name.lower() + "-"
    return {f"story_util:{r['id']}" for r in mod["tables"].get("story_util", [])
            if any(str(r.get(k) or "").startswith(prefix) for k in ("start", "end", "fail"))}
