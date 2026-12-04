"""Writes the game T-Doll catalogue into static/claude-doll-guide.md (between its catalogue markers), from the
unmodded game data.

  python tools/modstudio/doll_catalogue.py
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import studio as w  # noqa: E402

GUIDE = HERE / "static" / "claude-doll-guide.md"
BEGIN, END = "<!-- catalogue -->", "<!-- /catalogue -->"
CLASSES = {1: "HG", 2: "SMG", 3: "RF", 4: "AR", 5: "MG", 6: "SG"}
ATTACKS = {1: 300101, 2: 300102, 3: 300104, 4: 300103, 5: 300105, 6: 300106}


def _clean(s):
    s = re.sub(r"<[^<>]*>", "", str(s or "")).replace("//c", ",").replace("//n", " ")  # tags; <...> = pack names
    return re.sub(r"\s+", " ", s).replace("|", "/").strip()


def build():
    b = w.base()
    text = b.text()
    skills = {str(r["id"]): r for r in b.table("battle_skill_config")}
    guns = {r["id"]: r for r in b.table("gun")}

    def skill(group):
        r = skills.get(f"{group}10") or skills.get(f"{group}01")
        if not r:
            return None
        name, desc = _clean(text.get(r["name"], "")), _clean(text.get(r["description"], ""))
        pools = "; ".join(f"pool {i}: {r[f'data_pool_{i}']}" for i in (1, 2) if r.get(f"data_pool_{i}"))
        return name, desc, r["id"], pools

    def line(group):
        s = skill(group)
        if not s:
            return f"{group}"
        name, desc, rid, pools = s
        return f"**{group}** {name or '(no name)'}: {desc or '(no text)'} (row {rid}{'; ' + pools if pools else ''})"

    out = []
    for cls, label in CLASSES.items():
        out.append(f"\n### {label}\n")
        for gid in sorted(g for g in guns if g < 1000 and guns[g]["type"] == cls):
            g = guns[gid]
            name = _clean(text.get(g["name"], ""))
            if not name or not g.get("skill1"):
                continue
            mod = guns.get(gid + 20000)
            parts = [f"* **{name}** (doll {gid}). Skill: {line(g['skill1'])}"]
            if mod and mod.get("skill2"):
                parts.append(f"Neural Upgrade skill: {line(mod['skill2'])}")
                if mod.get("skill1") != g["skill1"]:
                    parts.append(f"Skill after the upgrade: {line(mod['skill1'])}")
            if g.get("normal_attack") and g["normal_attack"] != ATTACKS[cls]:
                parts.append(f"Own normal attack: {g['normal_attack']}")
            # passives of her own skill family; the rest are bonuses for particular events and maps
            family = {x // 100 for x in (g["skill1"], (mod or {}).get("skill1") or 0, (mod or {}).get("skill2") or 0) if x}
            passives = []
            for row in (g, mod or {}):
                for x in str(row.get("passive_skill") or "").split(","):
                    if x.strip().isdigit() and int(x) // 100 in family and int(x) not in passives:
                        passives.append(int(x))
            if passives:
                parts.append("Passives: " + ", ".join(map(str, passives)))
            dyn = str(g.get("dynamic_passive_skill") or "").strip()
            if dyn:
                parts.append(f"Battle-start skills: {dyn}")
            out.append(". ".join(parts) + "\n")
    return "".join(out)


def main():
    guide = GUIDE.read_text("utf-8")
    a, z = guide.index(BEGIN) + len(BEGIN), guide.index(END)
    GUIDE.write_text(guide[:a] + "\n" + build() + "\n" + guide[z:], "utf-8", newline="\n")
    print("catalogue written:", GUIDE)


if __name__ == "__main__":
    main()
