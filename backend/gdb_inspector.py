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

rbp_main = int(gdb.parse_and_eval("$rbp"))
heap_norm_map = {}

def norm_heap(raw_addr):
    if not raw_addr:
        return None
    if raw_addr not in heap_norm_map:
        idx = len(heap_norm_map)
        heap_norm_map[raw_addr] = f"0x5{(0x10 + idx * 0x30):04x}"
    return heap_norm_map[raw_addr]

def norm_stack(raw_addr):
    off = raw_addr & 0xFFF
    return f"0x7f{off:04x}"

def norm_addr(raw_addr):
    if not raw_addr:
        return None
    if raw_addr >= 0x700000000000 or abs(raw_addr - rbp_main) < 0x100000:
        return norm_stack(raw_addr)
    return norm_heap(raw_addr)

def read_c_string(val):
    try:
        t = val.type.strip_typedefs()
        if t.code == gdb.TYPE_CODE_INT:
            return str(int(val))
        return val.string()
    except Exception:
        return str(val)

def read_bst(root_val, seen_addrs=None, out_nodes=None, is_struct_val=False):
    if seen_addrs is None:
        seen_addrs = set()
    if out_nodes is None:
        out_nodes = []
    try:
        if is_struct_val:
            addr = int(root_val.address) if root_val.address is not None else 0
            deref = root_val
        else:
            addr = int(root_val)
            deref = root_val.dereference()
        if addr == 0 or addr in seen_addrs or len(out_nodes) > 31:
            return out_nodes
        seen_addrs.add(addr)
        fnames = [fld.name for fld in deref.type.strip_typedefs().fields() if fld.name]
        v_key = "val" if "val" in fnames else ("value" if "value" in fnames else None)
        l_key = "L" if "L" in fnames else ("left" if "left" in fnames else None)
        r_key = "R" if "R" in fnames else ("right" if "right" in fnames else None)
        if not (v_key and l_key and r_key):
            return out_nodes
        l_val = deref[l_key]
        r_val = deref[r_key]
        l_addr = int(l_val)
        r_addr = int(r_val)
        out_nodes.append({
            "addr": norm_addr(addr),
            "val": int(deref[v_key]),
            "L": norm_addr(l_addr) if l_addr else None,
            "R": norm_addr(r_addr) if r_addr else None,
        })
        if l_addr:
            read_bst(l_val, seen_addrs, out_nodes, False)
        if r_addr:
            read_bst(r_val, seen_addrs, out_nodes, False)
    except Exception:
        pass
    return out_nodes

def read_linked_list(head_val, curr_addr=None):
    nodes = []
    seen = set()
    curr = head_val
    try:
        while int(curr) != 0 and int(curr) not in seen and len(nodes) < 12:
            c_addr = int(curr)
            seen.add(c_addr)
            deref = curr.dereference()
            fnames = [fld.name for fld in deref.type.strip_typedefs().fields() if fld.name]
            d_key = "data" if "data" in fnames else ("val" if "val" in fnames else ("value" if "value" in fnames else None))
            if not (d_key and "next" in fnames):
                break
            nxt = deref["next"]
            nxt_addr = int(nxt)
            nodes.append({
                "addr": norm_addr(c_addr),
                "data": int(deref[d_key]),
                "next": norm_addr(nxt_addr) if nxt_addr else None,
                "is_curr": (curr_addr == c_addr),
            })
            if nxt_addr == 0:
                break
            curr = nxt
    except Exception:
        pass
    return nodes


def read_hash_buckets(arr_val):
    buckets = []
    try:
        t = arr_val.type.strip_typedefs()
        esize = t.target().sizeof
        count = t.sizeof // esize if esize else 0
        arr_base = int(arr_val.address) if arr_val.address is not None else 0
        for i in range(min(count, 16)):
            head = arr_val[i]
            head_addr = int(head)
            chain = []
            curr = head
            seen = set()
            while int(curr) != 0 and int(curr) not in seen and len(chain) < 10:
                c_addr = int(curr)
                seen.add(c_addr)
                deref = curr.dereference()
                fnames = [fld.name for fld in deref.type.strip_typedefs().fields() if fld.name]
                k_str = read_c_string(deref["key"]) if "key" in fnames else "?"
                v_num = int(deref["value"]) if "value" in fnames else (int(deref["val"]) if "val" in fnames else None)
                nxt = deref["next"] if "next" in fnames else None
                nxt_addr = int(nxt) if nxt is not None else 0
                chain.append({
                    "addr": norm_addr(c_addr),
                    "key": k_str,
                    "val": v_num,
                    "next": norm_addr(nxt_addr) if nxt_addr else None,
                })
                if nxt_addr == 0:
                    break
                curr = nxt
            buckets.append({
                "idx": i,
                "addr": norm_addr(arr_base + i * esize) if arr_base else f"0x5{(i * 8):04x}",
                "head": norm_addr(head_addr) if head_addr else None,
                "chain": chain,
            })
    except Exception:
        pass
    return buckets


