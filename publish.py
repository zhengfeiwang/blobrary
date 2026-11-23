#!/usr/bin/env python3
"""Publish a human-reviewable artifact to blobrary and print a shareable URL.

Usage:
  ./publish.py <file.html | file.md | file.zip | directory>   print the artifact URL
  ./publish.py ls                                             list published artifacts
  ./publish.py rm <slug>                                      delete an artifact
  ./publish.py catalog                                        rebuild the root catalog page

The root endpoint serves an auto-maintained catalog of all artifacts;
it is rebuilt automatically on every publish and rm.

Artifacts are served anonymously from the storage account's static website
endpoint: anyone who has the URL can view it (public-by-obscurity), and they
auto-delete after ARTIFACT_TTL_DAYS (see infra/setup.sh).
"""

from __future__ import annotations

import html
import importlib
import json
import re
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


def format_size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} MB"


def blob_listing(config: dict[str, str]) -> list[dict]:
    out = run([
        "az", "storage", "blob", "list",
        "--account-name", config["STORAGE_ACCOUNT"],
        "--auth-mode", "login",
        "--container-name", "$web",
        "--prefix", "a/",
    ])
    return json.loads(out or "[]")


def artifact_title(config: dict[str, str], slug: str, blobs: list[dict]) -> str:
    """Best-effort human title: the artifact's <title>, else its file name, else the slug."""
    index_name = f"a/{slug}/index.html"
    names = {b["name"] for b in blobs}
    if index_name not in names:
        files = [n for n in names if n.startswith(f"a/{slug}/")]
        return Path(files[0]).name if files else slug
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "index.html"
        result = subprocess.run([
            "az", "storage", "blob", "download",
            "--account-name", config["STORAGE_ACCOUNT"],
            "--auth-mode", "login",
            "--container-name", "$web",
            "--name", index_name,
            "--file", str(dest),
        ], capture_output=True, text=True)
        if result.returncode == 0 and dest.exists():
            match = re.search(r"<title>(.*?)</title>", dest.read_text(errors="ignore"), re.I | re.S)
            if match and match.group(1).strip():
                return html.unescape(match.group(1).strip())
    return slug


def rebuild_catalog(config: dict[str, str]) -> None:
    """Regenerate the root index.html listing all artifacts, newest first.

    Rebuilt from the live blob listing on every publish/rm, so expired or
    deleted artifacts drop off automatically.
    """
    groups: dict[str, list[dict]] = {}
    for blob in blob_listing(config):
        parts = blob["name"].split("/")
        if len(parts) >= 3 and parts[0] == "a":
            groups.setdefault(parts[1], []).append(blob)
    rows = []
    for slug, items in groups.items():
        mtime = max(i["properties"]["lastModified"] for i in items)
        size = sum(i["properties"]["contentLength"] for i in items)
        rows.append((mtime, artifact_title(config, slug, items), f"{config['ENDPOINT']}a/{slug}/", size))
    rows.sort(reverse=True)
    if rows:
        items_html = "\n".join(
            f'<li><a href="{url}">{html.escape(title)}</a> '
            f"<small>{mtime[:10]} &middot; {format_size(size)}</small></li>"
            for mtime, title, url, size in rows
        )
        body = f"<h1>blobrary catalog</h1>\n<ul>\n{items_html}\n</ul>"
    else:
        body = "<h1>blobrary catalog</h1>\n<p>No artifacts yet.</p>"
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "index.html"
        page.write_text(render_page("blobrary catalog", body))
        run([
            "az", "storage", "blob", "upload",
            "--account-name", config["STORAGE_ACCOUNT"],
            "--auth-mode", "login",
            "--container-name", "$web",
            "--name", "index.html",
            "--file", str(page),
            "--overwrite", "true",
        ])


def rebuild_catalog_safe(config: dict[str, str]) -> None:
    try:
        rebuild_catalog(config)
    except SystemExit as exc:
        print(f"warning: artifact published, but catalog rebuild failed: {exc}", file=sys.stderr)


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
    rebuild_catalog_safe(config)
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
    rebuild_catalog_safe(config)
    print(f"deleted a/{slug}/")


def main(argv: list[str]) -> None:
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, rest = argv[1], argv[2:]
    if cmd == "ls":
        ls()
    elif cmd == "catalog":
        config = load_config()
        rebuild_catalog(config)
        print(config["ENDPOINT"])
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
