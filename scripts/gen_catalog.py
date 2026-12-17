"""Generate docs/creative-catalog.json, visual-cookbook.json,
transition-guide.json, motion-guide.json and story-playbook.json.

The MCP worker serves these through renderkit_creative_catalog,
renderkit_visual_cookbook, renderkit_transition_guide,
renderkit_motion_guide and renderkit_storytelling_guide, so they must be
checked in next to the code that generates them. Run after editing
renderkit/creative.py; --check fails when any file is stale (used by CI).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from renderkit.creative import (
    creative_catalog,
    motion_guide,
    storytelling_guide,
    transition_guide,
    visual_cookbook,
)

ROOT = Path(__file__).resolve().parent.parent
TARGETS = {
    ROOT / "docs" / "creative-catalog.json": creative_catalog(),
    ROOT / "docs" / "visual-cookbook.json": visual_cookbook(),
    ROOT / "docs" / "transition-guide.json": transition_guide(),
    ROOT / "docs" / "motion-guide.json": motion_guide(),
    ROOT / "docs" / "story-playbook.json": storytelling_guide(),
}


def render(value: dict) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if "--check" in args:
        stale = [
            str(path.relative_to(ROOT))
            for path, value in TARGETS.items()
            if (not path.exists() or path.read_text(encoding="utf-8") != render(value))
        ]
        if stale:
            print(f"stale: {', '.join(stale)}; run python scripts/gen_catalog.py", file=sys.stderr)
            return 1
        print("catalog, cookbook, guides and playbook are up to date")
        return 0
    for path, value in TARGETS.items():
        path.write_text(render(value), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
