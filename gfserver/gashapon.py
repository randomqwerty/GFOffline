"""The dorm Gashapon (furniture and costume lottery) and the black card exchange.

The pools and prizes are server data, from a recorded Dorm/gasha reply (data/gasha.json, shipped;
else data/responses/Dorm/gasha.json): activity_list (pools: price_1 / price_10 in tokens, item 41,
start_time / end_time; type 2 pools are limited and have exchange tickets) and reward_list
(prizes: item_type 1 furniture / 2 gift item, pool "<gasha ids>", exchange_cost tickets,
blackcard_exchange_cost black cards).
Reply formats (from the client's handlers):
  Dorm/gasha {} -> {"activity_list", "reward_list", "gasha_exchange_list": [{"gasha_id",
      "exchange_tickets"}]} (RequestGashaData)
  Dorm/gasha_draw {"gasha_id", "type", "draw_type": 1 | 10} -> {"furniture": [{"id": prize id,
      "dorm_with_user_id"}], "cosmetic": [gift ids], "decompose": [], "exchange_tickets"}
      (GashaponController$$RequestDrawRewardHandle: takes the tokens and adds the gifts itself)
  Dorm/gasha_exchange {"gasha_id", "type", "id": prize id} -> {"dorm_with_user_id",
      "exchange_tickets"} (RequestExchangeRewardHandle)
  Dorm/black_exchange_list {} -> {"list": prizes that can be bought with black cards}
  Dorm/black_exchange {"id"} -> {"dorm_with_user_id"} (RequestExchangeBlackCard: black cards,
      item 43, or BlackCardpiece_Num pieces, item 54, for each card short)
  Dorm/composeBlackCard {} -> {"compose_num"} (RequestComposeBlackCard: pieces into cards)
Recorded (2026-11-10, limited pool 85, seven 10-draws): a 10-draw gives 11 prizes and 11
exchange tickets; the prizes come back cheapest tier first, gift prizes (item_type 2) in the
"furniture" list without a dorm_with_user_id ("cosmetic" stayed empty). Each 10-draw also had one
"decompose" entry {"cosmetic_item", "decompose_list": [{"gift_id": 100001-100003, "num": "1"}]}
whose cosmetic_item isn't a prize, furniture or skin id: not reproduced (UNKNOWN).
APPROXIMATION: the draw rates are server-side. A prize's weight follows its tier, its exchange
cost (DRAW_WEIGHTS, fitted to the 77 recorded prizes: cost 0 ~56%, 20 ~30%, 50 ~9%, the 100+
outfits ~3%); a single draw gives one prize and one ticket.
"""
import json
import random
import threading
import time
from functools import lru_cache

from . import config, quests, squads

TOKEN, BLACK_CARD, BLACK_PIECE = "41", "43", "54"
FURNITURE, GIFT = "1", "2"
LIMITED = "2"
TEN_DRAW_PRIZES = 11       # recorded: 11 prizes and 11 tickets per 10-draw
# weight of one prize by its exchange_cost (tier): fitted to the recorded draws of pool 85
DRAW_WEIGHTS = ((0, 3.3), (20, 1.5), (50, 0.55), (100, 0.4))


def _weight(prize):
    cost, w = int(prize.get("exchange_cost") or 0), DRAW_WEIGHTS[0][1]
    for at, weight in DRAW_WEIGHTS:
        if cost >= at:
            w = weight
    return w


@lru_cache(maxsize=1)
def _recorded():
    for path in (config.ROOT / "data" / "gasha.json", config.RESPONSES_DIR / "Dorm" / "gasha.json"):
        try:
            return json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            pass
    return {}


def _recorded_pool(pid):
    return next((a for a in _recorded().get("activity_list") or [] if str(a["id"]) == str(pid)), {})


def _pools(now):
    chosen = _chosen()
    if chosen:
        pools = _rerun(chosen, now)
    else:
        pools = {str(a["id"]): a for a in _recorded().get("activity_list") or []
                 if int(a.get("start_time") or 0) <= now <= int(a.get("end_time") or 1 << 40)}
    for pid, a in _collab_pools(len(pools)).items():
        pools.setdefault(pid, a)
    return {pid: _with_banner(pid, a) for pid, a in pools.items()}


COLLAB_END = 2100057600


@lru_cache(maxsize=1)
def collab_pool_ids():
    """Pools whose costumes are for collab dolls (45: VA-11 HALL-A)."""
    from . import paid_shop
    out = set()
    for r in _recorded().get("reward_list") or []:
        if str(r["item_type"]) == GIFT and paid_shop.gives_collab_skin(r["item_id"]):
            out |= {int(x) for x in str(r["pool"]).split(",") if x.strip().isdigit()}
    return sorted(out - {0})


