"""T-Doll combat effectiveness, as the client works it out (doc/client-formulas.md sections 1-4).

Used for allied doll forces on maps: AllyTeam$$CurrentPower builds each gun_in_ally row as a Gun
(Gun..ctor(AllyGunCfg): enhancement points from pow/hit/dodge/rate, links from number, HP from life,
skill levels, equipment from equip_in_ally_info, affection 50), sets its level to the row's plus the
team's level corrections and sums Gun$$GetPoint over the team, with its tile buffs and fairy.
"""
import math
from functools import lru_cache

from . import stc
from .factory import _type_info, guns

MOD_OFFSET = 20000      # a Neural Upgraded doll's own gun row
EQUIP_STATS = ("pow", "hit", "dodge", "speed", "rate", "critical_harm_rate", "critical_percent", "armor_piercing",
               "armor", "shield", "damage_amplify", "damage_reduction", "night_view_percent", "bullet_number_up")
GRID_KEYS = ("pow", "rate", "hit", "dodge", "crit", "skill", "ap", "armor")      # effect_grid types 1-8
FAIRY_STATS = ("pow", "hit", "dodge", "armor", "critical_harm_rate")


@lru_cache(maxsize=1)
def _cfg():
    from . import quests
    return quests._config()


def _nums(key):
    return [float(x) for x in str(_cfg().get(key) or "").split(",") if x.strip()]


def _pairs(key):
    out = {}
    for part in str(_cfg().get(key) or "").split(","):
        k, _, v = part.partition(":")
        if k.strip():
            out[k.strip()] = float(v or 0)
    return out


def gun_row(gun_id, mod=0):
    g = guns()
    return g.get(int(gun_id) + MOD_OFFSET) if mod and int(gun_id) + MOD_OFFSET in g else g.get(int(gun_id), {})


def _basic(row, key):
    return _type_info(row.get("type") or 1).get(f"basic_attribute_{key}", 0.0)


def _after(key, level):
    return _nums(f"{key}_after100") if level > 100 and _cfg().get(f"{key}_after100") else _nums(key)


def favor_ratio(favor):
    f = int(favor)
    key = ("favor_attribute_190" if f >= 1900000 else "favor_attribute_140" if f >= 1400000 else
           "favor_attribute_90_139" if f >= 900000 else "favor_attribute_10_89" if f >= 100000 else "favor_attribute_0_9")
    return float(_cfg().get(key) or 0)


def _ceil_t(x):
    """Mathf.CeilToIntTest: a ceil that ignores float noise."""
    return math.ceil(round(x * 1000, 2) / 1000)


@lru_cache(maxsize=None)
def _equip_rows():
    return {int(r["id"]): r for r in stc.table("equip")}


def equip_stats(equip_id, level=0, rolls=None):
    """An item's stats (Equip..ctor(AllyEquipCfg), Equip$$GetRealAttr, Equip$$GetBounsProperty): each stat
    round(roll / 10000 * (max - min) + min) of its "min,max" range, then times (bonus * level + 10000) / 10000
    for the stats in bonus_type, truncated. Also skill_effect / skill_effect_per."""
    row = _equip_rows().get(int(equip_id or 0))
    if not row:
        return {}
    bonus = {}
    for part in str(row.get("bonus_type") or "").split(","):
        k, _, v = part.partition(":")
        if k.strip() and v.strip().lstrip("-").isdigit():
            bonus[k.strip()] = int(v)
    out = {}
    for k in EQUIP_STATS:
        rng = [int(float(x)) for x in str(row.get(k) or "").split(",") if x.strip()]
        if not rng:
            continue
        lo, hi = rng[0], rng[-1]
        v = round(int((rolls or {}).get(k) or 0) / 10000 * (hi - lo) + lo)
        if k in bonus:
            v = int(v * (bonus[k] * int(level or 0) + 10000) / 10000)
        out[k] = v
    out["skill_effect"] = int(row.get("skill_effect") or 0)
    out["skill_effect_per"] = int(row.get("skill_effect_per") or 0)
    return out


