import asyncio
from pathlib import Path

from xray.cache_sim import simulate_cache, state_at_step
from xray.cli import main
from xray.models import CacheConfig
from xray.parsers import parse_lackey_output, parse_perf_stat, parse_strace_output
from xray.tui import XRayTUI

DEMOS_DIR = Path(__file__).resolve().parent.parent / "demos"


def test_cache_sim_and_snapshots_rewind():
    raw_events = [
        {"type": "mem", "op": "L", "addr": hex(0x500000 + i * 4), "size": 4, "line": 10, "region": "heap"}
        for i in range(256)
    ]
    sim = simulate_cache(raw_events, CacheConfig(l1_size=32768, l2_size=262144, line_size=64, associativity=8))
    assert sim["stats"]["total_accesses"] == 256
    assert sim["stats"]["l1_misses"] == 16
    assert sim["stats"]["miss_rate"] == 6.25

    # Rewind/step using 100-step snapshots
    s150 = state_at_step(sim, 150)
    s50 = state_at_step(sim, 50)
    assert s150["l1_hits"] + s150["l1_misses"] == 151
    assert s50["l1_hits"] + s50["l1_misses"] == 51


def test_parse_lackey_strace_perf():
    lines = [
        "I  0400100,3",
        " L 7fffffffe100,4",
        "I  0401120,4",
        " L 0500000,4",
        " S 7fffffffe200,8",
    ]
    addr_to_line = {0x401120: 12}
    source = [""] * 11 + ["sum += arr[i];"]
    events = parse_lackey_output(lines, addr_to_line, source, [], [])
    assert len(events) == 2
    assert events[0]["line"] == 12
    assert events[1]["region"] == "stack"

    syscalls, _ = parse_strace_output(['12:00:00.000100 write(1, "hello\\n", 6) = 6'])
    assert len(syscalls) == 1
    assert syscalls[0]["name"] == "write"

    perf = parse_perf_stat("10,240 L1-dcache-loads\n640 L1-dcache-load-misses\n")
    assert perf is not None
    assert perf["real_miss_rate"] == 6.25


def test_cli_report_and_compare():
    assert main(["check"]) == 0
    assert main(["demos"]) == 0
    assert main(["run", str(DEMOS_DIR / "array_traversal.c"), "--report"]) == 0
    assert (
        main(
            [
                "compare",
                str(DEMOS_DIR / "array_traversal.c"),
                str(DEMOS_DIR / "linked_list_traversal.c"),
                "--report",
            ]
        )
        == 0
    )


def test_tui_interactive_keybindings():
    async def _run():
        app = XRayTUI(file_a=DEMOS_DIR / "array_traversal.c", config=CacheConfig(), max_events=100)
        async with app.run_test() as pilot:
            await pilot.press("space")  # pause
            await pilot.press("right", "right", "left")
            assert app.playhead == 1
            await pilot.press("tab")  # syscalls
            assert app.view_mode == "syscalls"
            await pilot.press("m")  # memmap
            assert app.view_mode == "memmap"
            await pilot.press("m")  # back to xray
            assert app.view_mode == "xray"
            await pilot.press("plus")  # faster
            assert app.speed_idx == 2

    asyncio.run(_run())
