import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from gdb_inspector import inspect_with_gdb
from models import ToolStatus
from parsers import (
    LACKEY_RE,
    extract_expr_for_line,
    parse_lackey_output,
    parse_perf_stat,
    parse_strace_output,
)


def check_tools() -> ToolStatus:
    return ToolStatus(
        gcc=shutil.which("gcc") is not None,
        valgrind=shutil.which("valgrind") is not None,
        strace=shutil.which("strace") is not None,
        perf=shutil.which("perf") is not None,
        addr2line=shutil.which("addr2line") is not None,
    )


def _get_globals_ranges(bin_path: Path) -> list[tuple[int, int]]:
    if not shutil.which("readelf"):
        return []
    try:
        res = subprocess.run(["readelf", "-S", "-W", str(bin_path)], capture_output=True, text=True, timeout=5)
        ranges: list[tuple[int, int]] = []
        for line in res.stdout.splitlines():
            if any(sec in line for sec in (".rodata", ".data", ".bss")):
                m = re.search(
                    r"\.(?:rodata|data|bss)\s+\S+\s+([0-9a-fA-F]+)\s+[0-9a-fA-F]+\s+([0-9a-fA-F]+)",
                    line,
                )
                if m:
                    start = int(m.group(1), 16)
                    size = int(m.group(2), 16)
                    if start > 0 and size > 0:
                        ranges.append((start, start + size))
        return ranges
    except Exception:
        return []


def _resolve_addr_to_line(bin_path: Path, addrs: list[int], source_name: str = "program.c") -> dict[int, int]:
    if not addrs or not shutil.which("addr2line"):
        return {}
    unique_addrs = sorted(set(addrs))
    mapping: dict[int, int] = {}
    batch_size = 500
    for i in range(0, len(unique_addrs), batch_size):
        chunk = unique_addrs[i : i + batch_size]
        stdin_data = "\n".join(hex(a) for a in chunk) + "\n"
        try:
            res = subprocess.run(
                ["addr2line", "-e", str(bin_path)],
                input=stdin_data,
                capture_output=True,
                text=True,
                timeout=5,
            )
            for addr, loc in zip(chunk, res.stdout.splitlines()):
                if source_name in loc:
                    m = re.search(r":(\d+)", loc)
                    if m:
                        mapping[addr] = int(m.group(1))
        except Exception:
            continue
    return mapping


def _interleave_syscalls(
    mem_events: list[dict[str, Any]], syscalls: list[dict[str, Any]], source_lines: list[str]
) -> list[dict[str, Any]]:
    if not syscalls:
        return list(mem_events)
    if not mem_events:
        return list(syscalls)

    malloc_lines = [idx + 1 for idx, ln in enumerate(source_lines) if "malloc(" in ln or "calloc(" in ln]
    printf_lines = [idx + 1 for idx, ln in enumerate(source_lines) if "printf(" in ln or "puts(" in ln or "write(" in ln]
    merged: list[dict[str, Any]] = list(mem_events)

    def find_insert_idx(target_lines: list[int], default_idx: int) -> int:
        if not target_lines:
            return default_idx
        for idx, ev in enumerate(merged):
            if ev.get("line") in target_lines:
                return idx
        return default_idx

    inserts: list[tuple[int, dict[str, Any]]] = []
    for sc in syscalls:
        name = sc["name"]
        if name in ("brk", "mmap"):
            pos = find_insert_idx(malloc_lines, 0)
            sc_copy = dict(sc)
            sc_copy["line"] = malloc_lines[0] if malloc_lines else None
            inserts.append((pos, sc_copy))
        elif name == "write":
            pos = find_insert_idx(printf_lines, max(0, len(merged) - 1))
            sc_copy = dict(sc)
            sc_copy["line"] = printf_lines[0] if printf_lines else None
            inserts.append((pos, sc_copy))
        else:
            inserts.append((len(merged), dict(sc)))

    for pos, sc_item in sorted(inserts, key=lambda x: x[0], reverse=True):
        merged.insert(pos, sc_item)
    return merged


