import platform
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from cache_sim import simulate_cache
from models import HealthResponse, ResimulateRequest, RunRequest
from tracer import check_tools, compile_and_trace

DEMOS_DIR = Path(__file__).resolve().parent.parent / "demos"

DEMO_METADATA: list[dict[str, Any]] = [
    {
        "id": "array_traversal",
        "title": "Array Traversal (Sequential)",
        "file": "array_traversal.c",
        "description": "Values sit next to each other: 1 fetch brings 16 neighbouring ints together.",
        "quiz": {
            "question": "How many memory fetches will a 128-int sequential loop make? (16 ints are fetched together each time)",
            "options": ["1 fetch", "8 fetches (128 ÷ 16)", "128 fetches (one per int)"],
            "answer": 1,
            "explanation": "128 ÷ 16 = 8 fetches! Each fetch pulls in 16 neighbouring ints together, so the next 15 accesses are already there.",
        },
    },
    {
        "id": "linked_list_traversal",
        "title": "Linked List (Scattered Heap)",
        "file": "linked_list_traversal.c",
        "description": "Same 512 items, but nodes live at scattered addresses — almost every jump triggers a new fetch.",
        "quiz": {
            "question": "Both array and linked list visit 512 items. How many new fetches will the scattered linked list need?",
            "options": ["~32 fetches (same as array)", "Hundreds of fetches — nodes are scattered", "0 fetches"],
            "answer": 1,
            "explanation": "Following `curr->next` jumps to distant addresses outside the 16-item band that was just fetched.",
        },
    },
    {
        "id": "pool_list",
        "title": "Pool-Allocated List (The Fix)",
        "file": "pool_list.c",
        "description": "Keeps linked-list pointers, but places nodes side-by-side so neighbours are fetched together.",
        "quiz": {
            "question": "If we allocate all linked-list nodes contiguously in one pool, what happens to new fetches?",
            "options": ["New fetches drop sharply", "New fetches stay high because of pointers", "It won't compile"],
            "answer": 0,
            "explanation": "Neighbouring nodes are fetched together in the same 64-byte band, so `curr->next` is already loaded.",
        },
    },
    {
        "id": "row_vs_col_major",
        "title": "Row-Major vs Column-Major",
        "file": "row_vs_col_major.c",
        "description": "2D grid: row-by-row reads neighbours fetched together; column-by-column jumps across rows.",
        "quiz": {
            "question": "In C, which way of reading a 64×64 grid triggers fewer new fetches?",
            "options": ["Column-by-column", "Row-by-row (neighbours sit side-by-side)", "Both are identical"],
            "answer": 1,
            "explanation": "Row-by-row reads adjacent ints inside the same fetched band before moving on.",
        },
    },
    {
        "id": "stack_heap_syscalls",
        "title": "Stack, Heap & Syscalls",
        "file": "stack_heap_syscalls.c",
        "description": "Shows local variables, global variables, malloc, and printf syscalls.",
        "quiz": {
            "question": "When your C code calls `printf`, how does it print to your terminal?",
            "options": ["Directly from user memory", "Through the OS kernel (`write` syscall)", "By allocating stack memory"],
            "answer": 1,
            "explanation": "Printing passes your bytes to the Linux kernel via a `write(1, ...)` syscall.",
        },
    },
]

_RUN_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_MAX_CACHED_RUNS = 32

app = FastAPI(title="CoreLens — Linux Execution X-Ray", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    tools = check_tools()
    notes: list[str] = ["Linux-only execution X-Ray (compiled with gcc -g -O0)."]
    if not tools.valgrind:
        notes.append("valgrind not detected: using source-guided fallback trace. Install valgrind for exact Lackey memory traces.")
    if not tools.perf:
        notes.append("perf not detected: real HW counter validation disabled.")
    return HealthResponse(status="ok", os=f"{platform.system()} {platform.release()}", tools=tools, notes=notes)


@app.get("/api/demos")
def list_demos() -> dict[str, Any]:
    demos = []
    for meta in DEMO_METADATA:
        path = DEMOS_DIR / meta["file"]
        code = path.read_text(encoding="utf-8") if path.exists() else ""
        demos.append({**meta, "code": code})
    return {"demos": demos}


@app.post("/api/run")
def run_program(req: RunRequest) -> dict[str, Any]:
    trace_result = compile_and_trace(req.code, max_events=req.max_events)
    if not trace_result.get("ok"):
        return trace_result

    raw_events = trace_result["raw_events"]
    timeline, stats = simulate_cache(raw_events, req.cache_config)

    run_id = uuid.uuid4().hex[:12]
    _RUN_CACHE[run_id] = {"raw_events": raw_events, "code": req.code}
    if len(_RUN_CACHE) > _MAX_CACHED_RUNS:
        _RUN_CACHE.popitem(last=False)

    return {
        "ok": True,
        "run_id": run_id,
        "tracer_mode": trace_result["tracer_mode"],
        "warnings": trace_result["warnings"],
        "compiler_stderr": trace_result["compiler_stderr"],
        "stdout": trace_result["stdout"],
        "stderr": trace_result["stderr"],
        "exit_code": trace_result["exit_code"],
        "real_time_ms": trace_result["real_time_ms"],
        "perf": trace_result["perf"],
        "stats": stats,
        "timeline": timeline,
    }


@app.post("/api/resimulate")
def resimulate(req: ResimulateRequest) -> dict[str, Any]:
    entry = _RUN_CACHE.get(req.run_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Run ID not found or expired. Re-run the program.")
    timeline, stats = simulate_cache(entry["raw_events"], req.cache_config)
    return {"ok": True, "run_id": req.run_id, "stats": stats, "timeline": timeline}


FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
