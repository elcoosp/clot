#!/usr/bin/env python3
"""Bundle the Blood Bank BloodX app into one standalone HTML file.

Builds the Blood package for wasm32-wasip1, embeds the module in the BloodX runtime from the
pinned git dependency, and inlines assets/style.css and assets/app.js (plus an optional
config.js) into dist/index.html.

    export BLOOD_CC=/path/to/wasi-sdk-35/bin/clang
    export BLOOD_WASM_LD=/path/to/wasi-sdk-35/bin/wasm-ld
    python3 build.py
"""
from base64 import b64encode
from html import escape
from pathlib import Path
import os
import re
import subprocess

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
TITLE = "Blood Bank"
CLOSING = re.compile(r"</(script|style)", re.IGNORECASE)
# The page is one self-contained file: inline scripts/styles are unavoidable, but everything else
# is locked down (no remote script/frame sources, no form navigation, API fetch over http/https).
CSP = (
    "default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval'; "
    "style-src 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
    "connect-src http: https:; base-uri 'none'; form-action 'none'"
)


def bloodx_runtime() -> Path:
    explicit = os.environ.get("BLOODX_RUNTIME")
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(f"BLOODX_RUNTIME does not point to a file: {path}")

    cache = Path(os.environ.get("BLOOD_PKG_CACHE", "~/.cache/blood/pkgs")).expanduser()
    roots = [cache, cache / "v1" / "pkgs", Path("~/.cache/blood/v1/pkgs").expanduser()]

    lock = ROOT.parent.parent / "package.lock"
    if lock.is_file():
        match = re.search(r'name: "bloodx"(?:(?!LockedDep).)*?hash: "blake3:([0-9a-f]+)"', lock.read_text(), re.S)
        if match:
            digest = match.group(1)
            for root in roots:
                candidate = root / digest / "runtime.js"
                if candidate.is_file():
                    return candidate

    for root in roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.glob("*/runtime.js")):
            text = candidate.read_text(encoding="utf-8")
            if "BLOOD_WASM_BASE64" in text and (candidate.parent / "component.blood").is_file():
                return candidate

    raise FileNotFoundError(
        "BloodX runtime.js not found. Run `blood pkg fetch` at the workspace root, or set BLOODX_RUNTIME."
    )


def inline(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if CLOSING.search(text):
        raise ValueError(f"{path} contains a closing </script> or </style> tag")
    return text


def main() -> None:
    if not (os.environ.get("BLOOD_CC") and os.environ.get("BLOOD_WASM_LD")):
        print("note: set BLOOD_CC and BLOOD_WASM_LD to a WASI-capable clang and wasm-ld (see README)")

    DIST.mkdir(parents=True, exist_ok=True)
    wasm_path = DIST / "engine.wasm"
    subprocess.run(
        ["blood", "build", "--target", "wasm32-wasip1", "-o", str(wasm_path)],
        cwd=ROOT,
        check=True,
    )

    runtime = inline(bloodx_runtime())
    if runtime.count("BLOOD_WASM_BASE64") != 1:
        raise ValueError("expected one BLOOD_WASM_BASE64 slot in the BloodX runtime")
    encoded = b64encode(wasm_path.read_bytes()).decode("ascii")

    css = inline(ROOT / "assets" / "style.css")
    config = ROOT / "config.js"
    js = (inline(config) + "\n" if config.is_file() else "") + inline(ROOT / "assets" / "app.js")

    page = (
        "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        f"<meta http-equiv=\"Content-Security-Policy\" content=\"{escape(CSP, quote=True)}\">\n"
        f"<title>{escape(TITLE)}</title>\n<style>\n{css}</style>\n</head>\n<body>\n"
        "<div id=\"app\"></div>\n"
        f"<script>\n{runtime.replace('BLOOD_WASM_BASE64', encoded)}\n</script>\n"
        f"<script>\n{js}\n</script>\n</body>\n</html>\n"
    )
    output = DIST / "index.html"
    output.write_text(page, encoding="utf-8")
    print(f"wrote {output.relative_to(ROOT)} ({output.stat().st_size} bytes, wasm {wasm_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