def read_frame_state(f):
    locals_out = {}
    stack_ranges = []
    globals_ranges = []
    matrix_2d = None
    bst_info = None
    hash_info = None
    linked_list_info = None
    ll_curr_val = None
    ll_head_candidates = []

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
                cur_sal = f.find_sal()
                if cur_sal and sym.line and sym.line > cur_sal.line:
                    # Variable hasn't been declared yet at this point in the function
                    continue
                val = sym.value(f)
                t = val.type.strip_typedefs()
                addr = int(val.address) if val.address is not None else None

                if t.code == gdb.TYPE_CODE_ARRAY:
                    inner = t.target().strip_typedefs()
                    if inner.code == gdb.TYPE_CODE_PTR and inner.target().strip_typedefs().code == gdb.TYPE_CODE_STRUCT:
                        st_fields = [fld.name for fld in inner.target().strip_typedefs().fields() if fld.name]
                        if "next" in st_fields and ("key" in st_fields or "val" in st_fields or "value" in st_fields):
                            hash_info = {"buckets": read_hash_buckets(val)}
                    if inner.code == gdb.TYPE_CODE_STRUCT:
                        st_fields = [fld.name for fld in inner.fields() if fld.name]
                        if "next" in st_fields and ("data" in st_fields or "val" in st_fields or "value" in st_fields):
                            esize = inner.sizeof
                            count = t.sizeof // esize if esize else 0
                            d_key = "data" if "data" in st_fields else ("val" if "val" in st_fields else "value")
                            pool_nodes = []
                            for i in range(min(count, 12)):
                                try:
                                    el = val[i]
                                    el_addr = int(el.address)
                                    nxt_addr = int(el["next"])
                                    pool_nodes.append({
                                        "label": f"{sym.name}[{i}]",
                                        "addr": norm_addr(el_addr),
                                        "data": int(el[d_key]),
                                        "next": norm_addr(nxt_addr) if nxt_addr else None,
                                        "is_curr": False,
                                    })
                                except Exception:
                                    pass
                            if pool_nodes:
                                linked_list_info = {"curr_addr": None, "nodes": pool_nodes}
                    if inner.code == gdb.TYPE_CODE_ARRAY:
                        # 2D array!
                        rows = t.sizeof // t.target().sizeof
                        cols = inner.sizeof // inner.target().sizeof
                        grid = []
                        for r in range(min(rows, 8)):
                            row_vals = []
                            for c in range(min(cols, 8)):
                                try:
                                    row_vals.append(str(val[r][c]))
                                except Exception:
                                    row_vals.append("?")
                            grid.append(row_vals)
                        matrix_2d = {
                            "name": sym.name,
                            "rows": rows,
                            "cols": cols,
                            "values": grid,
                            "base_addr": norm_stack(addr) if addr else "0x7f0c00",
                        }
                        locals_out[sym.name] = {"kind": "array", "values": [x for row in grid for x in row], "count": rows * cols}
                        if addr is not None:
                            stack_ranges.append({
                                "name": sym.name,
                                "kind": "array",
                                "rel_rbp": addr - rbp_main,
                                "size": t.sizeof,
                                "elem_size": inner.target().sizeof if inner.target().sizeof else 4,
                                "count": rows * cols,
                            })
                    else:
                        esize = inner.sizeof
                        count = t.sizeof // esize if esize else 0
                        elems = []
                        for i in range(min(count, 64)):
                            try:
                                elems.append(str(val[i]))
                            except Exception:
                                elems.append("?")
                        locals_out[sym.name] = {"kind": "array", "values": elems, "count": count}
                        if addr is not None:
                            stack_ranges.append({
                                "name": sym.name,
                                "kind": "array",
                                "rel_rbp": addr - rbp_main,
                                "size": t.sizeof,
                                "elem_size": esize,
                                "count": count,
                            })
                elif t.code == gdb.TYPE_CODE_PTR:
                    ptr_val = int(val)
                    tgt = t.target().strip_typedefs()
                    locals_out[sym.name] = {"kind": "ptr", "value": hex(ptr_val) if ptr_val else "NULL"}
                    if addr is not None:
                        stack_ranges.append({"name": sym.name, "kind": "scalar", "rel_rbp": addr - rbp_main, "size": t.sizeof})
                    if tgt.code == gdb.TYPE_CODE_STRUCT and f.name() == "main":
                        fnames = [fld.name for fld in tgt.fields() if fld.name]
                        has_bst_fields = (
                            ("val" in fnames or "value" in fnames)
                            and ("L" in fnames or "left" in fnames)
                            and ("R" in fnames or "right" in fnames)
                        )
                        if has_bst_fields and bst_info is None:
                            nodes = read_bst(val)
                            bst_info = {
                                "root_addr": norm_heap(ptr_val) if ptr_val else None,
                                "stack_addr": norm_stack(addr) if addr else "0x7f0c18",
                                "nodes": nodes,
                            }
                        elif "next" in fnames and ("data" in fnames or "val" in fnames or "value" in fnames):
                            if sym.name == "curr":
                                ll_curr_val = ptr_val
                            elif ptr_val:
                                ll_head_candidates.append((sym.name, val))
                elif t.code == gdb.TYPE_CODE_STRUCT and f.name() == "main":
                    if addr is not None:
                        stack_ranges.append({
                            "name": sym.name,
                            "kind": "scalar",
                            "rel_rbp": addr - rbp_main,
                            "size": t.sizeof,
                        })
                    fnames = [fld.name for fld in t.fields() if fld.name]
                    if sym.name == "root" and ("val" in fnames or "value" in fnames) and ("L" in fnames or "left" in fnames) and ("R" in fnames or "right" in fnames):
                        s_addr = norm_addr(addr) if addr else "0x7f0c18"
                        bst_info = {
                            "root_addr": s_addr,
                            "stack_addr": s_addr,
                            "nodes": read_bst(val, None, None, True),
                        }
                    elif "next" in fnames and ("data" in fnames or "val" in fnames or "value" in fnames):
                        if addr is not None:
                            ll_head_candidates.append((sym.name, val.address))
                else:
                    locals_out[sym.name] = {"kind": "scalar", "value": str(val)}
                    if addr is not None:
                        stack_ranges.append({"name": sym.name, "kind": "scalar", "rel_rbp": addr - rbp_main, "size": t.sizeof})
            except Exception:
                pass
        block = block.superblock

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
                if t.code == gdb.TYPE_CODE_ARRAY:
                    inner = t.target().strip_typedefs()
                    if inner.code == gdb.TYPE_CODE_PTR and inner.target().strip_typedefs().code == gdb.TYPE_CODE_STRUCT:
                        st_fields = [fld.name for fld in inner.target().strip_typedefs().fields() if fld.name]
                        if "next" in st_fields and ("key" in st_fields or "val" in st_fields or "value" in st_fields):
                            hash_info = {"buckets": read_hash_buckets(val)}
                            continue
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

    # If currently inside a helper function (e.g. insert/create_node), also read `root` from main's frame
    if bst_info is None:
        try:
            anc = f.older()
            while anc is not None:
                if anc.name() == "main":
                    anc_block = anc.block()
                    while anc_block and not anc_block.is_global:
                        for sym in anc_block:
                            if sym.is_variable or sym.is_argument:
                                val = sym.value(anc)
                                t = val.type.strip_typedefs()
                                if t.code == gdb.TYPE_CODE_PTR and t.target().strip_typedefs().code == gdb.TYPE_CODE_STRUCT:
                                    fnames = [fld.name for fld in t.target().strip_typedefs().fields() if fld.name]
                                    if ("val" in fnames or "value" in fnames) and ("L" in fnames or "left" in fnames) and ("R" in fnames or "right" in fnames):
                                        ptr_val = int(val)
                                        addr = int(val.address) if val.address is not None else None
                                        bst_info = {
                                            "root_addr": norm_heap(ptr_val) if ptr_val else None,
                                            "stack_addr": norm_stack(addr) if addr else "0x7f0c18",
                                            "nodes": read_bst(val),
                                        }
                                        break
                        if bst_info is not None:
                            break
                        anc_block = anc_block.superblock
                    break
                anc = anc.older()
        except Exception:
            pass

    if linked_list_info is None and hash_info is None and bst_info is None and ll_head_candidates:
        # Pick the longest chain among candidate head nodes (e.g. n1 -> n2 -> n3)
        best_nodes = []
        for _, ptr_v in ll_head_candidates:
            cand = read_linked_list(ptr_v, ll_curr_val)
            if len(cand) > len(best_nodes):
                best_nodes = cand
        if best_nodes:
            linked_list_info = {
                "curr_addr": norm_addr(ll_curr_val) if ll_curr_val else None,
                "nodes": best_nodes,
            }

    return locals_out, stack_ranges, globals_ranges, matrix_2d, bst_info, hash_info, linked_list_info

