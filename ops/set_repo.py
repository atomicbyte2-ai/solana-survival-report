#!/usr/bin/env python3
"""Single place to change the GitHub home of this project.
Usage: python ops/set_repo.py owner/name   -> rewrites project.json, docs/config.js and README links."""
import json, sys, re
from pathlib import Path
R = Path(__file__).resolve().parent.parent
old = json.loads((R / "project.json").read_text())["repo"]
new = sys.argv[1] if len(sys.argv) > 1 else old
o, n = old.split("/"), new.split("/")
(R / "project.json").write_text(json.dumps({"repo": new}) + "\n")
(R / "docs" / "config.js").write_text(f'window.REPO = "{new}";\n')
for f in ["README.md"]:
    t = (R / f).read_text()
    t = t.replace(f"https://github.com/{old}", f"https://github.com/{new}")
    t = t.replace(f"https://{o[0].lower()}.github.io/{o[1]}/", f"https://{n[0].lower()}.github.io/{n[1]}/")
    (R / f).write_text(t)
print("repo set to", new)
