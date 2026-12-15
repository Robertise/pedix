#!/usr/bin/env python3
"""
Measure how much of the host (EC2 t3.micro today: 2 vCPU, 1 GB RAM) Pedix uses.

Run it ON THE EC2 INSTANCE while the stack is up, ideally while an eval or a
few chat requests are running, so the peak is realistic:

    python3 scripts/measure_host.py --seconds 120 --interval 2

It reads only /proc and, if present, `docker stats` and Qdrant's local HTTP API.
It changes nothing and needs no AWS credentials. Stdlib only (Linux).

The output answers one question (plan task T6.5): "do we need to upgrade to
t3.small?" - decided by the thresholds below, printed with the evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from typing import Any, Dict, List, Optional, Sequence

# Upgrade thresholds (documented so the decision is reproducible).
MIN_AVAILABLE_MEM_PCT = 15.0   # peak used memory must leave >= 15% available
MAX_SWAP_USED_MB = 50.0        # real swapping makes p95 latency unpredictable
MAX_CPU_PCT_P95 = 85.0         # sustained CPU near the ceiling


def parse_meminfo(text: str) -> Dict[str, float]:
    """Parse /proc/meminfo text into MB values."""
    kb: Dict[str, int] = {}
    for line in text.splitlines():
        parts = line.replace(":", " ").split()
        if len(parts) >= 2 and parts[1].isdigit():
            kb[parts[0]] = int(parts[1])
    total = kb.get("MemTotal", 0)
    avail = kb.get("MemAvailable", kb.get("MemFree", 0))
    swap_total, swap_free = kb.get("SwapTotal", 0), kb.get("SwapFree", 0)
    mb = lambda v: round(v / 1024, 1)  # noqa: E731
    return {
        "mem_total_mb": mb(total),
        "mem_available_mb": mb(avail),
        "mem_used_mb": mb(total - avail),
        "mem_available_pct": round(100 * avail / total, 1) if total else 0.0,
        "swap_total_mb": mb(swap_total),
        "swap_used_mb": mb(swap_total - swap_free),
    }


def parse_cpu_times(stat_text: str) -> Optional[tuple]:
    """Return (busy, total) jiffies from the first line of /proc/stat."""
    for line in stat_text.splitlines():
        if line.startswith("cpu "):
            v = [int(x) for x in line.split()[1:]]
            idle = v[3] + (v[4] if len(v) > 4 else 0)   # idle + iowait
            total = sum(v[:8]) if len(v) >= 8 else sum(v)
            return total - idle, total
    return None


def cpu_percent(prev: tuple, cur: tuple) -> float:
    d_total = cur[1] - prev[1]
    return round(100 * (cur[0] - prev[0]) / d_total, 1) if d_total > 0 else 0.0


def top_processes(n: int = 8) -> List[Dict[str, Any]]:
    """Top-n processes by resident memory, read from /proc/<pid>/status."""
    procs = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/status") as f:
                st = dict(l.split(":", 1) for l in f if ":" in l)
            rss_kb = int(st.get("VmRSS", "0 kB").split()[0])
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode(errors="replace").strip()
            procs.append({"pid": int(pid), "name": st["Name"].strip(), "rss_mb": round(rss_kb / 1024, 1),
                          "cmd": cmd[:100]})
        except Exception:
            continue
    return sorted(procs, key=lambda p: p["rss_mb"], reverse=True)[:n]


def docker_stats() -> Optional[List[Dict[str, str]]]:
    try:
        out = subprocess.check_output(
            ["docker", "stats", "--no-stream", "--format", "{{json .}}"], text=True, timeout=20,
            stderr=subprocess.DEVNULL)
        return [json.loads(l) for l in out.splitlines() if l.strip()]
    except Exception:
        return None


def qdrant_info(url: str = "http://localhost:6333") -> Optional[Dict[str, Any]]:
    try:
        with urllib.request.urlopen(f"{url}/collections", timeout=3) as r:
            names = [c["name"] for c in json.load(r)["result"]["collections"]]
        info = {}
        for name in names:
            with urllib.request.urlopen(f"{url}/collections/{name}", timeout=3) as r:
                res = json.load(r)["result"]
            info[name] = {"points": res.get("points_count"), "vectors": res.get("vectors_count"),
                          "status": res.get("status")}
        return info
    except Exception:
        return None


def verdict(peak_mem_used_pct_available_min: float, peak_swap_mb: float, cpu_p95: float) -> Dict[str, Any]:
    reasons = []
    if peak_mem_used_pct_available_min < MIN_AVAILABLE_MEM_PCT:
        reasons.append(f"available memory fell to {peak_mem_used_pct_available_min}% (< {MIN_AVAILABLE_MEM_PCT}%)")
    if peak_swap_mb > MAX_SWAP_USED_MB:
        reasons.append(f"swap used peaked at {peak_swap_mb} MB (> {MAX_SWAP_USED_MB} MB)")
    if cpu_p95 > MAX_CPU_PCT_P95:
        reasons.append(f"CPU p95 {cpu_p95}% (> {MAX_CPU_PCT_P95}%)")
    return {"upgrade_to_t3_small": bool(reasons), "reasons": reasons or ["all measurements within thresholds"]}


def sample(seconds: int, interval: float) -> Dict[str, Any]:
    mem_samples, cpu_samples = [], []
    prev = parse_cpu_times(open("/proc/stat").read())
    end = time.time() + seconds
    while True:
        time.sleep(interval)
        mem_samples.append(parse_meminfo(open("/proc/meminfo").read()))
        cur = parse_cpu_times(open("/proc/stat").read())
        if prev and cur:
            cpu_samples.append(cpu_percent(prev, cur))
        prev = cur
        if time.time() >= end:
            break
    cpu_sorted = sorted(cpu_samples)
    p95 = cpu_sorted[min(len(cpu_sorted) - 1, int(0.95 * len(cpu_sorted)))] if cpu_sorted else 0.0
    return {
        "samples": len(mem_samples),
        "min_available_mb": min(m["mem_available_mb"] for m in mem_samples),
        "min_available_pct": min(m["mem_available_pct"] for m in mem_samples),
        "peak_used_mb": max(m["mem_used_mb"] for m in mem_samples),
        "peak_swap_used_mb": max(m["swap_used_mb"] for m in mem_samples),
        "cpu_mean_pct": round(sum(cpu_samples) / len(cpu_samples), 1) if cpu_samples else 0.0,
        "cpu_p95_pct": p95,
        "cpu_max_pct": max(cpu_samples) if cpu_samples else 0.0,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Measure host memory/CPU used by the Pedix stack (Linux)")
    p.add_argument("--seconds", type=int, default=60, help="how long to sample (run load meanwhile)")
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument("--qdrant-url", default="http://localhost:6333")
    p.add_argument("--output", default=None, help="write the JSON report here")
    args = p.parse_args(argv)
    if not os.path.exists("/proc/meminfo"):
        print("This script reads /proc: run it on the Linux host (EC2), not on Windows/macOS.")
        return 1

    print(f"Sampling for {args.seconds}s every {args.interval}s - generate load now (chat or eval)...")
    snap = parse_meminfo(open("/proc/meminfo").read())
    s = sample(args.seconds, args.interval)
    report = {
        "at_start": snap, "sampled": s, "top_processes": top_processes(),
        "docker": docker_stats(), "qdrant": qdrant_info(args.qdrant_url),
        "thresholds": {"min_available_mem_pct": MIN_AVAILABLE_MEM_PCT,
                       "max_swap_used_mb": MAX_SWAP_USED_MB, "max_cpu_p95_pct": MAX_CPU_PCT_P95},
        "verdict": verdict(s["min_available_pct"], s["peak_swap_used_mb"], s["cpu_p95_pct"]),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print(f"\nSaved to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