def read_call_stack():
    frames = []
    try:
        f = gdb.newest_frame()
        while f is not None:
            sal = f.find_sal()
            if sal and sal.symtab and "program.c" in sal.symtab.filename:
                fname = f.name() or "func"
                args_list = []
                block = f.block()
                while block and not block.is_global:
                    for sym in block:
                        if sym.is_argument:
                            try:
                                args_list.append(f"{sym.name}={str(sym.value(f))}")
                            except Exception:
                                pass
                    block = block.superblock
                rbp_f = int(f.read_register("rbp"))
                frames.append({
                    "name": fname,
                    "args": ", ".join(args_list),
                    "addr": norm_stack(rbp_f),
                    "line": sal.line,
                })
            f = f.older()
    except Exception:
        pass
    frames.reverse()
    return frames

steps = []
all_stack_ranges = {}
all_globals_ranges = {}

for _ in range(450):
    try:
        f = gdb.selected_frame()
        sal = f.find_sal()
        if not sal or not sal.symtab or "program.c" not in sal.symtab.filename:
            gdb.execute("finish", to_string=True)
            continue
        executed_line = sal.line
        gdb.execute("step", to_string=True)
        try:
            f_after = gdb.selected_frame()
            sal_after = f_after.find_sal()
            if not sal_after or not sal_after.symtab or "program.c" not in sal_after.symtab.filename:
                gdb.execute("finish", to_string=True)
                f_after = gdb.selected_frame()
            locs, srngs, grngs, m2d, bst, hsh, llist = read_frame_state(f_after)
            cstack = read_call_stack()
        except Exception:
            locs, srngs, grngs, m2d, bst, hsh, llist, cstack = {}, [], [], None, None, None, None, []

        for r in srngs:
            all_stack_ranges[r["name"]] = r
        for r in grngs:
            all_globals_ranges[r["name"]] = r

        # Skip trailing step after main() has already returned into libc
        if not cstack:
            break

        steps.append({
            "line": executed_line,
            "locals": locs,
            "frames": cstack,
            "matrix_2d": m2d,
            "bst": bst,
            "hash_table": hsh,
            "linked_list": llist,
        })
    except gdb.error:
        break

print("GDB_JSON_START")
print(json.dumps({
    "rbp": rbp_main,
    "stack_ranges": list(all_stack_ranges.values()),
    "globals_ranges": list(all_globals_ranges.values()),
    "steps": steps,
}))
print("GDB_JSON_END")
'''


def inspect_with_gdb(bin_path: Path, tmpdir: Path) -> dict[str, Any] | None:
    """
    Step through program.c in GDB (-nx -batch) to collect variable bounds, call frames,
    2D matrices, BST nodes, hash buckets, and exact post-line runtime values.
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
            timeout=8,
            cwd=str(tmpdir),
        )
        out = res.stdout
        if "GDB_JSON_START" not in out or "GDB_JSON_END" not in out:
            return None
        payload = out.split("GDB_JSON_START\n", 1)[1].split("\nGDB_JSON_END", 1)[0]
        return json.loads(payload)
    except Exception:
        return None
