"""Communication overhead of PQC handshakes and firmware signatures over
constrained wireless links: message sizes, fragmentation, airtime, radio
energy and (for LoRaWAN) duty-cycle-limited completion time.

Sizes are the standard FIPS 203 / FIPS 204 / RFC 7748 / RFC 8032 values. The
device firmware reports the same tx/rx byte counts for its session
scenarios; analyze.py cross-checks the two.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass

from . import config

# name: (public key, ciphertext) for KEMs; (public key, signature) for signatures
KEM_SIZES = {
    "X25519": (32, 32),
    "ML-KEM-512": (800, 768),
    "ML-KEM-768": (1184, 1088),
    "ML-KEM-1024": (1568, 1568),
    "X25519+ML-KEM-768": (32 + 1184, 32 + 1088),  # hybrid (concatenated)
}
SIG_SIZES = {
    "Ed25519": (32, 64),
    "ML-DSA-44": (1312, 2420),
    "ML-DSA-65": (1952, 3309),
    "ML-DSA-87": (2592, 4627),
    "Ed25519+ML-DSA-65": (32 + 1952, 64 + 3309),  # hybrid (both signatures)
}
SUITES = [
    ("X25519", "Ed25519"),
    ("ML-KEM-512", "Ed25519"),
    ("ML-KEM-512", "ML-DSA-44"),
    ("ML-KEM-768", "ML-DSA-65"),
    ("ML-KEM-1024", "ML-DSA-87"),
    ("X25519+ML-KEM-768", "Ed25519+ML-DSA-65"),
]
CONFIRM_TAG = 32
# Rough certificate size beyond key and signature (names, validity, extensions).
CERT_META = 200
FW_MANIFEST_HEADER = 4 + 1 + 1 + 12 + 4 + 64 + 2  # fwsign manifest without signature


def handshake_bytes(kem: str, sig: str, mode: str, certs: int = 0) -> tuple[int, int]:
    """(device->server, server->device) payload bytes, as in the firmware's
    session scenario. certs adds that many certificates (signed with the same
    signature scheme) to each signed message."""
    kpk, kct = KEM_SIZES[kem]
    spk, ssig = SIG_SIZES[sig]
    cert = certs * (spk + ssig + CERT_META)
    if mode == "ephemeral":
        return kpk + ssig + cert, kct + ssig + cert
    if mode == "static":
        return kct + ssig + cert, CONFIRM_TAG
    raise ValueError(mode)


def lora_airtime_s(phy_payload: int, sf: int, bw_hz: int, cr: int = 1, preamble: int = 8,
                   explicit_header: bool = True, crc: bool = True) -> float:
    """LoRa time on air (Semtech AN1200.13)."""
    tsym = (2 ** sf) / bw_hz
    de = 1 if tsym > 0.016 else 0  # low data rate optimisation (SF11/12 @125 kHz)
    h = 0 if explicit_header else 1
    num = 8 * phy_payload - 4 * sf + 28 + 16 * int(crc) - 20 * h
    n_payload = 8 + max(math.ceil(num / (4 * (sf - 2 * de))) * (cr + 4), 0)
    return (preamble + 4.25) * tsym + n_payload * tsym


@dataclass
class LinkCost:
    payload: int
    frames: int
    on_air_bytes: int
    airtime_s: float


def link_cost(nbytes: int, link: dict) -> LinkCost:
    """Cost of sending nbytes of application payload over one link."""
    if nbytes <= 0:
        return LinkCost(0, 0, 0, 0.0)
    mp = int(link["max_payload"])
    frames = math.ceil(nbytes / mp)
    sizes = [mp] * (frames - 1) + [nbytes - mp * (frames - 1)]
    if link["kind"] == "lora":
        ovh = int(link["lorawan_overhead"])
        airtime = sum(lora_airtime_s(s + ovh, link["sf"], link["bw_hz"], link.get("cr", 1),
                                     link.get("preamble", 8)) for s in sizes)
        on_air = nbytes + frames * ovh
    else:
        ovh = int(link["frame_overhead"])
        on_air = nbytes + frames * ovh
        airtime = sum(8 * (s + ovh) / link["bitrate_bps"] + link.get("frame_fixed_us", 0) * 1e-6
                      for s in sizes)
    return LinkCost(nbytes, frames, on_air, airtime)


def message_row(name: str, mode: str, tx: int, rx: int, link_name: str, link: dict) -> dict:
    up, down = link_cost(tx, link), link_cost(rx, link)
    v = link.get("voltage", 3.3)
    tx_mj = up.airtime_s * link["tx_ma"] * v          # mA * s * V = mJ
    rx_mj = down.airtime_s * link.get("rx_ma", link["tx_ma"]) * v
    row = {
        "suite": name, "mode": mode, "link": link_name,
        "tx_bytes": tx, "rx_bytes": rx,
        "tx_frames": up.frames, "rx_frames": down.frames,
        "on_air_bytes": up.on_air_bytes + down.on_air_bytes,
        "airtime_ms": (up.airtime_s + down.airtime_s) * 1e3,
        "radio_mj": tx_mj + rx_mj,
    }
    dc = link.get("duty_cycle")
    if dc:
        # Earliest completion when the device must respect the duty cycle on
        # its own transmissions (downlink handled by the gateway).
        row["min_duration_s"] = up.airtime_s / dc
    return row


def handshake_table(links: dict, modes=("ephemeral", "static"), certs: int = 0) -> list[dict]:
    rows = []
    for kem, sig in SUITES:
        for mode in modes:
            tx, rx = handshake_bytes(kem, sig, mode, certs)
            for lname, link in links.items():
                rows.append(message_row(f"{kem}+{sig}", mode, tx, rx, lname, link))
    return rows


def firmware_table(links: dict) -> list[dict]:
    """Extra bytes a signed firmware update carries (manifest + signature);
    the image itself is the same for every scheme."""
    rows = []
    for sig, (pk, sl) in SIG_SIZES.items():
        extra = FW_MANIFEST_HEADER + sl
        for lname, link in links.items():
            c = link_cost(extra, link)
            rows.append({"sig": sig, "link": lname, "manifest_bytes": extra, "device_pk_bytes": pk,
                         "frames": c.frames, "airtime_ms": c.airtime_s * 1e3})
    return rows


def fmt_ms(ms: float) -> str:
    if ms >= 10000:
        return f"{ms / 1000:,.0f} s"
    if ms >= 1000:
        return f"{ms / 1000:,.2f} s"
    return f"{ms:,.2f} ms"


def markdown(rows: list[dict], links: dict) -> str:
    out = ["| Suite | Mode | Link | Up / down bytes | Frames up/down | Airtime | Radio energy | Min. time (duty cycle) |",
           "|---|---|---|---:|---:|---:|---:|---:|"]
    for r in rows:
        dc = fmt_ms(r["min_duration_s"] * 1e3) if "min_duration_s" in r else "–"
        out.append(f"| {r['suite']} | {r['mode']} | {links[r['link']]['label']} | {r['tx_bytes']:,} / {r['rx_bytes']:,} "
                   f"| {r['tx_frames']} / {r['rx_frames']} | {fmt_ms(r['airtime_ms'])} | {r['radio_mj']:.2f} mJ | {dc} |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--links", help="links.toml (default tools/config/links.toml)")
    ap.add_argument("--link", action="append", help="only these link names (repeatable)")
    ap.add_argument("--certs", type=int, default=0, help="certificates per signed message (default 0)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    a = ap.parse_args(argv)
    links = config.links(a.links)
    if a.link:
        links = {k: v for k, v in links.items() if k in a.link}
    rows = handshake_table(links, certs=a.certs)
    if a.json:
        json.dump({"handshakes": rows, "firmware": firmware_table(links)}, sys.stdout, indent=1)
        print()
    else:
        print(markdown(rows, links))
    return 0
