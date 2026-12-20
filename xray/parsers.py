import re
from typing import Any

LACKEY_RE = re.compile(r"^\s*([ILSM])\s+([0-9a-fA-F]+),(\d+)")
STRACE_RE = re.compile(
    r"^(?:\[pid\s+\d+\]\s+)?(\d+:\d+:\d+\.\d+)\s+([a-zA-Z0-9_]+)\((.*)\)\s+=\s+(-?\d+|0x[0-9a-fA-F]+|\?)"
)


def extract_expr_for_line(source_lines: list[str], line_num: int) -> str:
    """Return a trimmed, concise C expression from the given 1-based source line."""
    if 1 <= line_num <= len(source_lines):
        raw = source_lines[line_num - 1].strip()
        if len(raw) > 48:
            return raw[:45] + "..."
        return raw
    return ""


def classify_region(
    addr: int,
    globals_ranges: list[tuple[int, int]],
    heap_ranges: list[tuple[int, int]],
    stack_hint: int | None = None,
) -> str:
    """Classify a virtual address as 'globals', 'heap', or 'stack'."""
    for start, end in globals_ranges:
        if start <= addr < end:
            return "globals"
    for start, end in heap_ranges:
        if start <= addr < end:
            return "heap"
    if stack_hint is not None and abs(addr - stack_hint) < 16 * 1024 * 1024:
        return "stack"
    if addr >= 0x700000000000:
        return "stack"
    if globals_ranges and addr < globals_ranges[-1][1] + 0x200000:
        return "globals"
    return "heap"


def normalize_offset(addr: int, region: str, bases: dict[str, int]) -> str:
    """Normalize ASLR address to a clean, consistent offset per region."""
    if region not in bases:
        bases[region] = addr & ~0xFFF
    offset = addr - bases[region]
    if offset < 0:
        bases[region] = addr & ~0xFFF
        offset = addr - bases[region]
    prefix = {"heap": "0x5", "stack": "0x7f", "globals": "0x1"}[region]
    return f"{prefix}{offset:03x}"


def parse_lackey_output(
    lines: list[str],
    addr_to_line: dict[int, int],
    source_lines: list[str],
    globals_ranges: list[tuple[int, int]],
    heap_ranges: list[tuple[int, int]],
    max_events: int = 1500,
) -> list[dict[str, Any]]:
    """
    Parse valgrind --tool=lackey --trace-mem=yes output.
    Filters out libc/ld.so accesses by tracking the current instruction's source line.
    """
    events: list[dict[str, Any]] = []
    current_line: int | None = None
    region_bases: dict[str, int] = {}

    for raw in lines:
        m = LACKEY_RE.match(raw)
        if not m:
            continue
        op, addr_hex, size_str = m.group(1), m.group(2), m.group(3)
        addr = int(addr_hex, 16)
        size = int(size_str)

        if op == "I":
            current_line = addr_to_line.get(addr)
            continue

        if current_line is None:
            continue

        region = classify_region(addr, globals_ranges, heap_ranges)
        offset = normalize_offset(addr, region, region_bases)
        expr = extract_expr_for_line(source_lines, current_line)

        events.append(
            {
                "type": "mem",
                "op": op,
                "addr": hex(addr),
                "offset": offset,
                "size": size,
                "line": current_line,
                "region": region,
                "expr": expr,
            }
        )
        if len(events) >= max_events:
            break

    return events


def parse_strace_output(lines: list[str]) -> tuple[list[dict[str, Any]], list[tuple[int, int]]]:
    """Parse `strace -tt -f` output. Returns (syscall_events, inferred_heap_ranges)."""
    syscalls: list[dict[str, Any]] = []
    heap_ranges: list[tuple[int, int]] = []
    brk_base: int | None = None
    seen_write_or_brk = False

    for raw in lines:
        m = STRACE_RE.match(raw.strip())
        if not m:
            continue
        _, name, args, ret = m.group(1), m.group(2), m.group(3), m.group(4)

        note = ""
        if name == "brk":
            note = "heap break (malloc/free)"
            if ret.startswith("0x"):
                val = int(ret, 16)
                if brk_base is None:
                    brk_base = val
                elif val > brk_base:
                    heap_ranges.append((brk_base, val))
                    brk_base = val
            seen_write_or_brk = True
        elif name == "mmap" and "MAP_ANONYMOUS" in args:
            note = "anonymous mmap (heap/allocator)"
            if ret.startswith("0x"):
                val = int(ret, 16)
                parts = [p.strip() for p in args.split(",")]
                if len(parts) >= 2 and parts[1].isdigit():
                    heap_ranges.append((val, val + int(parts[1])))
            seen_write_or_brk = True
        elif name == "write":
            note = "stdout write (printf)"
            seen_write_or_brk = True
        elif name in ("exit_group", "exit"):
            note = "process exit"
        elif not seen_write_or_brk and name in (
            "openat",
            "fstat",
            "newfstatat",
            "close",
            "read",
            "mprotect",
            "pread64",
            "arch_prctl",
            "set_tid_address",
            "set_robust_list",
            "rseq",
            "prlimit64",
            "getrandom",
            "access",
            "execve",
        ):
            continue

        short_args = args if len(args) <= 56 else args[:53] + "..."
        syscalls.append(
            {
                "type": "syscall",
                "name": name,
                "args": short_args,
                "ret": ret,
                "note": note,
            }
        )

    return syscalls, heap_ranges


def parse_perf_stat(stderr_text: str) -> dict[str, Any] | None:
    """Parse `perf stat` output for L1-dcache-loads, L1-dcache-load-misses, cycles, instructions."""
    if not stderr_text:
        return None
    result: dict[str, Any] = {}
    for line in stderr_text.splitlines():
        clean = line.strip().replace(",", "")
        m = re.match(r"^(\d+)\s+([a-zA-Z0-9_-]+)", clean)
        if m:
            val, metric = int(m.group(1)), m.group(2)
            result[metric] = val
    if not result:
        return None
    loads = result.get("L1-dcache-loads", 0)
    misses = result.get("L1-dcache-load-misses", 0)
    if loads > 0:
        result["real_miss_rate"] = round((misses / loads) * 100.0, 2)
    return result
