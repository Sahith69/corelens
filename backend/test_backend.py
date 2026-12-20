from fastapi.testclient import TestClient

from cache_sim import simulate_cache
from main import app
from models import CacheConfig
from parsers import parse_lackey_output, parse_perf_stat, parse_strace_output


def test_cache_sim_sequential_array_miss_rate():
    raw_events = [
        {"type": "mem", "op": "L", "addr": hex(0x500000 + i * 4), "size": 4, "line": 10, "region": "heap"}
        for i in range(64)
    ]
    timeline, stats = simulate_cache(raw_events, CacheConfig(l1_size=32768, l2_size=262144, line_size=64, associativity=8))
    assert stats["total_accesses"] == 64
    assert stats["l1_misses"] == 4
    assert stats["l1_hits"] == 60
    assert stats["miss_rate"] == 6.25
    assert len(timeline) == 128


def test_cache_sim_scattered_list_high_miss_rate():
    raw_events = [
        {"type": "mem", "op": "L", "addr": hex(0x500000 + i * 256), "size": 8, "line": 20, "region": "heap"}
        for i in range(32)
    ]
    _, stats = simulate_cache(raw_events, CacheConfig())
    assert stats["l1_misses"] == 32
    assert stats["miss_rate"] == 100.0


def test_parse_lackey_filters_libc():
    lines = [
        "I  0400100,3",
        " L 7ff000100,4",
        "I  0401120,4",
        " L 0500000,4",
        "I  0401130,4",
        " S 7fffffffe200,8",
    ]
    addr_to_line = {0x401120: 12, 0x401130: 13}
    source = [""] * 11 + ["sum += arr[i];", "int stack_val = 42;"]
    events = parse_lackey_output(lines, addr_to_line, source, [], [])
    assert len(events) == 2
    assert events[0]["line"] == 12
    assert events[0]["var_name"] == "arr[0]"
    assert events[1]["line"] == 13
    assert events[1]["region"] == "stack"


def test_parse_strace_and_perf():
    strace_lines = [
        '12:00:00.000001 brk(0x555555600000) = 0x555555621000',
        '12:00:00.000100 write(1, "hello\\n", 6) = 6',
    ]
    syscalls, heap_ranges = parse_strace_output(strace_lines)
    assert len(syscalls) == 2
    assert syscalls[0]["name"] == "brk"
    assert syscalls[1]["name"] == "write"
    assert len(heap_ranges) == 0

    perf_text = "10,240 L1-dcache-loads\n640 L1-dcache-load-misses\n"
    perf = parse_perf_stat(perf_text)
    assert perf is not None
    assert perf["L1-dcache-loads"] == 10240
    assert perf["real_miss_rate"] == 6.25


def test_api_health_demos_run_and_resimulate():
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    r_demos = client.get("/api/demos")
    assert r_demos.status_code == 200
    demos = r_demos.json()["demos"]
    assert len(demos) == 5

    r_run = client.post("/api/run", json={"code": demos[0]["code"]})
    assert r_run.status_code == 200
    data = r_run.json()
    assert data["ok"] is True
    assert "Array sum = 16256" in data["stdout"]
    assert data["stats"]["miss_rate"] < 15.0

    r_resim = client.post(
        "/api/resimulate",
        json={
            "run_id": data["run_id"],
            "cache_config": {"l1_size": 32768, "l2_size": 262144, "line_size": 16, "associativity": 8},
        },
    )
    assert r_resim.status_code == 200
    assert r_resim.json()["stats"]["miss_rate"] > data["stats"]["miss_rate"]
