from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from datetime import datetime

EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "env",
    "__pycache__", ".mypy_cache", ".pytest_cache",
    ".idea", ".vscode",
    "dist", "build", ".ruff_cache",
}
EXCLUDE_SUFFIX = {".pyc", ".pyo", ".pyd", ".dll", ".exe"}
INCLUDE_TEXT_SUFFIX = {".py", ".txt", ".md", ".json", ".toml", ".yml", ".yaml", ".ini"}

# patrones simples para redacción (opcional)
SECRET_PATTERNS = [
    # JSON style: "password": "..."
    (re.compile(r'("password"\s*:\s*)"(.*?)"', re.IGNORECASE), r'\1"***REDACTED***"'),
    (re.compile(r'("pass"\s*:\s*)"(.*?)"', re.IGNORECASE), r'\1"***REDACTED***"'),
    (re.compile(r'("token"\s*:\s*)"(.*?)"', re.IGNORECASE), r'\1"***REDACTED***"'),
    (re.compile(r'("api[_-]?key"\s*:\s*)"(.*?)"', re.IGNORECASE), r'\1"***REDACTED***"'),
    # INI/env style: PASSWORD=...
    (re.compile(r'^(password|pass|token|api[_-]?key)\s*=\s*(.+)$', re.IGNORECASE | re.MULTILINE), r'\1=***REDACTED***'),
]

def should_skip_dir(name: str) -> bool:
    return name in EXCLUDE_DIRS

def should_skip_file(p: Path) -> bool:
    if p.suffix.lower() in EXCLUDE_SUFFIX:
        return True
    # evita binarios grandes
    if p.suffix.lower() not in INCLUDE_TEXT_SUFFIX and p.stat().st_size > 2_000_000:
        return True
    return False

def iter_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not should_skip_dir(d)]
        dp = Path(dirpath)
        for fn in filenames:
            p = dp / fn
            try:
                if should_skip_file(p):
                    continue
            except FileNotFoundError:
                continue
            out.append(p)
    return sorted(out)

def make_tree(root: Path) -> str:
    lines: list[str] = []
    root = root.resolve()

    def walk(d: Path, prefix: str = ""):
        items = []
        try:
            for x in d.iterdir():
                if x.name in EXCLUDE_DIRS:
                    continue
                items.append(x)
        except Exception:
            return

        items.sort(key=lambda x: (x.is_file(), x.name.lower()))

        for i, item in enumerate(items):
            is_last = i == len(items) - 1
            branch = "└── " if is_last else "├── "
            rel = item.relative_to(root)
            if item.is_dir():
                lines.append(f"{prefix}{branch}{rel}/")
                walk(item, prefix + ("    " if is_last else "│   "))
            else:
                try:
                    size = item.stat().st_size
                except Exception:
                    size = 0
                lines.append(f"{prefix}{branch}{rel} ({size} bytes)")

    lines.append(f"{root.name}/")
    walk(root)
    return "\n".join(lines) + "\n"

def redact_text(text: str) -> str:
    for pat, repl in SECRET_PATTERNS:
        text = pat.sub(repl, text)
    return text

def concat_py_files(root: Path, files: list[Path], out_txt: Path, redact: bool) -> None:
    root = root.resolve()
    with out_txt.open("w", encoding="utf-8") as out:
        out.write(f"# Repo: {root}\n")
        out.write(f"# Generated: {datetime.now().isoformat(timespec='seconds')}\n\n")
        for p in files:
            if p.suffix.lower() != ".py":
                continue
            rel = p.resolve().relative_to(root)
            out.write("\n" + "=" * 90 + "\n")
            out.write("# FILE: " + str(rel).replace("\\", "/") + "\n")
            out.write("=" * 90 + "\n")
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except Exception as e:
                out.write(f"# [ERROR reading file: {e}]\n")
                continue
            if redact:
                text = redact_text(text)
            out.write(text)
            if not text.endswith("\n"):
                out.write("\n")

def run_cmd(cmd: list[str]) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, check=False)
        s = (p.stdout or "") + (("\n" + p.stderr) if p.stderr else "")
        return s.strip() + "\n"
    except Exception as e:
        return f"[ERROR] {cmd}: {e}\n"

def zip_dir(src: Path, zip_path: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in src.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(src))

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-py", action="store_true", help="Concatena todos los .py en all_py.txt")
    ap.add_argument("--pip-freeze", action="store_true", help="Guarda pip freeze")
    ap.add_argument("--git", action="store_true", help="Guarda branch/commit/status si hay git")
    ap.add_argument("--redact", action="store_true", help="Redacta secretos simples en all_py.txt")
    ap.add_argument("--out", default="_context_repo", help="Carpeta de salida")
    args = ap.parse_args()

    root = Path.cwd()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # tree
    (out_dir / "tree.txt").write_text(make_tree(root), encoding="utf-8")

    # archivos “clave”
    for name in ("requirements.txt", "pyproject.toml", "poetry.lock", "Pipfile", "Pipfile.lock", "README.md"):
        p = root / name
        if p.exists() and p.is_file():
            (out_dir / name).write_bytes(p.read_bytes())

    # python info
    (out_dir / "python.txt").write_text(
        f"python_exe={sys.executable}\npython_version={sys.version}\nplatform={sys.platform}\n",
        encoding="utf-8",
    )

    # pip freeze
    if args.pip_freeze:
        (out_dir / "pip_freeze.txt").write_text(run_cmd([sys.executable, "-m", "pip", "freeze"]), encoding="utf-8")

    # git info
    if args.git:
        (out_dir / "git_branch.txt").write_text(run_cmd(["git", "branch", "--show-current"]), encoding="utf-8")
        (out_dir / "git_head.txt").write_text(run_cmd(["git", "rev-parse", "HEAD"]), encoding="utf-8")
        (out_dir / "git_status.txt").write_text(run_cmd(["git", "status"]), encoding="utf-8")

    files = iter_files(root)

    if args.include_py:
        concat_py_files(root, files, out_dir / "all_py.txt", redact=args.redact)

    # zip
    zip_path = Path(f"{out_dir.name}.zip")
    if zip_path.exists():
        zip_path.unlink()
    zip_dir(out_dir, zip_path)

    print(f"[OK] {out_dir}/")
    print(f"[OK] {zip_path}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

#python collect_repo_context.py --include-py --pip-freeze --git --redact