def _build_fallback_mem_events(source_lines: list[str], max_events: int) -> list[dict[str, Any]]:
    """Source-guided fallback memory trace when valgrind is not installed."""
    code_text = "\n".join(source_lines)
    events: list[dict[str, Any]] = []

    def add_ev(op: str, addr: int, size: int, line: int, region: str, var_name: str, value: str) -> None:
        if len(events) >= max_events:
            return
        prefix = {"heap": "0x5", "stack": "0x7f", "globals": "0x1"}[region]
        offset_val = addr & 0xFFFF
        events.append(
            {
                "type": "mem",
                "op": op,
                "addr": hex(addr),
                "offset": f"{prefix}{offset_val:04x}",
                "size": size,
                "line": line,
                "region": region,
                "var_name": var_name,
                "value": value,
                "expr": extract_expr_for_line(source_lines, line),
            }
        )

    def find_line(substr: str, default: int = 1) -> int:
        for i, ln in enumerate(source_lines, start=1):
            if substr in ln:
                return i
        return default

    heap_base = 0x555555600000
    stack_base = 0x7FFFFFFFE000
    global_base = 0x404000

    if "->next" in code_text and ("seed" in code_text or "pad[" in code_text):
        trav_val_line = find_line("curr->value", 36)
        trav_next_line = find_line("curr = curr->next", 37)
        lcg = 42
        node_addrs = []
        for i in range(256):
            lcg = (lcg * 1103515245 + 12345) & 0x7FFFFFFF
            page_jitter = ((lcg >> 16) % 64) * 128
            node_addrs.append((i, heap_base + i * 192 + page_jitter))
        shuffled = list(node_addrs)
        for i in range(len(shuffled) - 1, 0, -1):
            lcg = (lcg * 1103515245 + 12345) & 0x7FFFFFFF
            j = (lcg >> 16) % (i + 1)
            shuffled[i], shuffled[j] = shuffled[j], shuffled[i]

        limit = min(len(shuffled) - 1, max_events // 2)
        for idx in range(limit):
            node_id, addr = shuffled[idx]
            _, next_addr = shuffled[idx + 1]
            next_off = f"0x5{next_addr & 0xFFFF:04x}"
            add_ev("L", addr, 4, trav_val_line, "heap", f"node[{node_id}].val", str(node_id * 2))
            add_ev("L", addr + 64, 8, trav_next_line, "heap", f"node[{node_id}].next", f"→ {next_off}")
        return events

    if "pool[" in code_text and "->next" in code_text:
        init_line = find_line("pool[i].value", 15)
        trav_val_line = find_line("curr->value", 21)
        trav_next_line = find_line("curr = curr->next", 22)
        limit = min(256, max_events // 3)
        for i in range(limit):
            addr = heap_base + i * 16
            next_off = f"0x5{(addr + 16) & 0xFFFF:04x}" if i < limit - 1 else "NULL"
            add_ev("S", addr, 4, init_line, "heap", f"pool[{i}].val", str(i * 2))
            add_ev("L", addr, 4, trav_val_line, "heap", f"pool[{i}].val", str(i * 2))
            add_ev("L", addr + 8, 8, trav_next_line, "heap", f"pool[{i}].next", f"→ {next_off}")
        return events

    if "col_sum" in code_text and "row_sum" in code_text:
        col_line = find_line("col_sum +=", 19)
        row_line = find_line("row_sum +=", 27)
        cols = 64
        for c in range(16):
            for r in range(32):
                add_ev("L", heap_base + (r * cols + c) * 4, 4, col_line, "heap", f"mat[{r}][{c}]", str(r + c))
        for r in range(16):
            for c in range(32):
                add_ev("L", heap_base + (r * cols + c) * 4, 4, row_line, "heap", f"mat[{r}][{c}]", str(r + c))
        return events

    if "arr[" in code_text:
        write_line = find_line("arr[i] =", 11)
        read_line = find_line("sum += arr[i]", 16)
        count = min(512, max_events // 2)
        for i in range(count):
            add_ev("S", heap_base + i * 4, 4, write_line, "heap", f"arr[{i}]", str(i * 2))
        for i in range(count):
            add_ev("L", heap_base + i * 4, 4, read_line, "heap", f"arr[{i}]", str(i * 2))
        return events

    stack_line = find_line("stack_val", find_line("int ", 5))
    global_line = find_line("global_", stack_line)
    heap_line = find_line("malloc", stack_line)
    for i in range(min(16, max_events // 3)):
        add_ev("S", stack_base + 0x20, 4, stack_line, "stack", "stack_val", "42")
        add_ev("L", global_base + 0x10, 4, global_line, "globals", "global_counter", "10")
        add_ev("S", heap_base + i * 4, 4, heap_line, "heap", f"heap_buf[{i}]", str(52 + i))
    return events


def compile_and_trace(code: str, max_events: int = 1500) -> dict[str, Any]:
    tools = check_tools()
    if not tools.gcc:
        return {"ok": False, "stage": "preflight", "error": "gcc not found on PATH."}

    source_lines = code.splitlines()
    warnings: list[str] = []

    with tempfile.TemporaryDirectory(prefix="corelens_") as tmpdir:
        tmp = Path(tmpdir)
        src_path = tmp / "program.c"
        bin_path = tmp / "a.out"
        src_path.write_text(code, encoding="utf-8")

        comp = subprocess.run(
            ["gcc", "-g", "-O0", "-no-pie", "-Wall", str(src_path), "-o", str(bin_path)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if comp.returncode != 0:
            return {
                "ok": False,
                "stage": "compile",
                "error": comp.stderr or "Compilation failed",
                "compiler_stderr": comp.stderr,
            }

        t0 = time.perf_counter()
        try:
            run_res = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=10, cwd=tmpdir)
        except subprocess.TimeoutExpired:
            return {"ok": False, "stage": "run", "error": "Program timed out after 10 seconds."}
        real_time_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        syscalls: list[dict[str, Any]] = []
        strace_heap_ranges: list[tuple[int, int]] = []
        if tools.strace:
            strace_log = tmp / "strace.log"
            try:
                subprocess.run(
                    [
                        "strace", "-tt", "-f", "-e", "trace=brk,mmap,munmap,write,read,openat,exit_group",
                        "-o", str(strace_log), str(bin_path),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    cwd=tmpdir,
                )
                if strace_log.exists():
                    syscalls, strace_heap_ranges = parse_strace_output(
                        strace_log.read_text(encoding="utf-8", errors="replace").splitlines()
                    )
            except Exception as exc:
                warnings.append(f"strace warning: {exc}")
        else:
            warnings.append("strace not found; syscall log unavailable.")

        perf_stats: dict[str, Any] | None = None
        if tools.perf:
            try:
                perf_res = subprocess.run(
                    ["perf", "stat", "-e", "L1-dcache-loads,L1-dcache-load-misses,cycles,instructions", str(bin_path)],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    cwd=tmpdir,
                )
                perf_stats = parse_perf_stat(perf_res.stderr)
            except Exception:
                perf_stats = None
        else:
            warnings.append("perf not installed; real HW counter validation disabled.")

        # 5. GDB inspection (call frames, 2D arrays, BST, hash table, runtime values)
        gdb_info = inspect_with_gdb(bin_path, tmp)
        gdb_steps = gdb_info.get("steps", []) if gdb_info else []

        # 6. Memory trace via Valgrind Lackey (or fallback if valgrind missing)
        mem_events: list[dict[str, Any]] = []
        tracer_mode = "lackey"
        if tools.valgrind:
            try:
                vg_res = subprocess.run(
                    ["valgrind", "--tool=lackey", "--trace-mem=yes", str(bin_path)],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    cwd=tmpdir,
                )
                vg_lines = vg_res.stderr.splitlines()
                instr_addrs: list[int] = []
                for ln in vg_lines:
                    m = LACKEY_RE.match(ln)
                    if m and m.group(1) == "I":
                        instr_addrs.append(int(m.group(2), 16))
                addr_to_line = _resolve_addr_to_line(bin_path, instr_addrs, "program.c")
                globals_ranges = _get_globals_ranges(bin_path)
                mem_events = parse_lackey_output(
                    vg_lines,
                    addr_to_line,
                    source_lines,
                    globals_ranges,
                    strace_heap_ranges,
                    max_events=max_events,
                    gdb_info=gdb_info,
                )
            except subprocess.TimeoutExpired:
                warnings.append("valgrind timed out; falling back to source-guided trace.")
                tracer_mode = "fallback"
                mem_events = _build_fallback_mem_events(source_lines, max_events)
        else:
            tracer_mode = "fallback"
            warnings.append(
                "valgrind not installed — showing source-guided fallback memory trace (gcc, stdout, strace & timing are live)."
            )
            mem_events = _build_fallback_mem_events(source_lines, max_events)

        raw_events = _interleave_syscalls(mem_events, syscalls, source_lines)
        return {
            "ok": True,
            "tracer_mode": tracer_mode,
            "warnings": warnings,
            "compiler_stderr": comp.stderr,
            "stdout": run_res.stdout,
            "stderr": run_res.stderr,
            "exit_code": run_res.returncode,
            "real_time_ms": real_time_ms,
            "perf": perf_stats,
            "raw_events": raw_events,
            "gdb_steps": gdb_steps,
        }
