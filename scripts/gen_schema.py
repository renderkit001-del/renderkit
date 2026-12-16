"""Regenerate docs/schema/project.schema.json from the pydantic models.

The MCP worker validates incoming projects against this file, so it has to stay
in step with ``renderkit.spec``. Run ``python scripts/gen_schema.py`` after
changing a model; ``--check`` (used by CI) fails when the file is stale.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from renderkit.spec import schema_bundle

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "docs" / "schema" / "project.schema.json"


def render(schema: dict) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    expected = render(schema_bundle())
    if "--check" in args:
        current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if current != expected:
            print(f"{TARGET.relative_to(ROOT)} is stale; run python scripts/gen_schema.py", file=sys.stderr)
            return 1
        print(f"{TARGET.relative_to(ROOT)} is up to date")
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(expected, encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
