from pathlib import Path
from typing import Any

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Static

from xray.cache_sim import simulate_cache, state_at_step
from xray.models import CacheConfig
from xray.tracer import compile_and_trace

SPEED_PRESETS_MS = [1000, 500, 100, 10, 1]


def _format_speed(ms: int) -> str:
    return "1s" if ms == 1000 else f"{ms}ms"


def _render_address_strip(
    line_states: dict[str, dict[str, Any]],
    current_line_addr: str | None,
    region_filter: str,
    max_cells: int = 20,
) -> Text:
    """Render colored [■]/[□] cache-line blocks with a sliding window around current_line_addr."""
    items = [v for v in line_states.values() if v.get("region") == region_filter]
    txt = Text()
    if not items:
        txt.append("—", style="dim")
        return txt

    start = 0
    if len(items) > max_cells:
        cur_idx = next((i for i, it in enumerate(items) if it["line_addr"] == current_line_addr), len(items) - 1)
        half = max_cells // 2
        start = max(0, min(cur_idx - half, len(items) - max_cells))
    window = items[start : start + max_cells]

    if start > 0:
        txt.append("‹", style="dim")
    for it in window:
        is_cur = it["line_addr"] == current_line_addr
        is_hit = it["hit"]
        sym = "■" if is_hit else "□"
        if is_cur:
            bg = "bold black on bright_green" if is_hit else "bold white on bright_red"
            txt.append(f"[{sym}]", style=bg)
        else:
            txt.append(f"[{sym}]", style="green" if is_hit else "red")
    if start + max_cells < len(items):
        txt.append("›", style="dim")
    return txt


def _render_data_path(ev: dict[str, Any] | None) -> Text:
    """Render an inline, unambiguously aligned [CPU] -> [L1] -> [L2] -> [RAM] diagram."""
    txt = Text()
    if not ev:
        txt.append("[CPU] ───── [L1] ───── [L2] ───── [RAM]  (ready)", style="dim")
        return txt

    if ev["type"] == "syscall":
        txt.append("[CPU] ", style="bold cyan")
        txt.append("══●══▶ ", style="bold magenta")
        txt.append(f"[KERNEL: {ev['name']}()]", style="bold white on magenta")
        txt.append("  (OS syscall)", style="magenta")
        return txt

    fetched = ev.get("fetched_from", "L1")
    txt.append("[CPU]", style="bold cyan")
    if fetched == "L1":
        txt.append(" ══●══▶ ", style="bold green")
        txt.append("[L1]", style="bold black on green")
        txt.append(" ───── [L2] ───── [RAM]", style="dim")
        txt.append("  HIT (4 cyc)", style="bold green")
    elif fetched == "L2":
        txt.append(" ─────▶ ", style="yellow")
        txt.append("[L1]", style="yellow")
        txt.append(" ══●══▶ ", style="bold yellow")
        txt.append("[L2]", style="bold black on yellow")
        txt.append(" ───── [RAM]", style="dim")
        txt.append("  L2 HIT (12 cyc)", style="bold yellow")
    else:
        txt.append(" ─────▶ ", style="red")
        txt.append("[L1]", style="red")
        txt.append(" ─────▶ ", style="red")
        txt.append("[L2]", style="red")
        txt.append(" ══●══▶ ", style="bold red")
        txt.append("[RAM]", style="bold white on red")
        txt.append("  MISS (200 cyc)", style="bold red")
    return txt


