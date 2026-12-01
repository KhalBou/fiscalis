"""Génère les modèles Word de templates/courriers/ à partir du catalogue de core/letters.py.

Usage : python scripts/build_letter_templates.py [--force]
Sans --force, un modèle déjà présent (éventuellement retouché dans Word par le cabinet) n'est pas écrasé.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.letters import TEMPLATES, TEMPLATES_DIR, build_template_docx


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="écrase les modèles existants")
    args = parser.parse_args()
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    for template in TEMPLATES:
        if template.path.exists() and not args.force:
            print(f"conservé : {template.path.name}")
            continue
        template.path.write_bytes(build_template_docx(template))
        print(f"écrit : {template.path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
