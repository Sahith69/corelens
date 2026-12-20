# CoreLens (`xray`) — Terminal-Only Linux Execution X-Ray

A terminal-only Linux tool where you write C code in your favorite editor (`vim`, `nano`, VS Code), and `xray` compiles it with `gcc -g -O0`, runs it for real, and replays hardware behavior in your terminal: L1/L2/RAM cache hits and misses, stack/heap/globals memory layout, and OS syscalls.

## Features

- **Interactive Textual TUI (`xray run prog.c`):**
  - **Code Panel:** Highlights the active C source line with `▶` in sync with the replay.
  - **Address View:** Colored `[■]` (hit) / `[□]` (miss) cache-line strips per region (`heap`, `stack`, `globals`) with a sliding window and bright cursor.
  - **Data Path:** `CPU ──► L1 ──► L2 ──► RAM` (plus `[KERNEL]` for syscalls) with an animated `●` indicator.
  - **Fast Step & Rewind:** `←` / `→` reconstructs cache state using 100-step snapshots.
  - **Speed Control:** `+` / `-` cycles through `1s`, `500ms`, `100ms`, `10ms`, `1ms`.
  - **Tabs:** `[tab]` toggles the `strace` Syscall log; `[m]` toggles the Memory Map.
  - **Auto-Reload:** Watches the `.c` file and automatically recompiles/re-traces on save.
- **Side-by-Side Comparison (`xray compare a.c b.c`):** Stacks two address strips vertically with independent counters (e.g. `array_traversal.c` vs `linked_list_traversal.c`).
- **Plain Report Mode (`--report`):** Prints Rich tables with miss rates, L1/L2/RAM stats, syscalls, and real timing/`perf` validation.
- **Teaching & Config Flags:** `--predict`, `--cache-size`, `--l2-size`, `--line`, `--ways`.

## Prerequisites (Linux only)

- Python 3.11+
- `gcc`, `binutils` (`addr2line`, `readelf`), `strace`
- `valgrind` (for instruction-exact Lackey memory traces; falls back gracefully to a source-guided trace if not installed)
  - Ubuntu/Debian: `sudo apt install gcc valgrind strace`
  - Arch Linux: `sudo pacman -S gcc valgrind strace`
- Optional: `perf` for real hardware L1 counter validation

## Quick Start

```bash
# Run interactive TUI
.venv/bin/xray run demos/array_traversal.c

# Side-by-side Array vs. Linked List
.venv/bin/xray compare demos/array_traversal.c demos/linked_list_traversal.c

# Plain report mode (great for scripts or projectors)
.venv/bin/xray run demos/array_traversal.c --report
.venv/bin/xray compare demos/array_traversal.c demos/linked_list_traversal.c --report

# Check tools & list demos
.venv/bin/xray check
.venv/bin/xray demos
```

## Limitations

- **Linux only for now.** Other platforms (macOS, Windows) are future work.
- The cache simulator models L1/L2 LRU caches and intentionally omits hardware prefetchers, TLB, and out-of-order execution.
