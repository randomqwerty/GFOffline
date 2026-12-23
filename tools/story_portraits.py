"""Story portraits for units the game's story never shows: new AVGPicPrefabs/<code>.prefab entries pointing at
art the game already has, so nothing is copied.

The client loads a story character from AVGPicPrefabs/<code>.prefab (AVGPicController.UpdatePic; <code>_HE.prefab
first with the HE art setting): a GameObject with an Image and a DialoguePicHolder, whose pic list holds the faces
(Sprites) and picAlpha their textures. The game's own prefabs already point at the units' regular art in their art
bundles (AVGPicPrefabs/M4A1: pic_M4A1, pic_M4A1_D, pic_M4A1_530 from character_m4a1[_530]), and the resource config
lists those pictures' hashCodes in the prefab's hasCodes, which is how the client knows which bundles to load.

One prefab per look the game's prefabs don't show (plan()):
  T-Dolls and Coalition units  <look> = the code or a skin's look code (M4A1_4505, Excutioner_Halloween):
                               Assets/Characters/<look>/Pic/pic_<look>.png and _D (damaged), for Coalition units
                               pic_<look>_LL.png and _LL_1; the _HE prefab uses Pic_HE/ where the look has it
  Fairies                      Fairy_<code>: Pics/Fairy/<code>_<n>.png, one face per stage, <code>_<n>_Alpha.png
HOCs get none: their only sprite is a wide banner scene, which the story shows as a rectangle.
A look counts as shown when an existing prefab is named after it or lists its picture.

build() writes them all into one bundle (BUNDLE, build/FILE) made from the M4A1 prefab's objects; add_entries()
declares it in the resource config. A picture whose bundle is not on this computer (a _nom bundle fetched only with
the NORMAL art setting) is left out; a look with no picture left gets no prefab.
"""
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import custom_art  # noqa: E402
from gfserver import stc  # noqa: E402

DABAO = "Assets/Resources/DaBao/"
AVG = DABAO + "AVGPicPrefabs/"
BUNDLE = "avgpicprefabs_gfmodstory"
FILE = "gfmodstory.ab"
LIST_FILE = ROOT / "build" / "story_portraits.json"
INDEX_FILE = ROOT / "build" / "story_portraits_index.json"
DONOR = ("avgpicprefabs_gunm4", AVG + "M4A1.prefab")
SCALE = {"unit": 1.4, "fairy": 1.0}       # orderScale: the game's 1.4 for a doll's regular art


def _assets(tree):
    """{pathKey lower: (entry, asset)} of the resource config."""
    return {a["pathKey"].lower(): (e, a) for sec in custom_art._sections(tree) for e in tree[sec] for a in e["assetAllRes"]}


def _codes(table):
    return sorted({str(r.get("code") or "") for r in stc.table(table)} - {""}, key=str.lower)


