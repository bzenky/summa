import os
import shutil
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
OUTPUTS = {"dist", "node_modules", ".astro"}


def _newest_source(web: Path) -> float:
    newest = 0.0
    for root, dirs, files in os.walk(web):
        if Path(root) == web:
            dirs[:] = [d for d in dirs if d not in OUTPUTS]
        for name in files:
            newest = max(newest, os.path.getmtime(os.path.join(root, name)))
    return newest


def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


def build(web: Path = WEB) -> None:
    """Install and build the web UI if its output is missing or older than its source."""
    needs_install = _mtime(web / "package-lock.json") > _mtime(web / "node_modules" / ".package-lock.json")
    needs_build = _newest_source(web) > _mtime(web / "dist" / "index.html")
    if not (needs_install or needs_build):
        return
    npm = shutil.which("npm")
    if npm is None:
        print("npm not found, so the web UI was not built. Install Node.js.", file=sys.stderr)
        return
    if needs_install:
        subprocess.run([npm, "ci"], cwd=web, check=True)
    subprocess.run([npm, "run", "build"], cwd=web, check=True)
