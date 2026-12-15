"""The research index split into small files, so functions/mcp.js can search it.

Internal to the MCP server: the layout may change with any release, and
docs/api.md says so. web/search_cli.cjs writes the text and describes the files.
It runs web/core.js, so Python holds no second copy of how words are matched.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from . import config

FOLDER = Path("internal") / "search"


def write(out: Path, research_index: dict) -> list[Path]:
    """Write the search files into an exported site, replacing any from an earlier export."""
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Building the search files needs node: install it from https://nodejs.org")
    done = subprocess.run([node, str(config.ROOT / "web" / "search_cli.cjs")], input=json.dumps(research_index),
                          capture_output=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(f"web/search_cli.cjs failed: {done.stderr.strip()}")
    folder = out / FOLDER
    if folder.exists():  # a shorter index writes fewer files, and leftovers would be published
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    written = []
    for name, text in json.loads(done.stdout).items():
        (folder / name).write_bytes(text.encode("utf-8"))
        written.append(folder / name)
    return written
