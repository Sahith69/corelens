import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

_GDB_PY_SCRIPT = r'''
import gdb, json

gdb.execute("set debuginfod enabled off")
gdb.execute("set pagination off")
gdb.execute("set disable-randomization on")
gdb.execute("b main")
gdb.execute("run")

rbp = int(gdb.parse_and_eval("$rbp"))

def read_frame_state(f):
    locals_out = {}
    stack_ranges = []
    heap_ptrs = []
    globals_ranges = []

    block = f.block()
    seen = set()
    while block and not block.is_global:
        for sym in block:
            if not (sym.is_variable or sym.is_argument):
                continue
            if sym.name in seen:
                continue
            seen.add(sym.name)
            try:
                val = sym.value(f)
                t = val.type.strip_typedefs()
                addr = int(val.address) if val.address is not None else None

                if t.code == gdb.TYPE_CODE_ARRAY:
                    esize = t.target().sizeof
                    count = t.sizeof // esize if esize else 0
                    elems = []
                    for i in range(min(count, 64)):
                        try:
                            elems.append(str(val[i]))
                        except Exception:
                            elems.append("?")
                    locals_out[sym.name] = {
                        "kind": "array",
                        "values": elems,
                        "count": count,
                    }
                    if addr is not None:
                        stack_ranges.append({
                            "name": sym.name,
                            "kind": "array",
                            "rel_rbp": addr - rbp,
                            "size": t.sizeof,
                            "elem_size": esize,
                            "count": count,
                        })
                elif t.code == gdb.TYPE_CODE_PTR:
                    ptr_val = int(val)
                    # Format nicely
                    locals_out[sym.name] = {
                        "kind": "ptr",
                        "value": hex(ptr_val) if ptr_val else "NULL",
                    }
                    if addr is not None:
                        stack_ranges.append({
                            "name": sym.name,
                            "kind": "scalar",
                            "rel_rbp": addr - rbp,
                            "size": t.sizeof,
                        })
                    # If pointer targets a struct or int on heap, capture sample
                    if 0x400000 < ptr_val < 0x700000000000:
                        tgt = t.target().strip_typedefs()
                        if tgt.code == gdb.TYPE_CODE_INT:
                            arr_elems = []
                            for i in range(16):
                                try:
                                    arr_elems.append(str((val + i).dereference()))
                                except Exception:
                                    break
                            if arr_elems:
                                heap_ptrs.append({
                                    "name": sym.name,
                                    "ptr": hex(ptr_val),
                                    "elem_size": tgt.sizeof,
                                    "values": arr_elems,
                                })
                        elif tgt.code == gdb.TYPE_CODE_STRUCT:
                            try:
                                deref = val.dereference()
                                fields = {}
                                for fld in tgt.fields():
                                    if fld.name:
                                        fv = deref[fld.name]
                                        fields[fld.name] = hex(int(fv)) if fv.type.strip_typedefs().code == gdb.TYPE_CODE_PTR else str(fv)
                                heap_ptrs.append({
                                    "name": sym.name,
                                    "ptr": hex(ptr_val),
                                    "struct_size": tgt.sizeof,
                                    "fields": fields,
                                })
                            except Exception:
                                pass
                else:
                    locals_out[sym.name] = {
                        "kind": "scalar",
                        "value": str(val),
                    }
                    if addr is not None:
                        stack_ranges.append({
                            "name": sym.name,
                            "kind": "scalar",
                            "rel_rbp": addr - rbp,
                            "size": t.sizeof,
                        })
            except Exception:
                pass
        block = block.superblock

    # Also read globals defined in the main source file
    if block and block.is_global:
        for sym in block:
            if not sym.is_variable:
                continue
            try:
                if not sym.symtab or "program.c" not in sym.symtab.filename:
                    continue
                val = sym.value(f)
                t = val.type.strip_typedefs()
                addr = int(val.address) if val.address is not None else None
                if addr is not None and t.code in (gdb.TYPE_CODE_INT, gdb.TYPE_CODE_ARRAY, gdb.TYPE_CODE_FLT):
                    if t.code == gdb.TYPE_CODE_ARRAY:
                        esize = t.target().sizeof
                        count = t.sizeof // esize if esize else 0
                        elems = [str(val[i]) for i in range(min(count, 32))]
                        locals_out[sym.name] = {"kind": "array", "values": elems, "count": count}
                        globals_ranges.append({"name": sym.name, "kind": "array", "addr": addr, "size": t.sizeof, "elem_size": esize, "count": count})
                    else:
                        locals_out[sym.name] = {"kind": "scalar", "value": str(val)}
                        globals_ranges.append({"name": sym.name, "kind": "scalar", "addr": addr, "size": t.sizeof})
            except Exception:
                pass

    return locals_out, stack_ranges, heap_ptrs, globals_ranges

steps = []
all_stack_ranges = {}
all_globals_ranges = {}

for _ in range(450):
    try:
        f = gdb.selected_frame()
        if f.name() != "main":
            break
        sal = f.find_sal()
        executed_line = sal.line if sal else None
        gdb.execute("next", to_string=True)
        try:
            f_after = gdb.selected_frame()
            if f_after.name() == "main":
                locs, srngs, hptrs, grngs = read_frame_state(f_after)
            else:
                locs, srngs, hptrs, grngs = read_frame_state(f)
        except Exception:
            locs, srngs, hptrs, grngs = {}, [], [], []

        for r in srngs:
            all_stack_ranges[r["name"]] = r
        for r in grngs:
            all_globals_ranges[r["name"]] = r

        steps.append({
            "line": executed_line,
            "locals": locs,
            "heap_ptrs": hptrs,
        })
    except gdb.error:
        break

print("GDB_JSON_START")
print(json.dumps({
    "rbp": rbp,
    "stack_ranges": list(all_stack_ranges.values()),
    "globals_ranges": list(all_globals_ranges.values()),
    "steps": steps,
}))
print("GDB_JSON_END")
'''


def inspect_with_gdb(bin_path: Path, tmpdir: Path) -> dict[str, Any] | None:
    """
    Step through `main` in GDB (-nx -batch) to collect declared variable bounds (rel_rbp, globals)
    and exact post-line runtime values for every local/global variable.
    """
    if not shutil.which("gdb"):
        return None

    script_path = tmpdir / "gdb_trace.py"
    script_path.write_text(_GDB_PY_SCRIPT, encoding="utf-8")

    try:
        res = subprocess.run(
            ["gdb", "-nx", "-batch", "-x", str(script_path), str(bin_path)],
            capture_output=True,
            text=True,
            timeout=6,
            cwd=str(tmpdir),
        )
        out = res.stdout
        if "GDB_JSON_START" not in out or "GDB_JSON_END" not in out:
            return None
        payload = out.split("GDB_JSON_START\n", 1)[1].split("\nGDB_JSON_END", 1)[0]
        return json.loads(payload)
    except Exception:
        return None