def doll_stats(gun_id, level, links, adds=None, equips=(), favor=500000, mod=0):
    """Gun$$UpdateData: the doll's stats at a level with its enhancement points `adds` and equipment stats."""
    row = gun_row(gun_id, mod)
    level, links, adds = max(1, int(level)), max(1, int(links)), adds or {}
    eq = {k: sum(e.get(k, 0) for e in equips) for k in EQUIP_STATS + ("skill_effect", "skill_effect_per")}
    life_c = _after("life_basic", level)
    per_link = math.ceil(((level - 1) * life_c[1] + life_c[0]) * _basic(row, "life") * float(row.get("ratio_life") or 0) / life_c[2])
    s = {"max_life": per_link * links, "links": links}
    f = favor_ratio(favor)
    for stat, key in (("pow", "power_basic"), ("rate", "rate_basic"), ("hit", "hit_basic"), ("dodge", "dodge_basic")):
        c = _nums(key)
        x = math.ceil(_basic(row, stat) * c[0] * float(row.get(f"ratio_{stat}") or 0) / c[1]) + int(adds.get(stat) or 0)
        if stat != "rate":
            x += int(math.copysign(1, x * f)) * _ceil_t(abs(x * f)) if x * f else 0
        s[stat] = x + eq[stat]
    a = _after("armor_basic", level)
    s["armor"] = math.ceil(((level - 1) * a[1] + a[0]) * _basic(row, "armor") * float(row.get("ratio_armor") or 0) / a[2]) + eq["armor"]
    s["ap"] = int(row.get("armor_piercing") or 0) + eq["armor_piercing"]
    s["crit"] = int(row.get("crit") or 0) + eq["critical_percent"]
    s["crit_dmg"] = 150 + eq["critical_harm_rate"]
    s["night_view"] = eq["night_view_percent"] / 100
    s["bullets"] = int(row.get("special") or 0) + eq["bullet_number_up"]
    c = _nums("gun_rec_basic")
    s["recover"] = math.ceil(((level - 1) * c[1] + c[0]) * _basic(row, "rec") * float(row.get("ratio_rec") or 0) / c[2])
    s["skill_effect"], s["skill_effect_per"] = eq["skill_effect"], eq["skill_effect_per"]
    s["type"], s["rank"] = int(row.get("type") or 1), int(row.get("rank") or 0)
    return s


def _grid_cells(row, pos25):
    center = int(row.get("effect_grid_center") or 13)
    for c in str(row.get("effect_grid_pos") or "").replace(";", ",").split(","):
        if c.strip().lstrip("-").isdigit():
            cell = int(pos25) + int(c) - center
            if cell in (7, 8, 9, 12, 13, 14, 17, 18, 19):
                yield cell


def tile_buffs(members):
    """Team$$UpdateEffectGridBuff: {index: [multiplier per grid type]} for members [(row, pos25, links)]."""
    hg = _nums("hg_effect_grow") or [0.75, 0.25]
    buff = {}
    for row, pos, links in members:
        grow = hg[0] + hg[1] * links if int(row.get("type") or 0) == 1 else 1
        types = [int(t) for t in str(row.get("effect_guntype") or "").split(",") if t.strip().isdigit()]
        for part in str(row.get("effect_grid_effect") or "").split(";"):
            k, _, v = part.partition(",")
            if not (k.strip().isdigit() and v.strip().lstrip("-").replace(".", "", 1).isdigit()):
                continue
            for cell in _grid_cells(row, pos):
                for t in types:
                    slot = buff.setdefault((cell, t), [0] * 8)
                    if 1 <= int(k) <= 8:
                        slot[int(k) - 1] += math.floor(float(v) * grow)
    out = {}
    for i, (row, pos, _links) in enumerate(members):
        mine = buff.get((int(pos), int(row.get("type") or 0)), [0] * 8)
        every = buff.get((int(pos), 0), [0] * 8)
        out[i] = [1 + (every[k] + mine[k]) / 100 for k in range(8)]
    return out


def fairy_stats(fairy_id, level=1, quality=1, mod=0):
    """Fairy$$get_pow etc.: proportion[quality] * (ceil(base g0 / g2) + ceil((level - 1) g1 base / g2 * grow / g3))."""
    row = next((r for r in stc.table("fairy") if int(r["id"]) == int(fairy_id or 0)), None)
    if row is None:
        return {}
    prop = _pairs_of(row.get("proportion"))
    out = {}
    for k in FAIRY_STATS:
        base = float(row.get(f"{k}_mod") or 0) if mod and float(row.get(f"{k}_mod") or 0) else float(row.get(k) or 0)
        g = _nums(f"fairy_{k}_grow") or [100, 1.01, 100, 100]
        with_level = math.ceil(base * g[0] / g[2]) + math.ceil((int(level) - 1) * g[1] * base / g[2] * float(row.get("grow") or 0) / g[3])
        out[k] = prop.get(str(int(quality)), 1.0) * with_level
    return out


