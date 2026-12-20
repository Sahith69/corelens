from collections import OrderedDict
from typing import Any
from models import CacheConfig


class _LRUCache:
    """Set-associative LRU cache model."""

    def __init__(self, total_size: int, line_size: int, associativity: int) -> None:
        self.line_size = max(16, line_size)
        self.associativity = max(1, associativity)
        total_lines = max(1, total_size // self.line_size)
        self.num_sets = max(1, total_lines // self.associativity)
        self.sets: list[OrderedDict[int, int]] = [OrderedDict() for _ in range(self.num_sets)]

    def access(self, addr: int) -> tuple[bool, int, int, int | None]:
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


def _format_explanation(
    expr: str,
    addr_hex: str,
    op: str,
    l1_hit: bool,
    l2_hit: bool,
    evicted_hex: str | None,
) -> str:
    op_word = "read" if op == "L" else ("write" if op == "S" else "modify")
    prefix = f"`{expr}`" if expr else f"mem {op_word}"
    if l1_hit:
        return f"{prefix} → {addr_hex} → L1 hit → served in ~4 cycles"
    if l2_hit:
        evict_note = f" (evicted {evicted_hex})" if evicted_hex else ""
        return f"{prefix} → {addr_hex} → L1 miss → L2 hit{evict_note}"
    evict_note = f" (evicted {evicted_hex})" if evicted_hex else ""
    return f"{prefix} → {addr_hex} → missed → fetched from RAM{evict_note}"


def _format_beginner_explanation(
    var_name: str,
    value: str,
    addr_hex: str,
    op: str,
    boxes_per_tray: int,
    l1_hit: bool,
) -> str:
    label = f"{var_name} = {value}" if (var_name and value) else (var_name or addr_hex)
    action = "wrote" if op == "S" else "read"
    if l1_hit:
        return f"{action} {label} ({addr_hex}) → inside the same {boxes_per_tray}-box fetch ✓"
    return f"{action} {label} ({addr_hex}) → new fetch of {boxes_per_tray} neighbouring boxes ✗"


def simulate_cache(
    raw_events: list[dict[str, Any]],
    config: CacheConfig,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    l1 = _LRUCache(config.l1_size, config.line_size, config.associativity)
    l2 = _LRUCache(max(config.l2_size, config.l1_size * 2), config.line_size, config.associativity)

    timeline: list[dict[str, Any]] = []
    t = 0

    total_accesses = 0
    l1_hits = 0
    l1_misses = 0
    l2_hits = 0
    ram_fetches = 0
    region_counts = {"heap": 0, "stack": 0, "globals": 0}

    for ev in raw_events:
        ev_type = ev.get("type")
        if ev_type == "syscall":
            timeline.append(
                {
                    "t": t,
                    "type": "syscall",
                    "name": ev["name"],
                    "args": ev.get("args", ""),
                    "ret": ev.get("ret", 0),
                    "line": ev.get("line"),
                    "note": ev.get("note", ""),
                    "explanation": f"syscall `{ev['name']}({ev.get('args', '')})` → {ev.get('ret', 0)}",
                }
            )
            t += 1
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
        var_name = ev.get("var_name", "")
        value = ev.get("value", "")
        points_to = ev.get("points_to")
        locals_snap = ev.get("locals")

        mem_t = t
        cache_t = t + 1
        t += 2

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

        total_accesses += 1
        evicted_hex = hex(l1_evicted) if l1_evicted is not None else None
        boxes_per_tray = max(1, config.line_size // 4)
        box_in_tray = max(0, min(boxes_per_tray - 1, (addr_int - l1_line) // 4))
        explanation = _format_explanation(expr, addr_hex, op, l1_hit, l2_hit, evicted_hex)
        beginner_explanation = _format_beginner_explanation(var_name, value, addr_hex, op, boxes_per_tray, l1_hit)

        timeline.append(
            {
                "t": mem_t,
                "type": "mem",
                "op": op,
                "addr": hex(addr_int),
                "offset": addr_hex,
                "line_addr": hex(l1_line),
                "box_in_tray": box_in_tray,
                "boxes_per_tray": boxes_per_tray,
                "size": size,
                "line": line,
                "region": region,
                "var_name": var_name,
                "value": value,
                "points_to": points_to,
                "locals": locals_snap,
                "expr": expr,
                "explanation": explanation,
                "beginner_explanation": beginner_explanation,
            }
        )
        timeline.append(
            {
                "t": cache_t,
                "type": "cache",
                "level": "L1",
                "result": "hit" if l1_hit else "miss",
                "fetched_from": fetched_from,
                "set": l1_set,
                "line_addr": hex(l1_line),
                "box_in_tray": box_in_tray,
                "boxes_per_tray": boxes_per_tray,
                "evicted": evicted_hex,
                "line": line,
                "region": region,
                "addr": hex(addr_int),
                "offset": addr_hex,
                "var_name": var_name,
                "value": value,
                "points_to": points_to,
                "locals": locals_snap,
                "expr": expr,
                "explanation": explanation,
                "beginner_explanation": beginner_explanation,
            }
        )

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
    return timeline, stats