class XRayTUI(App):
    """Interactive terminal Execution X-Ray powered by Textual."""

    CSS = """
    Screen {
        background: #0b0f17;
        color: #e2e8f0;
        layout: vertical;
    }
    #header-bar {
        height: 1;
        background: #111827;
        color: #38bdf8;
        padding: 0 1;
        text-style: bold;
    }
    #main-body {
        height: 1fr;
    }
    #code-panel {
        width: 42%;
        border: solid #334155;
        padding: 0 1;
        overflow-y: auto;
    }
    #right-panel {
        width: 58%;
        border: solid #334155;
        padding: 0 1;
        overflow-y: auto;
    }
    #alt-panel {
        width: 100%;
        border: solid #8b5cf6;
        padding: 0 1;
        overflow-y: auto;
    }
    #caption-bar {
        height: 4;
        border: solid #1e293b;
        background: #0f172a;
        padding: 0 1;
    }
    #output-bar {
        height: 3;
        border: solid #1e293b;
        background: #0b0f17;
        padding: 0 1;
    }
    #footer-bar {
        height: 1;
        background: #111827;
        color: #94a3b8;
        padding: 0 1;
    }
    .hidden {
        display: none;
    }
    """

    BINDINGS = [
        Binding("space", "toggle_play", "Play/Pause"),
        Binding("left", "step_back", "Step Back"),
        Binding("right", "step_forward", "Step Forward"),
        Binding("plus,equal", "speed_up", "Faster"),
        Binding("minus", "speed_down", "Slower"),
        Binding("tab", "toggle_syscalls", "Syscalls", priority=True),
        Binding("m", "toggle_memmap", "Mem Map"),
        Binding("r", "reload_trace", "Reload"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        file_a: Path,
        config: CacheConfig,
        max_events: int = 1500,
        file_b: Path | None = None,
    ) -> None:
        super().__init__()
        self.file_a = file_a
        self.file_b = file_b
        self.config = config
        self.max_events = max_events

        self.speed_idx = 1  # 500ms default
        self.playing = False  # Start paused so user can orient themselves first
        self.playhead = 0
        self.view_mode: str = "xray"  # "xray" | "syscalls" | "memmap"

        self.code_a_lines: list[str] = []
        self.trace_a: dict[str, Any] = {}
        self.sim_a: dict[str, Any] = {"timeline": [], "stats": {}, "snapshots": {}}

        self.trace_b: dict[str, Any] | None = None
        self.sim_b: dict[str, Any] | None = None

        self._mtime_a: float = 0.0
        self._mtime_b: float = 0.0
        self._play_timer = None

    def compose(self) -> ComposeResult:
        yield Static("", id="header-bar")
        with Horizontal(id="main-body"):
            yield Static("", id="code-panel")
            yield Static("", id="right-panel")
            yield Static("", id="alt-panel", classes="hidden")
        yield Static("", id="caption-bar")
        yield Static("", id="output-bar")
        yield Static(
            " [space] play/pause  [←/→] step  [+/-] speed  [tab] syscalls  [m] mem map  [r] reload  [q] quit",
            id="footer-bar",
        )

    def on_mount(self) -> None:
        self._load_traces()
        self._restart_play_timer()
        self.set_interval(1.0, self._check_file_watch)
        self._render_all()

    def _load_traces(self) -> None:
        src_a = self.file_a.read_text(encoding="utf-8")
        self._mtime_a = self.file_a.stat().st_mtime
        self.code_a_lines = src_a.splitlines()
        self.trace_a = compile_and_trace(src_a, max_events=self.max_events)
        if self.trace_a.get("ok"):
            self.sim_a = simulate_cache(self.trace_a["raw_events"], self.config)
        else:
            self.sim_a = {"timeline": [], "stats": {}, "snapshots": {}}

        if self.file_b is not None:
            src_b = self.file_b.read_text(encoding="utf-8")
            self._mtime_b = self.file_b.stat().st_mtime
            self.trace_b = compile_and_trace(src_b, max_events=self.max_events)
            if self.trace_b.get("ok"):
                self.sim_b = simulate_cache(self.trace_b["raw_events"], self.config)
            else:
                self.sim_b = {"timeline": [], "stats": {}, "snapshots": {}}

        self.playhead = 0

    def _check_file_watch(self) -> None:
        try:
            changed = self.file_a.stat().st_mtime != self._mtime_a
            if self.file_b is not None and self.file_b.stat().st_mtime != self._mtime_b:
                changed = True
            if changed:
                self._load_traces()
                self._render_all()
        except OSError:
            pass

    def _restart_play_timer(self) -> None:
        if self._play_timer is not None:
            self._play_timer.stop()
        interval_sec = SPEED_PRESETS_MS[self.speed_idx] / 1000.0
        self._play_timer = self.set_interval(interval_sec, self._on_tick)

    def _max_steps(self) -> int:
        len_a = len(self.sim_a["timeline"])
        len_b = len(self.sim_b["timeline"]) if self.sim_b else 0
        return max(len_a, len_b)

    def _on_tick(self) -> None:
        if not self.playing:
            return
        total = self._max_steps()
        if total == 0:
            return
        if self.playhead < total - 1:
            self.playhead += 1
            self._render_all()
        else:
            self.playing = False
            self._render_all()

    def action_toggle_play(self) -> None:
        total = self._max_steps()
        if total > 0 and self.playhead >= total - 1:
            self.playhead = 0
        self.playing = not self.playing
        self._render_all()

    def action_step_back(self) -> None:
        self.playing = False
        self.playhead = max(0, self.playhead - 1)
        self._render_all()

    def action_step_forward(self) -> None:
        self.playing = False
        total = self._max_steps()
        if total > 0:
            self.playhead = min(total - 1, self.playhead + 1)
        self._render_all()

    def action_speed_up(self) -> None:
        if self.speed_idx < len(SPEED_PRESETS_MS) - 1:
            self.speed_idx += 1
            self._restart_play_timer()
            self._render_all()

    def action_speed_down(self) -> None:
        if self.speed_idx > 0:
            self.speed_idx -= 1
            self._restart_play_timer()
            self._render_all()

    def action_toggle_syscalls(self) -> None:
        self.view_mode = "xray" if self.view_mode == "syscalls" else "syscalls"
        self._render_all()

    def action_toggle_memmap(self) -> None:
        self.view_mode = "xray" if self.view_mode == "memmap" else "memmap"
        self._render_all()

    def action_reload_trace(self) -> None:
        self._load_traces()
        self._render_all()

    def _render_all(self) -> None:
        total = self._max_steps()
        tl_a = self.sim_a["timeline"]
        ev_a = tl_a[min(self.playhead, len(tl_a) - 1)] if tl_a else None
        st_a = state_at_step(self.sim_a, self.playhead)

        speed_str = _format_speed(SPEED_PRESETS_MS[self.speed_idx])
        play_str = "▶ PLAYING" if self.playing else "⏸ PAUSED (Space=play, →=step)"
        mode_tag = self.trace_a.get("tracer_mode", "fallback")
        step_disp = f"{self.playhead + 1}/{total}" if total > 0 else "0/0"

        self.query_one("#header-bar", Static).update(
            f" xray │ {self.file_a.name} │ {play_str} │ step {step_disp} │ {speed_str} │ [{mode_tag}]"
        )

        code_panel = self.query_one("#code-panel", Static)
        right_panel = self.query_one("#right-panel", Static)
        alt_panel = self.query_one("#alt-panel", Static)

        if self.view_mode == "xray":
            code_panel.remove_class("hidden")
            right_panel.remove_class("hidden")
            alt_panel.add_class("hidden")
            self._render_code_panel(code_panel, ev_a)
            self._render_right_panel(right_panel, ev_a, st_a)
        elif self.view_mode == "syscalls":
            code_panel.add_class("hidden")
            right_panel.add_class("hidden")
            alt_panel.remove_class("hidden")
            self._render_syscalls_panel(alt_panel, st_a)
        else:
            code_panel.add_class("hidden")
            right_panel.add_class("hidden")
            alt_panel.remove_class("hidden")
            self._render_memmap_panel(alt_panel, ev_a, st_a)

        # Caption bar (2-line plain-English explanation)
        caption_widget = self.query_one("#caption-bar", Static)
        if not self.trace_a.get("ok"):
            caption_widget.update(Text(f"COMPILE ERROR:\n{self.trace_a.get('error', '')}", style="bold red"))
        elif ev_a:
            cap_style = "green" if ev_a.get("result") == "hit" else ("magenta" if ev_a["type"] == "syscall" else "red")
            caption_widget.update(Text(ev_a.get("caption", ""), style=cap_style))
        else:
            caption_widget.update("Press [Space] to play or [→] to step through execution.")

        # Output bar
        out_txt = (self.trace_a.get("stdout") or "").strip() or "(no stdout)"
        rt = self.trace_a.get("real_time_ms", "—")
        if self.trace_b is not None:
            out_b = (self.trace_b.get("stdout") or "").strip()
            rt_b = self.trace_b.get("real_time_ms", "—")
            self.query_one("#output-bar", Static).update(
                f"OUTPUT A ({self.file_a.name}): {out_txt} ({rt}ms)  |  B ({self.file_b.name}): {out_b} ({rt_b}ms)"
            )
        else:
            self.query_one("#output-bar", Static).update(f"OUTPUT: {out_txt}   (real time: {rt} ms)")

    def _render_code_panel(self, panel: Static, ev_a: dict[str, Any] | None) -> None:
        active_line = ev_a.get("line") if ev_a else None
        txt = Text()
        txt.append(f"1. CODE ({self.file_a.name})\n", style="bold cyan")

        total_lines = len(self.code_a_lines)
        max_show = 20
        start = 0
        if total_lines > max_show and active_line:
            start = max(0, min(active_line - 1 - max_show // 2, total_lines - max_show))
        end = min(total_lines, start + max_show)

        for idx in range(start, end):
            ln_num = idx + 1
            line_str = self.code_a_lines[idx]
            if ln_num == active_line:
                txt.append(f"▶ {ln_num:3d} {line_str}\n", style="bold black on yellow")
            else:
                txt.append(f"  {ln_num:3d} ", style="dim")
                txt.append(f"{line_str}\n", style="white")
        panel.update(txt)

    def _render_right_panel(self, panel: Static, ev_a: dict[str, Any] | None, st_a: dict[str, Any]) -> None:
        txt = Text()
        if self.sim_b is not None and self.file_b is not None:
            tl_b = self.sim_b["timeline"]
            ev_b = tl_b[min(self.playhead, len(tl_b) - 1)] if tl_b else None
            st_b = state_at_step(self.sim_b, self.playhead)

            txt.append(f"A: {self.file_a.name}  ", style="bold cyan")
            txt.append(f"(Hits {st_a['l1_hits']} · Misses {st_a['l1_misses']} · Rate {st_a['miss_rate']}%)\n", style="white")
            txt.append("  heap ", style="cyan")
            txt.append_text(_render_address_strip(st_a["line_states"], st_a["current_line_addr"], "heap", 20))
            txt.append("\n  ")
            txt.append_text(_render_data_path(ev_a))
            txt.append("\n" + "─" * 52 + "\n", style="dim")

            txt.append(f"B: {self.file_b.name}  ", style="bold magenta")
            txt.append(f"(Hits {st_b['l1_hits']} · Misses {st_b['l1_misses']} · Rate {st_b['miss_rate']}%)\n", style="white")
            txt.append("  heap ", style="cyan")
            txt.append_text(_render_address_strip(st_b["line_states"], st_b["current_line_addr"], "heap", 20))
            txt.append("\n  ")
            txt.append_text(_render_data_path(ev_b))
            panel.update(txt)
            return

        txt.append("2. MEMORY & CACHE  ", style="bold cyan")
        txt.append("(■ hit · □ miss · highlighted = current)\n", style="dim")
        txt.append("heap    ", style="cyan")
        txt.append_text(_render_address_strip(st_a["line_states"], st_a["current_line_addr"], "heap"))
        txt.append("\nstack   ", style="magenta")
        txt.append_text(_render_address_strip(st_a["line_states"], st_a["current_line_addr"], "stack"))
        if st_a["region_counts"].get("globals", 0) > 0:
            txt.append("\nglobals ", style="yellow")
            txt.append_text(_render_address_strip(st_a["line_states"], st_a["current_line_addr"], "globals"))

        txt.append("\n\n3. DATA PATH\n", style="bold cyan")
        txt.append_text(_render_data_path(ev_a))

        total_acc = st_a["l1_hits"] + st_a["l1_misses"]
        hit_pct = round((st_a["l1_hits"] / total_acc) * 100.0, 1) if total_acc > 0 else 0.0
        txt.append("\n\n4. RUNNING STATS\n", style="bold cyan")
        txt.append(f"L1 Hits: {st_a['l1_hits']} ({hit_pct}%)   ", style="green")
        txt.append(f"L1 Misses: {st_a['l1_misses']} ({st_a['miss_rate']}%)\n", style="red")
        txt.append(f"L2 Hits: {st_a['l2_hits']}   RAM Fetches: {st_a['ram_fetches']}", style="dim")
        panel.update(txt)

    def _render_syscalls_panel(self, panel: Static, st_a: dict[str, Any]) -> None:
        txt = Text()
        txt.append("SYSCALL LOG (strace -tt -f)  [press Tab to return]\n\n", style="bold magenta")
        syscalls = st_a["syscalls"]
        if not syscalls:
            txt.append("No syscalls reached yet at this step.", style="dim")
        else:
            for sc in syscalls[-18:]:
                txt.append(f"t={sc['t']:4d}  ", style="dim")
                txt.append(f"{sc['name']}", style="bold magenta")
                txt.append(f"({sc['args']}) = {sc['ret']}  ", style="white")
                if sc.get("note"):
                    txt.append(f"# {sc['note']}", style="cyan")
                txt.append("\n")
        panel.update(txt)

    def _render_memmap_panel(self, panel: Static, ev_a: dict[str, Any] | None, st_a: dict[str, Any]) -> None:
        rc = st_a["region_counts"]
        txt = Text()
        txt.append("MEMORY MAP (address space regions)  [press m to return]\n\n", style="bold cyan")
        txt.append("  [ globals (.data/.bss) ] ", style="black on yellow")
        txt.append(f"  {rc.get('globals', 0)} accesses\n\n")
        txt.append("  [ heap (malloc ──►)    ] ", style="black on cyan")
        txt.append(f"  {rc.get('heap', 0)} accesses\n\n")
        txt.append("  [ stack (◄── locals)   ] ", style="white on magenta")
        txt.append(f"  {rc.get('stack', 0)} accesses\n\n")
        if ev_a and ev_a["type"] == "mem":
            txt.append(
                f"Current access: {ev_a['region']} @ {ev_a.get('offset', ev_a['addr'])} ({ev_a['op']}, {ev_a['size']}B)",
                style="bold white",
            )
        panel.update(txt)