def _collab_pools(n):
    """With the collab_events mod built, the collab pools stay open (made as _rerun makes a picked pool)."""
    from . import paid_shop
    if not paid_shop.collab_on():
        return {}
    recorded = {int(a["id"]): a for a in _recorded().get("activity_list") or []}
    out = {}
    for i, pid in enumerate(collab_pool_ids()):
        a = dict(recorded.get(pid) or {"id": str(pid), "name": f"gasha-{10000000 + pid}", "type": LIMITED,
                                       "banner": PLACEHOLDER.format(pid), "preview": "1", "price_1": "6",
                                       "price_10": "60", "rotate_switch": ""})
        a.update(start_time=0, end_time=COLLAB_END, sort=str(n + i + 2))
        out[str(pid)] = a
    return out


def _with_banner(pid, pool):
    """The pool, its banner swapped for the placeholder when the picture wasn't archived (the client shows
    "download failed" for a missing one)."""
    from . import config
    banner = str(pool.get("banner") or "")
    if banner and not banner.startswith(BANNER_PREFIX) and not (config.ARCHIVE_DIR / "cdn" / "image" / banner).is_file():
        return dict(pool, banner=PLACEHOLDER.format(pid))
    return pool


def _chosen():
    """The pools picked in the launcher's Events tab (client_settings skin_gachas), with when they were picked."""
    from . import client_settings
    try:
        s = client_settings.load()
    except client_settings.SettingsError:
        return None
    return (s["skin_gachas"], int(s.get("skin_gachas_start") or 0)) if s["skin_gachas"] else None


def pool_ids():
    """Every pool the recorded prize list has prizes for, by id (the launcher's list)."""
    out = set()
    for r in _recorded().get("reward_list") or []:
        out |= {int(x) for x in str(r["pool"]).split(",") if x.strip().isdigit()}
    return sorted(out - {0})


BANNER_PREFIX = "gfoffline_gasha"
PLACEHOLDER = BANNER_PREFIX + "art_{}.png"   # served by app.py: the pool's costumes and title (placeholder_banner)
PLACEHOLDER_SIZE = (1024, 440)


def pool_skins(pid, text):
    """[(costume, doll)] given by a pool: its gift prizes that are costumes (gift_item.skin)."""
    from . import stc
    gifts = {int(r["id"]): r for r in stc.table("gift_item")}
    skins = {int(r["id"]): r for r in stc.table("skin")}
    guns = {int(r["id"]): r for r in stc.table("gun")}
    out = []
    for r in _recorded().get("reward_list") or []:
        if str(r["item_type"]) != GIFT or str(pid) not in str(r["pool"]).split(","):
            continue
        g = gifts.get(int(r["item_id"])) or {}
        sk = skins.get(int(g.get("skin") or 0))
        if sk:
            doll = guns.get(int(sk.get("fit_gun") or 0)) or {}
            name = lambda key: text.get(str(key or ""), "").replace("//c", ",")     # the game's text escapes commas
            out.append((name(sk["name"]) or str(sk["id"]), name(doll.get("name"))))
    return out


def _costume_codes(pid):
    """[(doll code, costume id)] of a pool's costumes."""
    from . import stc
    gifts = {int(r["id"]): r for r in stc.table("gift_item")}
    skins = {int(r["id"]): r for r in stc.table("skin")}
    guns = {int(r["id"]): r for r in stc.table("gun")}
    out = []
    for r in _recorded().get("reward_list") or []:
        if str(r["item_type"]) != GIFT or str(pid) not in str(r["pool"]).split(","):
            continue
        sk = skins.get(int((gifts.get(int(r["item_id"])) or {}).get("skin") or 0))
        code = (guns.get(int((sk or {}).get("fit_gun") or 0)) or {}).get("code")
        if code and (code, int(sk["id"])) not in out:
            out.append((code, int(sk["id"])))
    return out


def _bundles():
    """{asset bundle name: file name} from the archived resource config."""
    from . import config
    import UnityPy
    meta = json.loads((config.ARCHIVE_DIR / "resconfig.json").read_text("utf-8"))
    tree = next(o for o in UnityPy.load(str(config.ARCHIVE_DIR / meta["file"])).objects
                if o.type.name == "MonoBehaviour").read_typetree()
    return {e["assetBundleName"].lower(): e["resname"] + ".ab"
            for sec in ("BaseAssetBundles", "AddAssetBundles") for e in tree.get(sec) or []}


