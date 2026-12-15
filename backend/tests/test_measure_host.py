"""Parsers and verdict logic of scripts/measure_host.py (no /proc access needed)."""

from scripts import measure_host as mh

MEMINFO = """MemTotal:        1006000 kB
MemFree:           50000 kB
MemAvailable:     200000 kB
SwapTotal:       2097152 kB
SwapFree:        2000000 kB
"""


def test_parse_meminfo():
    m = mh.parse_meminfo(MEMINFO)
    assert m["mem_total_mb"] == round(1006000 / 1024, 1)
    assert m["mem_available_pct"] == round(100 * 200000 / 1006000, 1)
    assert m["swap_used_mb"] == round((2097152 - 2000000) / 1024, 1)


def test_cpu_percent():
    a = mh.parse_cpu_times("cpu  100 0 100 800 0 0 0 0 0 0\n")
    b = mh.parse_cpu_times("cpu  150 0 150 900 0 0 0 0 0 0\n")
    assert mh.cpu_percent(a, b) == 50.0
    assert mh.cpu_percent(a, a) == 0.0


def test_verdict_ok_and_upgrade():
    assert mh.verdict(30.0, 0.0, 40.0)["upgrade_to_t3_small"] is False
    v = mh.verdict(8.0, 120.0, 95.0)
    assert v["upgrade_to_t3_small"] is True and len(v["reasons"]) == 3
