#!/usr/bin/env python3
"""Publish a human-reviewable artifact to blobrary and print a shareable URL.

Usage:
  ./publish.py <file.html | file.md | file.zip | directory>   print the artifact URL
  ./publish.py ls                                             list published artifacts
  ./publish.py rm <slug>                                      delete an artifact

Artifacts are served anonymously from the storage account's static website
endpoint: anyone who has the URL can view it (public-by-obscurity), and they
auto-delete after ARTIFACT_TTL_DAYS (see infra/setup.sh).
"""

from __future__ import annotations

import html
import importlib
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parent
CONFIG_FILE = REPO_ROOT / "blobrary.env"
VENDOR_DIR = REPO_ROOT / ".vendor"

PAGE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         margin: 0 auto; padding: 1.5rem; max-width: 46rem; line-height: 1.6; }}
  img, video {{ max-width: 100%; }}
  pre {{ overflow-x: auto; padding: 0.75rem; background: rgba(127,127,127,.12); border-radius: 6px; }}
  code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  table {{ border-collapse: collapse; margin: 1rem 0; }}
  th, td {{ border: 1px solid rgba(127,127,127,.4); padding: .35rem .6rem; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def load_config() -> dict[str, str]:
    if not CONFIG_FILE.exists():
        sys.exit(f"error: {CONFIG_FILE} not found - run infra/setup.sh first")
    config = {}
    for line in CONFIG_FILE.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            config[key.strip()] = value.strip()
    return config


def run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"error: {' '.join(cmd)}\n{result.stderr.strip()}")
    return result.stdout.strip()


def render_page(title: str, body: str) -> str:
    return PAGE_TEMPLATE.format(title=html.escape(title), body=body)


def render_markdown(md_text: str, title: str) -> str:
    if str(VENDOR_DIR) not in sys.path:
        sys.path.insert(0, str(VENDOR_DIR))
    try:
        import markdown
    except ImportError:
        print("installing 'markdown' into .vendor (one time)...", file=sys.stderr)
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--quiet", "--target", str(VENDOR_DIR), "markdown"],
            check=True,
        )
        importlib.invalidate_caches()
        import markdown
    body = markdown.markdown(md_text, extensions=["fenced_code", "tables"])
    return render_page(title, body)


def build_index(staging: Path, title: str) -> None:
    entries = []
    for path in sorted(staging.rglob("*")):
        if not path.is_file() or path.relative_to(staging).as_posix() == "index.html":
            continue
        rel = path.relative_to(staging).as_posix()
        entries.append(f'<li><a href="{quote(rel)}">{html.escape(rel)}</a> ({path.stat().st_size} B)</li>')
    body = f"<h1>{html.escape(title)}</h1>\n<ul>\n" + "\n".join(entries) + "\n</ul>"
    (staging / "index.html").write_text(render_page(title, body))


def stage_artifact(source: Path, staging: Path) -> str | None:
    """Copy source into staging. Returns a direct file name for bare files, else None."""
    if source.is_dir():
        shutil.copytree(source, staging, dirs_exist_ok=True)
        return None
    suffix = source.suffix.lower()
    if suffix in (".md", ".markdown"):
        (staging / "index.html").write_text(render_markdown(source.read_text(), source.stem))
        return None
    if suffix in (".html", ".htm"):
        shutil.copy2(source, staging / "index.html")
        return None
    if suffix == ".zip":
        with zipfile.ZipFile(source) as zf:
            zf.extractall(staging)
        return None
    shutil.copy2(source, staging / source.name)
    return source.name


def publish(source_str: str) -> None:
    source = Path(source_str).expanduser().resolve()
    if not source.exists():
        sys.exit(f"error: {source} does not exist")
    config = load_config()
    slug = secrets.token_hex(5)  # 10 hex chars, ~1 in a million to guess
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp)
        direct = stage_artifact(source, staging)
        if direct is None and not (staging / "index.html").exists():
            build_index(staging, source.stem)
        target = f"a/{slug}"
        run([
            "az", "storage", "blob", "upload-batch",
            "--account-name", config["STORAGE_ACCOUNT"],
            "--auth-mode", "login",
            "--source", str(staging),
            "--destination", "$web",
            "--destination-path", target,
            "--overwrite", "true",
        ])
    url = f"{config['ENDPOINT']}{target}/" if direct is None else f"{config['ENDPOINT']}{target}/{direct}"
    print(url)


def ls() -> None:
    config = load_config()
    out = run([
        "az", "storage", "blob", "list",
        "--account-name", config["STORAGE_ACCOUNT"],
        "--auth-mode", "login",
        "--container-name", "$web",
        "--prefix", "a/",
        "--query", "[].name",
        "-o", "tsv",
    ])
    slugs = sorted({line.split("/")[1] for line in out.splitlines() if line.strip()})
    for slug in slugs:
        print(f"{config['ENDPOINT']}a/{slug}/")
    if not slugs:
        print("(no artifacts)")


def rm(slug: str) -> None:
    config = load_config()
    run([
        "az", "storage", "blob", "delete-batch",
        "--account-name", config["STORAGE_ACCOUNT"],
        "--auth-mode", "login",
        "--source", "$web",
        "--pattern", f"a/{slug}/*",
    ])
    print(f"deleted a/{slug}/")


def main(argv: list[str]) -> None:
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, rest = argv[1], argv[2:]
    if cmd == "ls":
        ls()
    elif cmd == "rm":
        if not rest:
            sys.exit("usage: publish.py rm <slug>")
        rm(rest[0])
    else:
        if rest:
            sys.exit("usage: publish.py [ls | rm <slug> | <file-or-dir>]")
        publish(cmd)


if __name__ == "__main__":
    main(sys.argv)