def plan(tree=None):
    """[{"code", "kind", "unit", "skin": look suffix or "", "faces": [{"path", "alpha"}], "he": [...] }] for every
    look no game prefab shows (see the module notes). Paths are config pathKeys."""
    tree = tree or custom_art._config_tree()
    assets = _assets(tree)
    shown_names = {p[len(AVG.lower()):-len(".prefab")] for p in assets if p.startswith(AVG.lower()) and p.endswith(".prefab")}
    shown = {c for p, (e, a) in assets.items() if p.startswith(AVG.lower()) for c in a["hasCodes"]}

    def has(path):
        return path.lower() in assets

    def free(path):
        return has(path) and assets[path.lower()][1]["hashCode"] not in shown

    out, taken = [], set(shown_names)
    looks = {}
    pat = re.compile(r"assets/characters/([^/]+)/pic/pic_\1(_ll)?\.png")
    for p in assets:
        m = pat.fullmatch(p)
        if m and (m.group(1) not in looks or not m.group(2)):
            key = assets[p][1]["pathKey"]
            # the look and its folder as the config spells them; Coalition art is pic_<look>_LL (and _LL_1)
            looks[m.group(1)] = (key.split("/")[2], "/".join(key.split("/")[:4]), ("_LL", "_LL_1") if m.group(2) else ("", "_D"))
    units = {}
    for kind, table in (("coalition", "sangvis"), ("doll", "gun")):     # a code in both is a doll
        units.update({u.lower(): (kind, u) for u in _codes(table)})
    for low, (look, folder, suffixes) in sorted(looks.items()):
        # the longest unit code it starts with: M4A1_NPC belongs to M4A1_NPC, not to M4A1
        owner = max((u for u in units if low == u or low.startswith(u + "_")), key=len, default=None)
        if owner is None or low in taken:
            continue
        kind, unit = units[owner]
        base = f"{folder}/pic_{look}"
        if not free(base + suffixes[0] + ".png"):
            continue
        faces = [{"path": base + s + ".png", "alpha": None} for s in suffixes if has(base + s + ".png")]
        he = f"{folder}_HE/pic_{look}"
        he_faces = [{"path": he + s + ".png", "alpha": None} for s in suffixes if has(he + s + ".png")]
        taken.add(low)
        out.append({"code": look, "kind": kind, "unit": unit, "skin": look[len(unit) + 1:], "faces": faces,
                    "he": he_faces, "scale": SCALE["unit"]})
    for code in _codes("fairy"):
        name = f"Fairy_{code}"
        if name.lower() in taken:
            continue
        stages = sorted((int(m.group(1)), assets[p][1]["pathKey"]) for p in assets
                        if (m := re.fullmatch(rf"{re.escape(DABAO.lower())}pics/fairy/{re.escape(code.lower())}_(\d+)\.png", p)))
        faces = [{"path": path, "alpha": path[:-4] + "_Alpha.png" if has(path[:-4] + "_Alpha.png") else None}
                 for _, path in stages if free(path)]
        if faces:
            taken.add(name.lower())
            out.append({"code": name, "kind": "fairy", "unit": code, "skin": "", "faces": faces, "he": [], "scale": SCALE["fairy"]})
    return out


# ---------------------------------------------------------------------------- reading the art bundles

