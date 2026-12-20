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
        "title": "Array Traversal",
        "file": "array_traversal.c",
        "view": "memory",
        "description": "Contiguous heap array with a Stack pointer (`arr`) pointing to `arr[0]`.",
        "quiz": {
            "question": "How many memory fetches will a 5-int sequential loop make? (16 ints are fetched together each time)",
            "options": ["1 fetch", "5 fetches", "16 fetches"],
            "answer": 0,
            "explanation": "All 5 ints fit in one 64-byte fetch, so after `arr[0]` is fetched, `arr[1..4]` are already loaded!",
        },
    },
    {
        "id": "factorial",
        "title": "Recursion: factorial(3)",
        "file": "factorial.c",
        "view": "call_frames",
        "description": "Watch Stack call frames grow downward as `factorial(3)` calls `factorial(2)` and `factorial(1)`.",
        "quiz": {
            "question": "When `factorial(3)` calls `factorial(2)` and `factorial(1)`, what happens on the Stack?",
            "options": ["One frame is reused", "Each call pushes a new Stack frame growing downward", "Frames go onto the Heap"],
            "answer": 1,
            "explanation": "Each recursive call gets its own Stack frame with its own `n`, growing toward lower addresses.",
        },
    },
    {
        "id": "matrix",
        "title": "2D Array (Row-Major)",
        "file": "matrix.c",
        "view": "matrix_2d",
        "description": "See how a 2×3 logical grid is laid out row-by-row in flat 1D Stack memory.",
        "quiz": {
            "question": "In C, which element sits right after `mat[0][2]` in memory?",
            "options": ["mat[1][0] (row-major)", "mat[1][2] (column-major)", "They are on the Heap"],
            "answer": 0,
            "explanation": "C stores 2D arrays in row-major order: all of Row 0 sits first, immediately followed by Row 1.",
        },
    },
    {
        "id": "bst",
        "title": "Binary Search Tree",
        "file": "bst.c",
        "view": "bst_tree",
        "description": "Watch `root` on the Stack point to dynamically allocated Tree Nodes (`L` and `R`) on the Heap.",
        "quiz": {
            "question": "Where do the `Node` structs created by `malloc` live when `insert(root, 20)` runs?",
            "options": ["On the Stack", "On the Heap, linked by `L` and `R` pointers", "In globals"],
            "answer": 1,
            "explanation": "`root` is a pointer on the Stack, while each `malloc`'d tree node lives on the Heap.",
        },
    },
    {
        "id": "hash",
        "title": "Hash Table (Chaining)",
        "file": "hash.c",
        "view": "hash_table",
        "description": "See `buckets[0..2]` point to chained Heap nodes when keys collide.",
        "quiz": {
            "question": "When two keys hash to the same bucket index, how does chaining handle it?",
            "options": ["Overwrites the old value", "Links a new Heap node via `next`", "Crashes"],
            "answer": 1,
            "explanation": "Each bucket holds a pointer to the head of a linked list of colliding Heap nodes.",
        },
    },
    {
        "id": "linked_list_traversal",
        "title": "Linked List (Scattered Heap)",
        "file": "linked_list_traversal.c",
        "view": "memory",
        "description": "Nodes live at scattered addresses — almost every jump triggers a new fetch.",
        "quiz": {
            "question": "Both array and linked list visit N items. Why does the linked list trigger more fetches?",
            "options": ["Nodes are scattered across distant addresses", "Pointers are slower to add", "0 fetches"],
            "answer": 0,
            "explanation": "Following `curr->next` jumps outside the 16-item band that was just fetched.",
        },
    },
    {
        "id": "pool_list",
        "title": "Pool-Allocated List (The Fix)",
        "file": "pool_list.c",
        "view": "memory",
        "description": "Keeps linked-list pointers, but places nodes side-by-side so neighbours are fetched together.",
        "quiz": {
            "question": "If we allocate all linked-list nodes contiguously in one pool, what happens to new fetches?",
            "options": ["New fetches drop sharply", "New fetches stay high", "It won't compile"],
            "answer": 0,
            "explanation": "Neighbouring nodes are fetched together in the same 64-byte band.",
        },
    },
    {
        "id": "stack_heap_syscalls",
        "title": "Stack, Heap & Syscalls",
        "file": "stack_heap_syscalls.c",
        "view": "memory",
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


STACK_VARIANTS: dict[str, str] = {
    "array_traversal": """#include <stdio.h>

int main(void) {
    int arr[3] = {10, 20, 30};
    int sum = 0;

    for (int i = 0; i < 3; i++) {
        sum = sum + arr[i];
    }

    printf("Sum = %d\\n", sum);
    return 0;
}
""",
    "factorial": """#include <stdio.h>

int factorial(int n) {
    if (n == 1) return 1;
    return n * factorial(n - 1);
}

int main(void) {
    int ans = factorial(3);
    printf("Answer = %d\\n", ans);
    return 0;
}
""",
    "matrix": """#include <stdio.h>

int main(void) {
    int grid[2][2] = {
        {1, 2},
        {3, 4}
    };

    printf("%d %d %d %d\\n", grid[0][0], grid[0][1], grid[1][0], grid[1][1]);
    return 0;
}
""",
    "bst": """#include <stdio.h>

struct Node {
    int val;
    struct Node *left;
    struct Node *right;
};

int main(void) {
    struct Node left  = {10, NULL, NULL};
    struct Node right = {30, NULL, NULL};
    struct Node root  = {20, &left, &right};

    printf("Root = %d\\n", root.val);
    printf("Left = %d, Right = %d\\n", root.left->val, root.right->val);
    return 0;
}
""",
    "hash": """#include <stdio.h>

struct Node {
    int key;
    struct Node *next;
};

int main(void) {
    struct Node *table[3] = {NULL, NULL, NULL};

    struct Node a = {10, NULL};
    struct Node b = {13, &a}; // same bucket as 10

    table[1] = &b; // 13 -> 10

    printf("Bucket 1: %d -> %d\\n", table[1]->key, table[1]->next->key);
    return 0;
}
""",
    "linked_list_traversal": """#include <stdio.h>

struct Node {
    int data;
    struct Node *next;
};

int main(void) {
    struct Node n3 = {30, NULL};
    struct Node n2 = {20, &n3};
    struct Node n1 = {10, &n2};

    struct Node *curr = &n1;
    while (curr != NULL) {
        printf("%d -> ", curr->data);
        curr = curr->next;
    }
    printf("NULL\\n");
    return 0;
}
""",
    "pool_list": """#include <stdio.h>

struct Node {
    int data;
    struct Node *next;
};

int main(void) {
    struct Node pool[3];

    pool[0].data = 10; pool[0].next = &pool[1];
    pool[1].data = 20; pool[1].next = &pool[2];
    pool[2].data = 30; pool[2].next = NULL;

    printf("%d -> %d -> %d -> NULL\\n", pool[0].data, pool[1].data, pool[2].data);
    return 0;
}
""",
    "stack_heap_syscalls": """#include <stdio.h>

int global_counter = 10;

int main(void) {
    int stack_val = 42;
    int arr[3] = {52, 53, 54};

    printf("stack=%d global=%d arr[0]=%d\\n", stack_val, global_counter, arr[0]);
    return 0;
}
""",
}


@app.get("/api/demos")
def list_demos() -> dict[str, Any]:
    demos = []
    for meta in DEMO_METADATA:
        path = DEMOS_DIR / meta["file"]
        code = path.read_text(encoding="utf-8") if path.exists() else ""
        stack_code = STACK_VARIANTS.get(meta["id"], code)
        demos.append({**meta, "code": code, "stack_code": stack_code})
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
        "gdb_steps": trace_result.get("gdb_steps", []),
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
