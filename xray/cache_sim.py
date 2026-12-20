from collections import OrderedDict
from typing import Any

from xray.models import CacheConfig


class _LRUCache:
    """Set-associative LRU cache model."""

    def __init__(self, total_size: int, line_size: int, associativity: int) -> None:
        self.line_size = max(16, line_size)
        self.associativity = max(1, associativity)
        total_lines = max(1, total_size // self.line_size)
        self.num_sets = max(1, total_lines // self.associativity)
        self.sets: list[OrderedDict[int, int]] = [OrderedDict() for _ in range(self.num_sets)]

    def access(self, addr: int) -> tuple[bool, int, int, int | None]:
        """Return (hit, set_idx, line_addr, evicted_line_addr)."""
        line_addr = addr & ~(self.line_size - 1)
        block_num = line_addr // self.line_size
        set_idx = block_num % self.num_sets
        tag = block_num // self.num_sets

        cache_set = self.sets[set_idx]
        if tag in cache_set:
            cache_set.move_to_end(tag)
            return True, set_idx, line_addr, None

        evicted_addr: int | None = None
        if len(cache_set) >= self.associativity:
            _, evicted_line = cache_set.popitem(last=False)
            evicted_addr = evicted_line

        cache_set[tag] = line_addr
        return False, set_idx, line_addr, evicted_addr


def _format_caption(
    expr: str,
    addr_hex: str,
    op: str,
    size: int,
    region: str,
    line_size: int,
    l1_hit: bool,
    l2_hit: bool,
    was_evicted_before: bool,
    evicted_hex: str | None,
) -> str:
    op_word = "READ" if op == "L" else ("WRITE" if op == "S" else "MODIFY")
    what = f"{op_word} {size}B ({region} @ {addr_hex})"
    if expr:
        what = f"`{expr}`  •  {what}"

    if l1_hit:
        return f"{what}\n↳ L1 HIT (4 cycles) — already in {line_size}B cache line!"
    if l2_hit:
        reason = "capacity/conflict miss (evicted earlier)" if was_evicted_before else "cold miss in L1"
        return f"{what}\n↳ L2 HIT (12 cycles) — {reason}, found in L2"
    reason = "evicted earlier from L1/L2" if was_evicted_before else f"first access to this {line_size}B line (cold miss)"
    ev = f" · evicted {evicted_hex}" if evicted_hex else ""
    return f"{what}\n↳ RAM FETCH (200 cycles) — {reason}{ev}"


def simulate_cache(
    raw_events: list[dict[str, Any]],
    config: CacheConfig,
    snapshot_interval: int = 100,
) -> dict[str, Any]:
    """
    Pure function of (raw_events, config).
    Returns {timeline, stats, snapshots} where snapshots every 100 steps enable fast rewind.
    """
    l1 = _LRUCache(config.l1_size, config.line_size, config.associativity)
    l2 = _LRUCache(max(config.l2_size, config.l1_size * 2), config.line_size, config.associativity)

    timeline: list[dict[str, Any]] = []
    snapshots: dict[int, dict[str, Any]] = {}

    l1_hits = 0
    l1_misses = 0
    l2_hits = 0
    ram_fetches = 0
    region_counts = {"heap": 0, "stack": 0, "globals": 0}
    line_states: dict[str, dict[str, Any]] = {}
    seen_lines: set[str] = set()

    for step_idx, ev in enumerate(raw_events):
        if step_idx % snapshot_interval == 0:
            snapshots[step_idx] = {
                "l1_hits": l1_hits,
                "l1_misses": l1_misses,
                "l2_hits": l2_hits,
                "ram_fetches": ram_fetches,
                "region_counts": dict(region_counts),
                "line_states": {k: dict(v) for k, v in line_states.items()},
            }

        ev_type = ev.get("type")
        if ev_type == "syscall":
            note = ev.get("note") or "OS kernel call"
            timeline.append(
                {
                    "t": step_idx,
                    "type": "syscall",
                    "name": ev["name"],
                    "args": ev.get("args", ""),
                    "ret": ev.get("ret", 0),
                    "line": ev.get("line"),
                    "note": note,
                    "caption": f"SYSCALL {ev['name']}({ev.get('args', '')}) = {ev.get('ret', 0)}\n↳ Kernel trap — {note}",
                }
            )
            continue

        if ev_type != "mem":
            continue

        addr_int = int(ev["addr"], 16) if isinstance(ev["addr"], str) else int(ev["addr"])
        addr_hex = ev.get("offset") or hex(addr_int)
        region = ev.get("region", "heap")
        if region in region_counts:
            region_counts[region] += 1

        op = ev.get("op", "L")
        size = ev.get("size", 4)
        line = ev.get("line", 1)
        expr = ev.get("expr", "")

        l1_hit, l1_set, l1_line, l1_evicted = l1.access(addr_int)
        l2_hit = False
        fetched_from = "L1"

        if l1_hit:
            l1_hits += 1
        else:
            l1_misses += 1
            l2_hit, _, _, _ = l2.access(addr_int)
            if l2_hit:
                l2_hits += 1
                fetched_from = "L2"
            else:
                ram_fetches += 1
                fetched_from = "RAM"

        line_key = hex(l1_line)
        was_evicted_before = line_key in seen_lines and not l1_hit
        seen_lines.add(line_key)

        line_states[line_key] = {
            "line_addr": line_key,
            "region": region,
            "hit": l1_hit,
        }

        evicted_hex = hex(l1_evicted) if l1_evicted is not None else None
        caption = _format_caption(
            expr,
            addr_hex,
            op,
            size,
            region,
            config.line_size,
            l1_hit,
            l2_hit,
            was_evicted_before,
            evicted_hex,
        )

        timeline.append(
            {
                "t": step_idx,
                "type": "mem",
                "op": op,
                "addr": hex(addr_int),
                "offset": addr_hex,
                "line_addr": line_key,
                "size": size,
                "line": line,
                "region": region,
                "expr": expr,
                "result": "hit" if l1_hit else "miss",
                "fetched_from": fetched_from,
                "set": l1_set,
                "evicted": evicted_hex,
                "caption": caption,
            }
        )

    total_accesses = l1_hits + l1_misses
    miss_rate = round((l1_misses / total_accesses) * 100.0, 2) if total_accesses > 0 else 0.0
    hit_rate = round(100.0 - miss_rate, 2) if total_accesses > 0 else 0.0

    stats = {
        "total_accesses": total_accesses,
        "l1_hits": l1_hits,
        "l1_misses": l1_misses,
        "l2_hits": l2_hits,
        "ram_fetches": ram_fetches,
        "hit_rate": hit_rate,
        "miss_rate": miss_rate,
        "num_sets": l1.num_sets,
        "ways": l1.associativity,
        "line_size": l1.line_size,
        "l1_size": config.l1_size,
        "l2_size": config.l2_size,
        "region_counts": region_counts,
    }
    return {"timeline": timeline, "stats": stats, "snapshots": snapshots}


def state_at_step(sim_result: dict[str, Any], target_step: int) -> dict[str, Any]:
    """
    Fast O(<=100) state reconstruction at `target_step` using 100-step snapshots.
    """
    timeline: list[dict[str, Any]] = sim_result["timeline"]
    snapshots: dict[int, dict[str, Any]] = sim_result["snapshots"]
    if not timeline:
        return {
            "l1_hits": 0,
            "l1_misses": 0,
            "l2_hits": 0,
            "ram_fetches": 0,
            "miss_rate": 0.0,
            "region_counts": {"heap": 0, "stack": 0, "globals": 0},
            "line_states": {},
            "syscalls": [],
            "current_line_addr": None,
        }

    clamped = max(0, min(target_step, len(timeline) - 1))
    snap_keys = [k for k in snapshots if k <= clamped]
    snap_idx = max(snap_keys) if snap_keys else 0
    snap = snapshots.get(snap_idx)

    if snap:
        l1_hits = snap["l1_hits"]
        l1_misses = snap["l1_misses"]
        l2_hits = snap["l2_hits"]
        ram_fetches = snap["ram_fetches"]
        region_counts = dict(snap["region_counts"])
        line_states = {k: dict(v) for k, v in snap["line_states"].items()}
        start = snap_idx
    else:
        l1_hits = 0
        l1_misses = 0
        l2_hits = 0
        ram_fetches = 0
        region_counts = {"heap": 0, "stack": 0, "globals": 0}
        line_states = {}
        start = 0

    current_line_addr: str | None = None
    for idx in range(start, clamped + 1):
        ev = timeline[idx]
        if ev["type"] != "mem":
            continue
        if ev["result"] == "hit":
            l1_hits += 1
        else:
            l1_misses += 1
            if ev["fetched_from"] == "L2":
                l2_hits += 1
            else:
                ram_fetches += 1
        reg = ev.get("region", "heap")
        if reg in region_counts:
            region_counts[reg] += 1
        laddr = ev["line_addr"]
        current_line_addr = laddr
        line_states[laddr] = {
            "line_addr": laddr,
            "region": reg,
            "hit": ev["result"] == "hit",
        }

    syscalls = [ev for ev in timeline[: clamped + 1] if ev["type"] == "syscall"]
    total = l1_hits + l1_misses
    miss_rate = round((l1_misses / total) * 100.0, 1) if total > 0 else 0.0

    return {
        "l1_hits": l1_hits,
        "l1_misses": l1_misses,
        "l2_hits": l2_hits,
        "ram_fetches": ram_fetches,
        "miss_rate": miss_rate,
        "region_counts": region_counts,
        "line_states": line_states,
        "syscalls": syscalls,
        "current_line_addr": current_line_addr,
    }