def _index(entries, find):
    """{bundle name: {"cab", "objects": {path lower: {"Sprite": id, "Texture2D": id, "name"}}}} of the given config
    entries' bundles on this computer, kept in INDEX_FILE by file hash (bundles are large to open)."""
    import UnityPy
    try:
        cache = json.loads(INDEX_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        cache = {}
    out, changed = {}, False
    for e in entries:
        name = e["assetBundleName"]
        key = f"{e['resname']}|{e.get('fileHash', '')}"
        if key in cache:
            out[name] = cache[key]
            continue
        path = find(e["resname"] + ".ab")
        if path is None:
            continue
        env = UnityPy.load(str(path))
        cab = next(k for k in env.file.files if "." not in k)
        sf = env.file.files[cab]
        ab = next(o for o in env.objects if o.type.name == "AssetBundle").read_typetree()
        objs = {}
        for p, info in ab["m_Container"]:
            o = sf.objects.get(info["asset"]["m_PathID"])
            if o is not None and o.type.name in ("Sprite", "Texture2D"):
                d = objs.setdefault(p.lower(), {})
                d[o.type.name] = o.path_id
                d["name"] = o.peek_name() or d.get("name", "")
        cache[key] = out[name] = {"cab": cab.lower(), "objects": objs}
        changed = True
    if changed:
        INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
        INDEX_FILE.write_text(json.dumps(cache), "utf-8")
    return out


def _resolve(faces, assets, index):
    """The faces whose pictures are on this computer: [{"name", "cab", "sprite", "tex", "hash"}]."""
    out = []
    for f in faces:
        e, a = assets[f["path"].lower()]
        got = (index.get(e["assetBundleName"]) or {}).get("objects", {}).get(f["path"].lower())
        if not got or "Sprite" not in got:
            continue
        face = {"name": got["name"], "cab": index[e["assetBundleName"]]["cab"], "sprite": got["Sprite"],
                "tex": got.get("Texture2D"), "tex_cab": index[e["assetBundleName"]]["cab"], "hash": [a["hashCode"]],
                "bundle": e["assetBundleName"]}
        if f.get("alpha"):
            ea, aa = assets[f["alpha"].lower()]
            alpha = (index.get(ea["assetBundleName"]) or {}).get("objects", {}).get(f["alpha"].lower())
            if alpha and "Texture2D" in alpha:
                face.update(tex=alpha["Texture2D"], tex_cab=index[ea["assetBundleName"]]["cab"])
                face["hash"].append(aa["hashCode"])
        if face["tex"] is None:
            continue
        out.append(face)
    return out


# ---------------------------------------------------------------------------- the bundle

def _pid(*parts):
    return int.from_bytes(hashlib.md5("/".join(parts).encode()).digest()[:8], "little", signed=True)


def _ext(template, cab):
    x = copy.copy(template)
    x.path = f"archive:/{cab}/{cab}"
    return x


def make_bundle(data, prefabs):
    """The bytes of BUNDLE: the donor bundle (data) cut down to the M4A1 prefab's objects, copied once per prefab
    [{"code", "faces", "scale"}] with its picture list pointing at the faces' sprites and textures."""
    import UnityPy
    env = UnityPy.load(data)
    cab_old = next(k for k in env.file.files if "." not in k)
    sf = env.file.files[cab_old]
    ab_obj = next(o for o in env.objects if o.type.name == "AssetBundle")
    tree = ab_obj.read_typetree()
    root = dict(tree["m_Container"])[DONOR[1].lower()]["asset"]["m_PathID"]
    # the prefab's own objects: the GameObject and its components (it has no children)
    go = sf.objects[root]
    comps = [c["component"]["m_PathID"] for c in go.read_typetree()["m_Component"]]
    parts = {"go": go}
    for pid in comps:
        o = sf.objects[pid]
        t = o.read_typetree()
        role = o.type.name if o.type.name != "MonoBehaviour" else ("holder" if "pic" in t else "image")
        parts[role] = o
    scripts = {p for o in parts.values() for f, p in (lambda r: (custom_art._refs(o.read_typetree(), r), r)[1])([])
               if f == 0 and p in sf.objects and sf.objects[p].type.name == "MonoScript"}
    template = sf.externals[0]
    cabs, externals = {}, []

    def fid(cab):
        if cab not in cabs:
            externals.append(_ext(template, cab))
            cabs[cab] = len(externals)
        return cabs[cab]
    new_objs, container, preload = {}, [], []
    for pf in prefabs:
        ids = {role: _pid(BUNDLE, pf["code"], role) for role in parts}
        old_to_new = {o.path_id: ids[role] for role, o in parts.items()}

        def remap(node):
            if isinstance(node, dict):
                if "m_FileID" in node and "m_PathID" in node:
                    if node["m_FileID"] == 0 and node["m_PathID"] in old_to_new:
                        return dict(node, m_PathID=old_to_new[node["m_PathID"]])
                    return node
                return {k: remap(v) for k, v in node.items()}
            if isinstance(node, list):
                return [remap(v) for v in node]
            return node
        faces = pf["faces"]
        refs = []
        for role, o in parts.items():
            t = remap(o.read_typetree())
            if role == "go":
                t["m_Name"] = pf["code"]
            elif role == "image":
                t["m_Sprite"] = {"m_FileID": fid(faces[0]["cab"]), "m_PathID": faces[0]["sprite"]}
            elif role == "holder":
                t["pic"] = [{"m_FileID": fid(f["cab"]), "m_PathID": f["sprite"]} for f in faces]
                t["picAlpha"] = [{"m_FileID": fid(f["tex_cab"]), "m_PathID": f["tex"]} for f in faces]
                t["orderScale"] = [{"picname": f["name"], "scale": float(pf["scale"]), "avgOffset": {"x": 0.0, "y": 0.0}} for f in faces]
                t["imageName"] = ""
            n = copy.copy(o)
            n.path_id = ids[role]
            n.save_typetree(t)
            new_objs[n.path_id] = n
            custom_art._refs(t, refs)
        deps = [{"m_FileID": 0, "m_PathID": p} for p in sorted(set(ids.values()) | scripts)]
        deps += [{"m_FileID": f, "m_PathID": p} for f, p in sorted({r for r in refs if r[0]})]
        path = (AVG + pf["code"] + ".prefab").lower()
        container.append((path, {"preloadIndex": len(preload), "preloadSize": len(deps),
                                 "asset": {"m_FileID": 0, "m_PathID": ids["go"]}}))
        preload += deps
    keep = {ab_obj.path_id} | scripts
    for pid in [p for p in sf.objects if p not in keep]:
        del sf.objects[pid]
    sf.objects.update(new_objs)
    sf.externals = externals
    tree["m_Container"] = sorted(container, key=lambda c: c[0])
    tree["m_PreloadTable"] = preload
    tree["m_Name"] = tree["m_AssetBundleName"] = BUNDLE
    tree["m_Dependencies"] = []
    ab_obj.save_typetree(tree)
    env.file.files = custom_art._cab_files(env, custom_art._cab(BUNDLE))
    return env.file.save(packer="original")


def build(out_dir=None, find=custom_art._find_original, tree=None, log=print):
    """Write BUNDLE into out_dir (build/) and LIST_FILE. Returns {file: bundle} (empty when nothing is made)."""
    tree = tree or custom_art._config_tree()
    out_dir = Path(out_dir or ROOT / "build")
    assets = _assets(tree)
    looks = plan(tree)
    wanted = {assets[f[k].lower()][0]["assetBundleName"]: assets[f[k].lower()][0]
              for lk in looks for f in lk["faces"] + lk["he"] for k in ("path", "alpha") if f.get(k)}
    index = _index(list(wanted.values()), find)
    prefabs, listing = [], []
    for lk in looks:
        normal = _resolve(lk["faces"], assets, index)
        he = _resolve(lk["he"], assets, index)
        for code, faces in ((lk["code"], normal or he), (lk["code"] + "_HE", he)):
            if not faces or (code.endswith("_HE") and not lk["he"]):
                continue
            prefabs.append({"code": code, "faces": faces, "scale": lk["scale"]})
            listing.append({"code": code, "kind": lk["kind"], "unit": lk["unit"], "skin": lk["skin"],
                            "faces": [f["name"] for f in faces], "has": sorted({h for f in faces for h in f["hash"]}),
                            "bundles": sorted({f["bundle"] for f in faces})})
    if not prefabs:
        LIST_FILE.unlink(missing_ok=True)
        return {}
    donor = next(e for sec in custom_art._sections(tree) for e in tree[sec] if e["assetBundleName"] == DONOR[0])
    src = find(donor["resname"] + ".ab")
    if src is None:
        log("  story portraits: the game's story pictures are not on this computer (press Set up in the launcher)")
        return {}
    data = make_bundle(Path(src).read_bytes(), prefabs)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / FILE).write_bytes(data)
    LIST_FILE.parent.mkdir(parents=True, exist_ok=True)
    LIST_FILE.write_text(json.dumps({"bundle": BUNDLE, "file": FILE, "donor": DONOR[0], "prefabs": listing}, indent=1), "utf-8")
    skipped = len(looks) - len({p["code"] for p in prefabs if not p["code"].endswith("_HE")})
    log(f"  story portraits: {sum(not p['code'].endswith('_HE') for p in prefabs)} new story characters"
        + (f" ({skipped} left out: their pictures are not on this computer)" if skipped else ""))
    return {FILE: BUNDLE}