def _portrait(code, skin, bundles):
    """A costume's full picture (PIL RGBA) from the game's art bundles, or None."""
    from . import config
    import UnityPy
    want = f"pic_{code}_{skin}".lower()
    for suffix in ("_he", ""):
        fname = bundles.get(f"character_{code.lower()}_{skin}{suffix}")
        if not fname:
            continue
        hits = config.original_bundles(fname)
        path = hits[0] if hits else config.pc_dir(config.GAME_DIR) / fname
        if not path.is_file():
            continue
        for obj in UnityPy.load(str(path)).objects:
            if obj.type.name == "Texture2D":
                tex = obj.read()
                if tex.m_Name.lower() == want:
                    return tex.image.convert("RGBA")
    return None


def _font(size):
    from PIL import ImageFont
    for face in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(face, size)
        except OSError:
            continue
    return ImageFont.load_default()


def placeholder_banner(name):
    """PNG bytes of the banner for PLACEHOLDER names, else None: the pool's costumes (from the game's art bundles,
    up to four) side by side, and its title. The original banners are gone from the game's CDN."""
    import io
    import re
    m = re.fullmatch(PLACEHOLDER.replace("{}", r"(\d+)").replace(".", r"\."), name)
    if not m:
        return None
    from PIL import Image, ImageDraw
    from . import game_text
    pid = int(m.group(1))
    try:
        title = (game_text.load().get(f"gasha-{10000000 + pid}") or f"Pool {pid}").replace("//c", ",")
    except Exception:
        title = f"Pool {pid}"
    W, H = PLACEHOLDER_SIZE
    img = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(img)
    for y in range(H):                                   # dark blue to near black
        t = y / H
        draw.line([(0, y), (W, y)], fill=(int(38 - 24 * t), int(48 - 30 * t), int(72 - 44 * t)))
    pictures = []
    try:
        codes = _costume_codes(pid)[:4]
        bundles = _bundles() if codes else {}
        pictures = [p for p in (_portrait(c, s, bundles) for c, s in codes) if p is not None]
    except Exception:                                    # no archive or art: title only
        pictures = []
    band = 84
    if pictures:
        col = W / len(pictures)
        for i, pic in enumerate(pictures):
            box = pic.getbbox() or (0, 0) + pic.size
            fig = pic.crop(box)
            scale = (H * 1.35) / fig.height             # head and body down to the hips
            fig = fig.resize((max(1, int(fig.width * scale)), max(1, int(fig.height * scale))), Image.LANCZOS)
            if fig.width > col * 1.6:                    # very wide pictures: keep the middle
                x0 = int((fig.width - col * 1.6) / 2)
                fig = fig.crop((x0, 0, x0 + int(col * 1.6), fig.height))
            x = int(col * i + col / 2 - fig.width / 2)
            img.paste(fig, (x, 6), fig)
    shade = Image.new("RGBA", (W, band), (0, 0, 0, 170))
    img.paste(shade, (0, H - band), shade)
    font = _font(46)
    while font.size > 20 and draw.textlength(title, font=font) > W - 40:
        font = _font(font.size - 2)
    bb = draw.textbbox((0, 0), title, font=font)
    draw.text(((W - (bb[2] - bb[0])) / 2 - bb[0], H - band + (band - (bb[3] - bb[1])) / 2 - bb[1]), title,
              fill="white", font=font)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


_DRAWING = threading.Lock()


def banner_file(name):
    """build/banners/<name>: the drawn banner of a PLACEHOLDER name, drawn on first use (a few seconds)."""
    path = config.ROOT / "build" / "banners" / name
    with _DRAWING:
        if not path.is_file():
            png = placeholder_banner(name)
            if png:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(png)
    return path


def _draw_ahead(pools):
    """Draws the offered pools' banners in the background, so the client's download doesn't wait for them."""
    names = [str(a.get("banner")) for a in pools if str(a.get("banner") or "").startswith(BANNER_PREFIX)]
    missing = [n for n in names if not (config.ROOT / "build" / "banners" / n).is_file()]
    if missing:
        threading.Thread(target=lambda: [banner_file(n) for n in missing], daemon=True).start()


def _rerun(chosen, now):
    """The permanent pools and the picked ones, open for RERUN_DAYS from when they were picked. A pool with no
    recorded activity entry gets one like the recorded limited pools; its banner is a placeholder with its title
    (PLACEHOLDER: the old banners aren't archived) and its title the game's own (gasha-<10000000 + id>)."""
    from .client_settings import RERUN_DAYS
    ids, start = chosen
    start = start or now
    recorded = {int(a["id"]): a for a in _recorded().get("activity_list") or []}
    permanent = [a for a in recorded.values() if str(a.get("type")) != LIMITED]
    out = {str(a["id"]): a for a in permanent}
    for n, pid in enumerate(ids):
        if str(pid) in out:
            continue
        a = dict(recorded.get(pid) or {"id": str(pid), "name": f"gasha-{10000000 + pid}", "type": LIMITED, "banner": PLACEHOLDER.format(pid),
                                       "preview": "1", "price_1": "6", "price_10": "60", "rotate_switch": ""})
        a.update(start_time=start, end_time=start + RERUN_DAYS * 86400 - 1, sort=str(n + 2))
        if a["start_time"] <= now <= a["end_time"]:
            out[str(pid)] = a
    return out


