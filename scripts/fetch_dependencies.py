#!/usr/bin/env python3
"""Fetch and verify the pinned third-party sources listed in dependencies.lock.

  python scripts/fetch_dependencies.py --check     verify vendored trees (offline; default)
  python scripts/fetch_dependencies.py --fetch     re-vendor from upstream at the pinned commits
  python scripts/fetch_dependencies.py --fetch --update-lock
                                                   deliberately accept new tree hashes (after
                                                   editing a commit in the lock by hand)

A tree hash is SHA-256 over the sorted lines "<relative path>\\0<sha256 of file>\\n"
of every vendored file, so any local edit to third_party/ is detected.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "dependencies.lock"


def tree_hash(dest: Path) -> str:
    lines = []
    for p in sorted(dest.rglob("*")):
        if p.is_file():
            rel = p.relative_to(dest).as_posix()
            lines.append(f"{rel}\0{hashlib.sha256(p.read_bytes()).hexdigest()}\n")
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def check(lock: dict) -> int:
    bad = 0
    for dep in lock["dependencies"]:
        dest = ROOT / dep["dest"]
        if not dest.is_dir():
            print(f"MISSING  {dep['name']}: {dep['dest']} (run --fetch)")
            bad += 1
            continue
        h = tree_hash(dest)
        if h != dep["tree_sha256"]:
            print(f"MODIFIED {dep['name']}: tree {h[:16]}... != lock {dep['tree_sha256'][:16]}...")
            bad += 1
        else:
            print(f"OK       {dep['name']} {dep['tag']} ({dep['commit'][:12]})")
    return 1 if bad else 0


def fetch(lock: dict, update_lock: bool) -> int:
    for dep in lock["dependencies"]:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            subprocess.run(["git", "clone", "--quiet", dep["url"], str(src)], check=True)
            subprocess.run(["git", "-C", str(src), "checkout", "--quiet", dep["commit"]], check=True)
            head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], check=True,
                                  capture_output=True, text=True).stdout.strip()
            if head != dep["commit"]:
                print(f"{dep['name']}: checked out {head}, lock says {dep['commit']}")
                return 1
            dest = ROOT / dep["dest"]
            staging = Path(tmp) / "out"
            staging.mkdir()
            for rel in dep["paths"]:
                s = src / rel
                if s.is_dir():
                    shutil.copytree(s, staging / rel)
                else:
                    (staging / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(s, staging / rel)
            h = tree_hash(staging)
            if h != dep.get("tree_sha256") and not update_lock:
                print(f"{dep['name']}: fetched tree {h} does not match the lock; "
                      "re-run with --update-lock only if this change is deliberate")
                return 1
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(staging, dest)
            dep["tree_sha256"] = h
            print(f"fetched  {dep['name']} {dep['tag']} -> {dep['dest']}")
    if update_lock:
        LOCK.write_text(json.dumps(lock, indent=2) + "\n")
        print(f"updated {LOCK.name}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="verify vendored trees (default)")
    g.add_argument("--fetch", action="store_true", help="re-vendor from upstream")
    ap.add_argument("--update-lock", action="store_true", help="with --fetch: record new tree hashes")
    ap.add_argument("--print-hashes", action="store_true", help="print current tree hashes")
    a = ap.parse_args()
    lock = json.loads(LOCK.read_text())
    if a.print_hashes:
        for dep in lock["dependencies"]:
            print(dep["name"], tree_hash(ROOT / dep["dest"]))
        return 0
    if a.fetch:
        return fetch(lock, a.update_lock)
    return check(lock)


if __name__ == "__main__":
    sys.exit(main())