def listed():
    try:
        return json.loads(LIST_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def add_entries(tree, listing=None, out_dir=None):
    """Declare BUNDLE in a resource config typetree, from the donor's entry: one asset per prefab, its hasCodes the
    pictures it shows. Returns the entries added."""
    listing = listed() if listing is None else listing
    if not listing or not listing.get("prefabs"):
        return []
    if any(e["assetBundleName"] == BUNDLE for sec in custom_art._sections(tree) for e in tree[sec]):
        return []
    sec, donor = next((sec, e) for sec in custom_art._sections(tree) for e in tree[sec] if e["assetBundleName"] == listing["donor"])
    code = 2 + max(a["hashCode"] for s in custom_art._sections(tree) for e in tree[s] for a in e["assetAllRes"])
    e = json.loads(json.dumps({k: v for k, v in donor.items() if k != "assetAllRes"}))
    e.update(assetBundleName=BUNDLE, resname=FILE[:-3], sizeOriginal=0, sizeCompress=0, assetAllRes=[])
    f = Path(out_dir or ROOT / "build") / FILE
    if f.is_file():
        raw = f.read_bytes()
        sha = hashlib.sha1(raw).hexdigest().upper()
        e["fileHash"] = "-".join(sha[i:i + 2] for i in range(0, len(sha), 2))
        e["fileHashs"] = [e["fileHash"]]
        e["hashString"] = hashlib.md5(raw).hexdigest()
    for p in listing["prefabs"]:
        e["assetAllRes"].append({"pathKey": f"{AVG}{p['code']}.prefab", "resName": f"{p['code']}.prefab", "abName": BUNDLE,
                                 "prefabName": "", "hashCode": code, "packing": 0, "hasCodes": list(p["has"])})
        code += 2
    tree[sec].append(e)
    return [e]
