from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from xray.models import CacheConfig

console = Console()


def prompt_prediction(file_a: Path, file_b: Path | None = None) -> None:
    """Beginner 'predict first' prompt before running the trace."""
    if file_b is not None:
        console.print(
            Panel(
                f"[bold cyan]Predict first:[/bold cyan] Both [bold]{file_a.name}[/bold] and [bold]{file_b.name}[/bold] are O(n).\n"
                "Which one will have far fewer L1 cache misses, and why?",
                border_style="cyan",
            )
        )
        console.input("[dim]Type your guess (or press Enter to run): [/dim]")
    else:
        console.print(
            Panel(
                f"[bold cyan]Predict first:[/bold cyan] Running [bold]{file_a.name}[/bold].\n"
                "Do you expect a low (<15%) or high (>50%) L1 cache miss rate?",
                border_style="cyan",
            )
        )
        console.input("[dim]Type your guess (or press Enter to run): [/dim]")


def print_single_report(
    file_path: Path,
    trace_res: dict[str, Any],
    sim_res: dict[str, Any],
    config: CacheConfig,
) -> None:
    stats = sim_res["stats"]
    timeline = sim_res["timeline"]
    syscalls = [ev for ev in timeline if ev["type"] == "syscall"]

    table = Table(title=f"CoreLens X-Ray Report: {file_path.name}", show_header=True, header_style="bold cyan")
    table.add_column("Metric", style="bold")
    table.add_column("Value", justify="right")

    table.add_row("Tracer Mode", str(trace_res.get("tracer_mode", "unknown")))
    table.add_row("Cache Config", f"L1 {config.l1_size // 1024}KB · {config.line_size}B line · {config.associativity}-way")
    table.add_row("Total Memory Accesses", str(stats["total_accesses"]))
    table.add_row("L1 Hits", f"[green]{stats['l1_hits']}[/green]")
    table.add_row("L1 Misses", f"[red]{stats['l1_misses']}[/red]")
    table.add_row("L1 Miss Rate (Simulated)", f"[bold]{stats['miss_rate']}%[/bold]")
    table.add_row("L2 Hits / RAM Fetches", f"{stats['l2_hits']} / {stats['ram_fetches']}")
    table.add_row(
        "Regions (heap / stack / globals)",
        f"{stats['region_counts']['heap']} / {stats['region_counts']['stack']} / {stats['region_counts']['globals']}",
    )
    table.add_row("Real Wall-Clock Time", f"{trace_res.get('real_time_ms', '—')} ms")

    perf = trace_res.get("perf")
    if perf:
        table.add_row("perf L1 Miss Rate (Real HW)", f"{perf.get('real_miss_rate', 'N/A')}%")
        if "cycles" in perf:
            table.add_row("perf Cycles", f"{perf['cycles']:,}")
    else:
        table.add_row("perf HW Counters", "[dim]unavailable (install perf)[/dim]")

    console.print(table)

    if syscalls:
        sc_table = Table(title=f"Syscalls ({len(syscalls)})", show_header=True, header_style="bold magenta")
        sc_table.add_column("t", justify="right", style="dim")
        sc_table.add_column("Syscall", style="bold")
        sc_table.add_column("Args")
        sc_table.add_column("Ret", justify="right")
        sc_table.add_column("Note", style="dim")
        for sc in syscalls[:15]:
            sc_table.add_row(str(sc["t"]), sc["name"], sc["args"], str(sc["ret"]), sc.get("note", ""))
        console.print(sc_table)

    stdout_txt = (trace_res.get("stdout") or "").strip()
    if stdout_txt:
        console.print(Panel(stdout_txt, title="Program Output", border_style="green"))

    for w in trace_res.get("warnings", []):
        console.print(f"[yellow]Note:[/yellow] {w}")


def print_compare_report(
    file_a: Path,
    res_a: dict[str, Any],
    sim_a: dict[str, Any],
    file_b: Path,
    res_b: dict[str, Any],
    sim_b: dict[str, Any],
    config: CacheConfig,
) -> None:
    sa = sim_a["stats"]
    sb = sim_b["stats"]

    table = Table(
        title=f"Side-by-Side Comparison ({config.l1_size // 1024}KB L1, {config.line_size}B lines, {config.associativity}-way)",
        show_header=True,
        header_style="bold cyan",
    )
    table.add_column("Metric", style="bold")
    table.add_column(file_a.name, justify="right")
    table.add_column(file_b.name, justify="right")

    table.add_row("Total Accesses", str(sa["total_accesses"]), str(sb["total_accesses"]))
    table.add_row("L1 Hits", f"[green]{sa['l1_hits']}[/green]", f"[green]{sb['l1_hits']}[/green]")
    table.add_row("L1 Misses", f"[red]{sa['l1_misses']}[/red]", f"[red]{sb['l1_misses']}[/red]")
    table.add_row("L1 Miss Rate", f"[bold]{sa['miss_rate']}%[/bold]", f"[bold]{sb['miss_rate']}%[/bold]")
    table.add_row("RAM Fetches", str(sa["ram_fetches"]), str(sb["ram_fetches"]))
    table.add_row("Real Wall Time", f"{res_a.get('real_time_ms')} ms", f"{res_b.get('real_time_ms')} ms")

    console.print(table)
