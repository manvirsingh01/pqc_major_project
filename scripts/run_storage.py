"""Run-folder convention for every capture (host, simulation, hardware).

results/raw/{hw|sim|host|unclassified}_<board>_<profile>_<UTCtimestamp>_<id>/
    transcript.log   raw lines exactly as received (if any)
    records.jsonl    one parsed RESULT record per line (+ source line number)
    events.csv       line_no,kind,detail for INFO lines and anything unparsed
    manifest.json    who/what/how: environment, board, build, counts, status
    summary.json     per-operation statistics (scripts/analyse_results.py)

Folders are created exclusively and files opened with mode "x": nothing in an
existing run folder is ever rewritten. Failed and interrupted runs are kept,
with manifest status "failed"/"interrupted".
"""
from __future__ import annotations

import csv
import io
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"

ENVIRONMENTS = {"hardware": "hw", "simulation": "sim", "host": "host", "unclassified": "unclassified"}
NULLABLE = ("cycles", "stack_hwm_bytes", "heap_peak_bytes")
_SAFE = re.compile(r"[^A-Za-z0-9.-]+")


def _slug(s: str) -> str:
    return _SAFE.sub("-", s).strip("-") or "x"


@dataclass(frozen=True)
class Run:
    path: Path
    run_id: str
    environment: str
    board: str
    profile: str
    created_utc: str

    def write(self, name: str, content: str) -> Path:
        p = self.path / name
        with open(p, "x", encoding="utf-8") as f:  # never overwrite
            f.write(content)
        return p

    def write_json(self, name: str, obj) -> Path:
        return self.write(name, json.dumps(obj, indent=2, sort_keys=False) + "\n")


def create_run(board: str, profile: str, environment: str = "unclassified", root: Path = RAW) -> Run:
    if environment not in ENVIRONMENTS:
        raise ValueError(f"environment must be one of {sorted(ENVIRONMENTS)}")
    now = datetime.now(timezone.utc)
    run_id = secrets.token_hex(4)
    name = f"{ENVIRONMENTS[environment]}_{_slug(board)}_{_slug(profile)}_{now:%Y%m%dT%H%M%SZ}_{run_id}"
    path = Path(root) / name
    path.mkdir(parents=True, exist_ok=False)
    return Run(path, run_id, environment, board, profile, now.isoformat(timespec="seconds"))


def parse_lines(lines) -> tuple[list[dict], list[dict]]:
    """Split a capture into RESULT records and events. Nothing is dropped."""
    records, events = [], []
    for n, raw in enumerate(lines, 1):
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        kind, _, rest = line.partition(" ")
        if kind in ("RESULT", "INFO"):
            try:
                obj = json.loads(rest)
            except json.JSONDecodeError:
                events.append({"line_no": n, "kind": "unparsed", "detail": line})
                continue
            if kind == "RESULT":
                for k in NULLABLE:
                    obj.setdefault(k, None)  # absent means not measured, never zero
                obj["line_no"] = n
                records.append(obj)
            else:
                events.append({"line_no": n, "kind": "info", "detail": json.dumps(obj, sort_keys=True)})
        else:
            events.append({"line_no": n, "kind": "text", "detail": line})
    return records, events


def records_jsonl(records: list[dict]) -> str:
    return "".join(json.dumps(r, sort_keys=True) + "\n" for r in records)


def events_csv(events: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["line_no", "kind", "detail"], lineterminator="\n")
    w.writeheader()
    w.writerows(events)
    return buf.getvalue()


def load_run(path: Path) -> tuple[dict, list[dict]]:
    path = Path(path)
    manifest = json.loads((path / "manifest.json").read_text())
    records = [json.loads(l) for l in (path / "records.jsonl").read_text().splitlines() if l.strip()]
    return manifest, records