def _prizes():
    return {str(r["id"]): r for r in _recorded().get("reward_list") or []}


def _tickets(state):
    return state.setdefault("gasha_exchange_info", {})


def index(state, body, now=None):
    now = int(now or time.time())
    rec = _recorded()
    pools = list(_pools(now).values())
    _draw_ahead(pools)
    return {"activity_list": pools, "reward_list": rec.get("reward_list") or [],
            "gasha_exchange_list": [{"gasha_id": g, "exchange_tickets": str(n)} for g, n in sorted(_tickets(state).items())]}


def _give(state, prize):
    """Add one prize to the save; returns (furniture record id or 0, item id)."""
    from . import account
    if str(prize["item_type"]) == FURNITURE:
        pieces = account.furniture(state)
        rec = {"id": str(max((int(f["id"]) for f in pieces), default=0) + 1), "dorm": "0",
               "furniture_id": str(prize["item_id"]), "x": "0", "y": "0"}
        pieces.append(rec)
        return int(rec["id"]), int(prize["item_id"])
    quests.grant(state, {"gift": f"{prize['item_id']}-1"})
    return 0, int(prize["item_id"])


def draw(state, body, now=None, rng=random):
    body, now = body or {}, int(now or time.time())
    pool = _pools(now).get(str(body.get("gasha_id")))
    n = 10 if int(body.get("draw_type") or 1) == 10 else 1
    if pool is None:
        return None
    price = int(pool["price_10" if n == 10 else "price_1"])
    if int(squads._item(state, TOKEN)["number"]) < price:
        return None
    squads._spend(state, TOKEN, price)
    quests.record(state, "consume_furniture_coin", price)
    choices = [p for p in _prizes().values() if str(pool["id"]) in str(p["pool"]).split(",")]
    if not choices:
        return None
    count = TEN_DRAW_PRIZES if n == 10 else 1
    drawn = rng.choices(choices, weights=[_weight(p) for p in choices], k=count)
    drawn.sort(key=lambda p: (int(p.get("exchange_cost") or 0), int(p["id"])))
    reply = {"furniture": [], "cosmetic": [], "decompose": []}
    for prize in drawn:
        rec, _ = _give(state, prize)
        reply["furniture"].append({"id": int(prize["id"]), "dorm_with_user_id": rec} if rec else {"id": int(prize["id"])})
    tickets = _tickets(state)
    if str(pool.get("type")) == LIMITED:
        tickets[str(pool["id"])] = int(tickets.get(str(pool["id"])) or 0) + count
    reply["exchange_tickets"] = int(tickets.get(str(pool["id"])) or 0)
    return reply


def exchange(state, body):
    body = body or {}
    gid, prize = str(body.get("gasha_id")), _prizes().get(str(body.get("id")))
    tickets = _tickets(state)
    if prize is None or not int(prize.get("is_exchange") or 0) or gid not in str(prize["pool"]).split(","):
        return None
    cost = int(prize.get("exchange_cost") or 0)
    if int(tickets.get(gid) or 0) < cost:
        return None
    tickets[gid] = int(tickets.get(gid) or 0) - cost
    rec, _ = _give(state, prize)
    return {"dorm_with_user_id": rec, "exchange_tickets": tickets[gid]}


def _piece_rate():
    return int(quests._config().get("BlackCardpiece_Num") or 10)


def black_list(state, body):
    return {"list": [p for p in _prizes().values() if int(p.get("is_blackcard_exchange") or 0)]}


def black_exchange(state, body):
    prize = _prizes().get(str((body or {}).get("id")))
    if prize is None or not int(prize.get("is_blackcard_exchange") or 0):
        return None
    cost = int(prize.get("blackcard_exchange_cost") or 0)
    cards, pieces = int(squads._item(state, BLACK_CARD)["number"]), int(squads._item(state, BLACK_PIECE)["number"])
    short = max(0, cost - cards)
    if short * _piece_rate() > pieces:
        return None
    squads._spend(state, BLACK_CARD, cost - short)
    squads._spend(state, BLACK_PIECE, short * _piece_rate())
    rec, _ = _give(state, prize)
    return {"dorm_with_user_id": rec}


def compose_black_card(state, body):
    n = int(squads._item(state, BLACK_PIECE)["number"]) // _piece_rate()
    squads._spend(state, BLACK_PIECE, n * _piece_rate())
    row = squads._item(state, BLACK_CARD)
    row["number"] = str(int(row["number"]) + n)
    return {"compose_num": n}