def _pairs_of(text):
    out = {}
    for part in str(text or "").split(","):
        k, _, v = part.partition(":")
        if k.strip():
            out[k.strip()] = float(v or 0)
    return out


def doll_point(s, life, grid=None, fairy=None, night=False):
    """Gun$$GetPoint (fullLife false, basePoint false) for stats `s` from doll_stats, current HP `life`, tile
    multipliers `grid` (tile_buffs) and fairy stats (fairy_stats)."""
    pow_, hit, dodge, armor, crit_dmg = s["pow"], s["hit"], s["dodge"], s["armor"], s["crit_dmg"]
    if fairy:       # Team$$GetFairyPow etc.: ceil(stat * fairy stat / 100)
        pow_ += math.ceil(s["pow"] * fairy.get("pow", 0) / 100)
        hit += math.ceil(s["hit"] * fairy.get("hit", 0) / 100)
        dodge += math.ceil(s["dodge"] * fairy.get("dodge", 0) / 100)
        armor += math.ceil(s["armor"] * fairy.get("armor", 0) / 100)
        crit_dmg += math.ceil(s["crit_dmg"] * fairy.get("critical_harm_rate", 0) / 100)
    m = grid or [1] * 8
    low = _pairs("min_attribute")
    pow_ = math.ceil(max(low.get("pow", 0), pow_ * m[0]))
    rate = math.ceil(max(low.get("rate", 1), s["rate"] * m[1]))
    hit = math.ceil(max(low.get("hit", 1), hit * m[2]))
    dodge = math.ceil(max(low.get("dodge", 0), dodge * m[3]))
    crit = math.ceil(max(low.get("critical_percent", 0), s["crit"] * m[4]))
    armor = math.ceil(max(low.get("armor", 0), armor * m[7]))
    ap = math.ceil(max(low.get("armor_piercing", 0), s["ap"] * m[6]))
    if night:
        hit = math.ceil((1 + (1 - s["night_view"]) * float(_cfg().get("night_hit_debuff") or 0)) * hit)
    links, max_life = s["links"], max(1, s["max_life"])
    life = max(0, min(int(life), max_life))
    L = math.ceil(links * life / max_life)
    crit_f = 1 + crit * (crit_dmg - 100) / 10000
    bullets = s["bullets"]
    if s["type"] == 5:
        a = _nums("attack_effect_mg")
        atk = math.ceil(a[0] * L * ((pow_ + ap / a[6]) * crit_f * bullets / (a[3] / rate + bullets / 3 + a[2])
                                     * hit / (hit + a[4]) + a[5]))
    elif s["type"] == 6:
        a = _nums("attack_effect_sg")
        atk = math.ceil(a[0] * L * ((pow_ + ap / a[5]) * crit_f * a[6] * bullets / (a[4] * bullets / rate + a[7] + a[8] * bullets)
                                     * hit / (hit + a[2]) + a[3]))
    else:
        a = _nums("attack_effect_normal")
        atk = math.ceil(a[0] * L * ((pow_ + ap / a[5]) * crit_f * rate / a[4] * hit / (hit + a[2]) + a[3]))
    d = _nums("deffence_effect")
    dfn = math.ceil((links * s["recover"] * d[6] + life * d[0]) * (dodge + d[1]) / d[1]
                    * (d[3] * d[2] / max(d[3] - armor / d[5], 1) - d[4]))
    rank_f = s["rank"] / 10 + 0.8
    sk1, sk2 = _nums("skill_effect"), _nums("skill2_effect")
    lv1, lv2 = s.get("skill1", 0), s.get("skill2", 0)
    skill1 = math.ceil(rank_f * L * ((lv1 - 1) * sk1[1] + sk1[0]) * math.ceil(lv1 / 10) * m[5])
    skill2 = math.ceil(rank_f * L * ((lv2 - 1) * sk2[1] + sk2[0]) * math.ceil(lv2 / 10))
    return atk + dfn + skill2 + math.ceil((1 + s["skill_effect_per"] / 100) * skill1) + s["skill_effect"]
