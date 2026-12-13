"""Prove a lower bound: at least one word from every circular chain must be given.

Linear programme over the kernel with one constraint per cycle, adding the most violated cycles until
none remain, followed by branch and bound on that relaxation. Any bound it reports is valid for the
full problem, because leaving cycles out can only make the answer smaller.

Usage: bound.py [seconds for cutting planes] [seconds for branch and bound]
"""
import json
import math
import sys
import time

import highspy
import numpy as np
from numba import njit

from parse import ROOT
from reduce import prepare
from solve import csr


@njit(cache=True)
def cheapest_cycle(n, sp, sd, x, root, limit, dist, par, heap_v, heap_d):
    """Dijkstra with word weights: cheapest cycle through root with total weight below limit."""
    for i in range(n):
        dist[i] = 1e18
        par[i] = -1
    size = 1
    heap_v[0], heap_d[0] = root, x[root]
    dist[root] = x[root]
    while size:
        v, d = heap_v[0], heap_d[0]
        size -= 1
        lv, ld = heap_v[size], heap_d[size]
        i = 0
        while True:
            c = 2 * i + 1
            if c >= size:
                break
            if c + 1 < size and heap_d[c + 1] < heap_d[c]:
                c += 1
            if heap_d[c] >= ld:
                break
            heap_v[i], heap_d[i] = heap_v[c], heap_d[c]
            i = c
        heap_v[i], heap_d[i] = lv, ld
        if d > dist[v]:
            continue
        for k in range(sp[v], sp[v + 1]):
            u = sd[k]
            if u == root:
                return v, d
            nd = d + x[u] + 1e-5
            if nd < limit and nd < dist[u]:
                dist[u] = nd
                par[u] = v
                i = size
                size += 1
                while i and heap_d[(i - 1) // 2] > nd:
                    heap_v[i], heap_d[i] = heap_v[(i - 1) // 2], heap_d[(i - 1) // 2]
                    i = (i - 1) // 2
                heap_v[i], heap_d[i] = u, nd
    return -1, 0.0


def separate(n, sp, sd, x, limit, rng, per_round):
    dist, par = np.empty(n), np.empty(n, np.int64)
    hv, hd = np.empty(len(sd) + 5, np.int64), np.empty(len(sd) + 5)
    w = np.maximum(x, 0.0)
    cuts = set()
    for root in rng.permutation(n):
        if w[root] >= limit:
            continue
        v, d = cheapest_cycle(n, sp, sd, w, root, limit, dist, par, hv, hd)
        if v >= 0:
            c = []
            while v != -1:
                c.append(int(v))
                v = par[v]
            cuts.add(tuple(sorted(set(c))))
            if len(cuts) >= per_round:
                break
    return cuts


if __name__ == "__main__":
    t_lp = float(sys.argv[1]) if len(sys.argv) > 1 else 300
    t_mip = float(sys.argv[2]) if len(sys.argv) > 2 else 300
    names, needs, undefined, loops, red = prepare(False)
    ids = sorted(red.s)
    pos = {v: i for i, v in enumerate(ids)}
    n = len(ids)
    succ = [sorted(pos[u] for u in red.s[v]) for v in ids]
    sets = [set(s) for s in succ]
    sp, sd = csr(succ, n)

    cyc = {(a, b) for a in range(n) for b in succ[a] if a < b and a in sets[b]}
    two = len(cyc)
    for a in range(n):
        for b in succ[a]:
            if b > a and a not in sets[b]:
                for c in succ[b]:
                    if c > a and a in sets[c] and b not in sets[c] and c not in sets[a]:
                        cyc.add(tuple(sorted((a, b, c))))
    print(f"kernel {n}: {two} two-word loops, {len(cyc) - two} three-word loops", flush=True)

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    for _ in range(n):
        h.addCol(1.0, 0.0, 1.0, 0, np.empty(0, np.int32), np.empty(0))

    def add(cs):
        cs = list(cs)
        starts = np.cumsum([0] + [len(c) for c in cs[:-1]]).astype(np.int32)
        idx = np.array([v for c in cs for v in c], np.int32)
        h.addRows(len(cs), np.ones(len(cs)), np.full(len(cs), highspy.kHighsInf), len(idx), starts, idx, np.ones(len(idx)))

    add(cyc)
    rng = np.random.default_rng(1)
    t0, bound = time.time(), 0
    while True:
        h.run()
        x = np.array(h.getSolution().col_value)
        bound = h.getInfo().objective_function_value
        new = separate(n, sp, sd, x, 0.98, rng, 1500) - cyc
        print(f"{time.time() - t0:5.0f}s  LP bound {bound:.2f}  cycles {len(cyc)}  new {len(new)}", flush=True)
        if not new or time.time() - t0 > t_lp:
            break
        cyc |= new
        add(new)

    best_bound = math.ceil(bound - 1e-6)
    sol_file = ROOT / "data/solution.json"

    def save(b):
        sol = json.loads(sol_file.read_text(encoding="utf-8"))
        sol["lower_bound"] = max(sol.get("lower_bound") or 0, len(red.forced) + b)
        sol_file.write_text(json.dumps(sol, ensure_ascii=False), encoding="utf-8")
        print(f"proven: at least {sol['lower_bound']} loop breakers; best found {len(sol['breakers'])}", flush=True)

    save(best_bound)
    (ROOT / "data/cycles.json").write_text(json.dumps([list(c) for c in cyc]))

    from ortools.sat.python import cp_model
    best = {names[0]: 0}
    end = time.time() + t_mip
    while time.time() < end:
        sol = json.loads(sol_file.read_text(encoding="utf-8"))
        chosen = set(sol["breakers"])
        m = cp_model.CpModel()
        xs = [m.new_bool_var("") for _ in range(n)]
        for c in cyc:
            m.add_bool_or([xs[v] for v in c])
        m.minimize(sum(xs))
        for i, v in enumerate(ids):
            m.add_hint(xs[i], names[v] in chosen)
        s = cp_model.CpSolver()
        s.parameters.num_workers = 16
        s.parameters.max_time_in_seconds = max(10, end - time.time())
        st = s.solve(m)
        b = math.ceil(s.best_objective_bound - 1e-6)
        print(f"branch and bound: {s.status_name(st)}, relaxation best {s.objective_value:.0f}, bound {b}", flush=True)
        best_bound = max(best_bound, b)
        save(best_bound)
        x = np.array([float(s.boolean_value(v)) for v in xs])
        new = separate(n, sp, sd, x, 0.5, rng, 4000) - cyc
        if not new:
            print("relaxation solution breaks every cycle", flush=True)
            if s.objective_value + len(red.forced) < len(chosen):
                sol["breakers"] = sorted([names[v] for v in red.forced] + [names[ids[i]] for i in range(n) if x[i] > 0.5])
                sol_file.write_text(json.dumps(sol, ensure_ascii=False), encoding="utf-8")
                print("improved solution saved", len(sol["breakers"]), flush=True)
            if st == cp_model.OPTIMAL:
                print("PROVEN OPTIMAL", flush=True)
            break
        cyc |= new
        print(f"added {len(new)} cycles", flush=True)
