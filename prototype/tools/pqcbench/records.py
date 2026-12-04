"""Parsing of the harness's JSON-lines output and loading of runs."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

PREFIX = "@@"


def parse_line(line: str) -> dict | None:
    """Return the record on this line, or None for noise.

    Device output prefixes records with "@@"; files written by collect.py
    hold plain JSON lines. Both are accepted.
    """
    line = line.strip()
    if line.startswith(PREFIX):
        line = line[len(PREFIX):]
    if not line.startswith("{"):
        return None
    try:
        rec = json.loads(line)
    except json.JSONDecodeError:
        return None
    return rec if isinstance(rec, dict) and "t" in rec else None


@dataclass
class Run:
    path: Path
    hello: dict
    records: list[dict] = field(default_factory=list)
    meta: dict = field(default_factory=dict)  # the "collect" record, if any

    @property
    def board(self) -> str:
        return self.meta.get("board") or self.hello.get("board", "unknown")

    @property
    def key(self) -> str:
        """Board name, tagged with the workload when one was applied."""
        load = self.hello.get("workload_pct", 0)
        return f"{self.board}@load{load}" if load else self.board

    @property
    def complete(self) -> bool:
        return any(r["t"] == "done" for r in self.records)

    def of(self, t: str) -> list[dict]:
        return [r for r in self.records if r["t"] == t]


def load_run(path: Path) -> Run | None:
    hello, meta, recs = None, {}, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            rec = parse_line(line)
            if rec is None:
                continue
            if rec["t"] == "collect":
                meta = rec
            elif rec["t"] == "hello":
                # A board reset mid-capture starts a new run; keep the last one.
                hello, recs = rec, []
            elif hello is not None:
                recs.append(rec)
    if hello is None:
        return None
    return Run(path=Path(path), hello=hello, records=recs, meta=meta)


def load_runs(raw_dir: Path, latest_only: bool = True) -> list[Run]:
    """Load every run in raw_dir. With latest_only, keep only the newest
    complete run per board/workload key (files are named <board>-<time>)."""
    runs = []
    for p in sorted(Path(raw_dir).glob("*.jsonl")):
        r = load_run(p)
        if r is not None:
            runs.append(r)
    if not latest_only:
        return runs
    best: dict[str, Run] = {}
    for r in runs:  # sorted by name => by timestamp within a board
        if r.complete or r.key not in best:
            best[r.key] = r
    return list(best.values())
