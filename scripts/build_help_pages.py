#!/usr/bin/env python3
"""Build the help pages that the package carries (src/scitex_notification/_sphinx_html).

Run it after the version number is set. Fonts and build caches are left out: the fonts
have licences of their own, and the pages fall back to the fonts of the system.
"""

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGES = ROOT / "src/scitex_notification/_sphinx_html"
LEFT_OUT = {".woff", ".woff2", ".ttf", ".eot", ".otf"}
OUR_MACHINES = re.compile(rb"/home/[A-Za-z0-9_-]+/proj/|/scratch/")


def main():
    with tempfile.TemporaryDirectory() as work:
        made = pathlib.Path(work, "html")
        subprocess.run(
            [sys.executable, "-m", "sphinx", "-q", "-b", "html"]
            + ["-d", f"{work}/doctrees", str(ROOT / "docs/sphinx"), str(made)],
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            check=True,
        )
        for path in [p for p in made.rglob("*") if p.is_file()]:
            if (
                path.suffix in LEFT_OUT
                or path.name == ".buildinfo"
                or path.parent.name == "fonts"
            ):
                path.unlink()
            elif OUR_MACHINES.search(path.read_bytes()):
                sys.exit(f"{path.relative_to(made)} names a folder of this machine")
        (made / ".nojekyll").touch()
        shutil.rmtree(PAGES)
        shutil.copytree(made, PAGES)


if __name__ == "__main__":
    main()
