"""Writes static/field-notes.json (the raw table editor's field groups and notes) from the STC guide, which the
release doesn't ship.

  python tools/modstudio/field_notes.py
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUIDE = HERE.parent.parent.parent / "doc" / "stc-guide"
OUT = HERE / "static" / "field-notes.json"


def _clean(text):
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text).replace("**", "")
    text = re.sub(r"\s*\[`[^`\]]*`\]", "", text)                                  # client code names
    text = re.sub(r"\s*\((?:see|as) (?:below|above)\)|:? ?[Ss]ee (?:the table )?(?:below|above)\.?", "", text)
    return text.strip()


def parse(folder=GUIDE):
    """{table: {"groups": [[title, [fields]]], "docs": {field: text}}} from the guide's chapters."""
    out = {}
    for f in sorted(Path(folder).glob("[0-9]*.md")):
        table = group = None
        for line in f.read_text("utf-8").splitlines():
            m = re.match(r"^## `?([a-z0-9_]+)`?\s*$", line)
            if m:
                table, group = m.group(1), None
                out.setdefault(table, {"groups": [], "docs": {}})
                continue
            if line.startswith("## "):
                table = None
                continue
            if table is None:
                continue
            m = re.match(r"^### (.+)$", line)
            if m:
                group = re.sub(r"[`*]", "", m.group(1)).strip()
                continue
            fields = []
            text = ""
            if line.startswith("|") and not re.match(r"^\|\s*-", line):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) >= 2:
                    fields = re.findall(r"`([a-z0-9_]+)`", cells[0])
                    text = " | ".join(cells[1:])
            elif group and "not used" in group.lower():
                fields = re.findall(r"`([a-z0-9_]+)`", line)
                text = "Not used by the game client."
            if not fields:
                continue
            text = _clean(text)
            entry = out[table]
            title = group or "Fields"
            if not entry["groups"] or entry["groups"][-1][0] != title:
                entry["groups"].append([title, []])
            for fld in fields:
                if fld not in entry["docs"]:
                    entry["docs"][fld] = text
                    entry["groups"][-1][1].append(fld)
    return out


if __name__ == "__main__":
    notes = parse()
    OUT.write_text(json.dumps(notes, ensure_ascii=False, separators=(",", ":")), "utf-8", newline="\n")
    print(f"{OUT.name}: {len(notes)} tables")
