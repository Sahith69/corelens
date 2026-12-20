import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from xray.cache_sim import simulate_cache
from xray.models import CacheConfig
from xray.report import print_compare_report, print_single_report, prompt_prediction
from xray.tracer import check_tools, compile_and_trace
from xray.tui import XRayTUI

console = Console()


def _add_cache_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--cache-size", type=int, default=32768, help="L1 cache size in bytes (default: 32768)")
    parser.add_argument("--l2-size", type=int, default=262144, help="L2 cache size in bytes (default: 262144)")
    parser.add_argument("--line", type=int, default=64, help="Cache line size in bytes (default: 64)")
    parser.add_argument("--ways", type=int, default=8, help="Set associativity (default: 8)")
    parser.add_argument("--max-events", type=int, default=1500, help="Max memory events to trace (default: 1500)")
    parser.add_argument("--predict", action="store_true", help="Show 'predict first' prompt before running")
    parser.add_argument("--report", action="store_true", help="Print Rich table report instead of launching TUI")


def _cmd_run(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.exists():
        console.print(f"[red]Error:[/red] File not found: {path}")
        return 1

    if args.predict:
        prompt_prediction(path)

    cfg = CacheConfig(
        l1_size=args.cache_size,
        l2_size=args.l2_size,
        line_size=args.line,
        associativity=args.ways,
    )

    if args.report:
        code = path.read_text(encoding="utf-8")
        trace_res = compile_and_trace(code, max_events=args.max_events)
        if not trace_res.get("ok"):
            console.print(f"[red]Error ({trace_res.get('stage')}):[/red] {trace_res.get('error')}")
            return 1
        sim_res = simulate_cache(trace_res["raw_events"], cfg)
        print_single_report(path, trace_res, sim_res, cfg)
        return 0

    app = XRayTUI(file_a=path, config=cfg, max_events=args.max_events)
    app.run()
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    path_a = Path(args.file_a)
    path_b = Path(args.file_b)
    for p in (path_a, path_b):
        if not p.exists():
            console.print(f"[red]Error:[/red] File not found: {p}")
            return 1

    if args.predict:
        prompt_prediction(path_a, path_b)

    cfg = CacheConfig(
        l1_size=args.cache_size,
        l2_size=args.l2_size,
        line_size=args.line,
        associativity=args.ways,
    )

    if args.report:
        res_a = compile_and_trace(path_a.read_text(encoding="utf-8"), max_events=args.max_events)
        res_b = compile_and_trace(path_b.read_text(encoding="utf-8"), max_events=args.max_events)
        for p, r in ((path_a, res_a), (path_b, res_b)):
            if not r.get("ok"):
                console.print(f"[red]Error in {p.name}:[/red] {r.get('error')}")
                return 1
        sim_a = simulate_cache(res_a["raw_events"], cfg)
        sim_b = simulate_cache(res_b["raw_events"], cfg)
        print_compare_report(path_a, res_a, sim_a, path_b, res_b, sim_b, cfg)
        return 0

    app = XRayTUI(file_a=path_a, file_b=path_b, config=cfg, max_events=args.max_events)
    app.run()
    return 0


def _cmd_check() -> int:
    tools = check_tools()
    table = Table(title="CoreLens Tool Check (Linux only)", show_header=True, header_style="bold cyan")
    table.add_column("Tool")
    table.add_column("Status")
    table.add_column("Role")

    rows = [
        ("gcc", tools.gcc, "Compiles C with -g -O0 -no-pie"),
        ("valgrind", tools.valgrind, "Lackey memory load/store tracer (fallback if missing)"),
        ("strace", tools.strace, "Syscall tracer (brk/mmap/write)"),
        ("addr2line", tools.addr2line, "Maps instruction addresses to C lines"),
        ("perf", tools.perf, "Optional real hardware L1 counter validation"),
    ]
    for name, ok, role in rows:
        status = "[green]OK[/green]" if ok else "[yellow]MISSING[/yellow]"
        table.add_row(name, status, role)
    console.print(table)
    return 0


def _cmd_demos() -> int:
    demos_dir = Path(__file__).resolve().parent.parent / "demos"
    if not demos_dir.exists():
        console.print("[yellow]No demos/ directory found.[/yellow]")
        return 1
    table = Table(title="Built-in C Demos", show_header=True, header_style="bold cyan")
    table.add_column("File")
    table.add_column("Command")
    for p in sorted(demos_dir.glob("*.c")):
        rel = f"demos/{p.name}"
        table.add_row(p.name, f"xray run {rel}")
    console.print(table)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="xray",
        description="CoreLens: Linux Execution X-Ray in your terminal (cache, memory, syscalls).",
    )
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="Compile, trace, and replay a C program")
    p_run.add_argument("file", help="Path to C source file")
    _add_cache_flags(p_run)

    p_cmp = sub.add_parser("compare", help="Side-by-side comparison of two C programs (e.g. array vs list)")
    p_cmp.add_argument("file_a", help="First C source file")
    p_cmp.add_argument("file_b", help="Second C source file")
    _add_cache_flags(p_cmp)

    sub.add_parser("check", help="Check installed Linux tracing tools (gcc, valgrind, strace, perf)")
    sub.add_parser("demos", help="List built-in C demo programs")

    args = parser.parse_args(argv)
    if args.command is None:
        console.print("[bold cyan]CoreLens (xray)[/bold cyan] — Linux Execution X-Ray in your terminal\n")
        console.print("  [bold]1. Watch a C program execute step-by-step:[/bold]")
        console.print("     xray run demos/array_traversal.c\n")
        console.print("  [bold]2. Compare Array vs. Linked List side-by-side:[/bold]")
        console.print("     xray compare demos/array_traversal.c demos/linked_list_traversal.c\n")
        console.print("  [bold]3. Print a quick terminal report (no TUI):[/bold]")
        console.print("     xray run demos/array_traversal.c --report\n")
        console.print("  [bold]4. List all demos or check Linux tools:[/bold]")
        console.print("     xray demos   |   xray check")
        return 0
    if args.command == "run":
        return _cmd_run(args)
    if args.command == "compare":
        return _cmd_compare(args)
    if args.command == "check":
        return _cmd_check()
    if args.command == "demos":
        return _cmd_demos()
    return 1


if __name__ == "__main__":
    sys.exit(main())
