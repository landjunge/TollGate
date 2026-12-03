#!/usr/bin/env python3
"""G02 security scan: no credentials in the tariff databases, accounting DB, auth store, sync bundles, backups, logs, or the repository.

Needles = the ACTUAL secret values of this environment (variables ending in KEY/TOKEN/SECRET/PASSWORD, >= 12 chars) plus any extra
values given with --needle-file (one per line) and generic credential patterns. Values are never printed, only where they were found.
A negative control proves the scanner would notice a planted secret. Exit 0 = nothing found and the control fired.

  python scripts/g02_security_scan.py --path DIR_OR_FILE [--path ...] [--journal FILE] [--needle-file FILE]
"""
import argparse
import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

PATTERNS = [re.compile(p) for p in (
    r"\bsk-[A-Za-z0-9_\-]{20,}\b", r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b", r"(?i)authorization:\s*bearer\s+[A-Za-z0-9._\-]{20,}", r"\bBSA[A-Za-z0-9_\-]{20,}\b",
    r"\bghp_[A-Za-z0-9]{30,}\b", r"\bgithub_pat_[A-Za-z0-9_]{30,}\b", r"\bAIza[0-9A-Za-z_\-]{30,}\b", r"\bxox[abp]-[A-Za-z0-9\-]{20,}\b", r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
)]
SKIP_DIRS = {".worktrees", ".git", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache", "build", "dist"}
TEXT_EXT = {".py", ".md", ".json", ".txt", ".sql", ".js", ".mjs", ".html", ".css", ".yml", ".yaml", ".toml", ".service", ".timer", ".log", ".env", ""}


def env_needles() -> list[str]:
    out = []
    for k, v in os.environ.items():
        if len(v) >= 12 and re.search(r"(KEY|TOKEN|SECRET|PASSWORD)$", k) and not v.startswith(("/", "http")):
            out.append(v)
    return out


def scan_text(label: str, text: str, needles: list[str], hits: list):
    for n in needles:
        if n and n in text:
            hits.append((label, "environment secret value"))
    for p in PATTERNS:
        m = p.search(text)
        if m:
            hits.append((label, f"pattern {p.pattern[:30]}"))


def scan_sqlite(path: Path, needles, hits):
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        scan_text(str(path), "\n".join(db.iterdump()), needles, hits)
        db.close()
    except sqlite3.DatabaseError:
        scan_text(str(path), path.read_bytes().decode("latin-1"), needles, hits)


def scan_path(root: Path, needles, hits):
    files = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file() and not (set(p.parts) & SKIP_DIRS)]
    for p in files:
        if p.suffix in (".db", ".sqlite"):
            scan_sqlite(p, needles, hits)
        elif p.suffix in TEXT_EXT:
            try:
                scan_text(str(p), p.read_text(errors="ignore"), needles, hits)
            except OSError:
                pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", action="append", default=[])
    ap.add_argument("--journal", help="a text file with log output (e.g. journalctl dump)")
    ap.add_argument("--needle-file")
    ap.add_argument("--allow", action="append", default=[], help="path substring whose pattern hits are known test fixtures (reported, not failed)")
    a = ap.parse_args()
    needles = env_needles()
    if a.needle_file:
        needles += [x.strip() for x in Path(a.needle_file).read_text().splitlines() if len(x.strip()) >= 8]
    hits: list = []
    for p in a.path:
        scan_path(Path(p), needles, hits)
    if a.journal:
        scan_text("journal", Path(a.journal).read_text(errors="ignore"), needles, hits)
    real = [h for h in hits if not any(x in h[0] for x in a.allow)]
    # negative control: a planted secret in a temp DB and a temp file must be found by the same code
    plant = "sk-PLANTED" + "x" * 30
    tmp = Path(tempfile.mkdtemp())
    c = sqlite3.connect(tmp / "c.db"); c.execute("CREATE TABLE t(v)"); c.execute("INSERT INTO t VALUES(?)", (plant,)); c.commit(); c.close()
    (tmp / "c.txt").write_text(f"log line Authorization: Bearer {plant}")
    ctl: list = []
    scan_path(tmp, [plant], ctl)
    control_ok = len({h[0] for h in ctl}) == 2
    print(f"needles from environment: {len(needles)} | files/DBs scanned paths: {len(a.path)}{' + journal' if a.journal else ''}")
    for label, what in real:
        print(f"FOUND {what} in {label}")
    for label, what in hits:
        if (label, what) not in real:
            print(f"known fixture {what} in {label}")
    print("PASS scanner sensitivity (planted secret found in a DB and in a log)" if control_ok else "FAIL scanner sensitivity")
    print("PASS no credential found" if not real else f"FAIL {len(real)} finding(s)")
    sys.exit(0 if (control_ok and not real) else 1)


if __name__ == "__main__":
    main()
