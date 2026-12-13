"""Find the smallest starting vocabulary.

1. Baselines: greedy removal by several centrality scores, on the raw graph.
2. Simulated annealing over acyclic orderings (Galinier, Lemamou & Bouzidi 2013) on the reduced kernel,
   many independent seeds in parallel.
Every answer is checked by replaying the unlocking on the full graph.

Usage: solve.py [seconds per run] [number of runs]
"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from numba import njit

from parse import ROOT
from reduce import Reducer, prepare, unlock_order


def csr(adj, n):
    ptr = np.zeros(n + 1, np.int64)
    for v in range(n):
        ptr[v + 1] = ptr[v] + len(adj[v])
    dat = np.fromiter((u for v in range(n) for u in adj[v]), np.int32, int(ptr[-1]))
    return ptr, dat


@njit(cache=True)
def anneal(n, sp, sd, pp, pd, t0, t1, moves, seed, start):
    """Largest acyclic vertex set, kept as a linked list in topological order with integer labels.
    Inserting v evicts the words that would then be out of order; fewer evictions is better."""
    np.random.seed(seed)
    GAP = 1 << 32
    HEAD, TAIL = n, n + 1
    nxt = np.full(n + 2, -1, np.int64)
    prv = np.full(n + 2, -1, np.int64)
    lab = np.zeros(n + 2, np.int64)
    inside = np.zeros(n, np.uint8)
    out = np.empty(n, np.int64)
    where = np.empty(n, np.int64)
    nout = 0
    nxt[HEAD], prv[TAIL] = TAIL, HEAD
    last = HEAD
    for v in start:
        inside[v] = 1
        nxt[last], prv[v] = v, last
        last = v
    nxt[last], prv[TAIL] = TAIL, last

    def_relabel = True
    for v in range(n):
        if not inside[v]:
            out[nout] = v
            where[v] = nout
            nout += 1
    best = nout
    best_out = out[:nout].copy()
    cool = (t1 / t0) ** (1.0 / moves)
    temp = t0
    conf = np.empty(n, np.int64)
    for it in range(moves):
        if def_relabel:
            x, l = HEAD, 0
            while x != -1:
                lab[x] = l
                l += GAP
                x = nxt[x]
            def_relabel = False
        temp *= cool
        v = out[np.random.randint(nout)]
        nc = 0
        if np.random.random() < 0.5:
            a = HEAD
            for k in range(pp[v], pp[v + 1]):
                u = pd[k]
                if inside[u] and lab[u] > lab[a]:
                    a = u
            la = lab[a]
            for k in range(sp[v], sp[v + 1]):
                u = sd[k]
                if inside[u] and lab[u] <= la:
                    conf[nc] = u
                    nc += 1
        else:
            b = TAIL
            for k in range(sp[v], sp[v + 1]):
                u = sd[k]
                if inside[u] and lab[u] < lab[b]:
                    b = u
            lb = lab[b]
            for k in range(pp[v], pp[v + 1]):
                u = pd[k]
                if inside[u] and lab[u] >= lb:
                    conf[nc] = u
                    nc += 1
            a = prv[b]
        delta = nc - 1
        if delta > 0 and np.random.random() >= np.exp(-delta / temp):
            continue
        b = nxt[a]
        mid = (lab[a] + lab[b]) // 2
        if mid == lab[a]:
            def_relabel = True
        lab[v] = mid
        nxt[a], prv[v], nxt[v], prv[b] = v, a, b, v
        inside[v] = 1
        nout -= 1
        w = out[nout]
        out[where[v]] = w
        where[w] = where[v]
        for k in range(nc):
            u = conf[k]
            inside[u] = 0
            nxt[prv[u]], prv[nxt[u]] = nxt[u], prv[u]
            out[nout] = u
            where[u] = nout
            nout += 1
        if nout < best:
            best = nout
            best_out = out[:nout].copy()
    return best_out


def topo_start(n, pred, banned):
    """Topological order of the kernel without the banned words."""
    left = [sum(u not in banned for u in pred[v]) for v in range(n)]
    succ = [[] for _ in range(n)]
    for v in range(n):
        for u in pred[v]:
            succ[u].append(v)
    q = [v for v in range(n) if v not in banned and left[v] == 0]
    for v in q:
        for u in succ[v]:
            left[u] -= 1
            if left[u] == 0 and u not in banned:
                q.append(u)
    return np.array(q, np.int64)


def job(args):
    n, sp, sd, pp, pd, t0, t1, moves, seed, start = args
    return seed, anneal(n, sp, sd, pp, pd, t0, t1, moves, seed, start)


def greedy(names, needs, undefined, score):
    """Take the top-scoring word, simplify, repeat."""
    succ = {v: set() for v in range(len(names)) if v not in undefined}
    pred = {v: set() for v in succ}
    for v in succ:
        for d in needs[v]:
            if d not in undefined:
                succ[d].add(v)
                pred[v].add(d)
    static = score(succ, pred, None)
    chosen = []

    def prune(todo):
        while todo:
            v = todo.pop()
            if v not in succ:
                continue
            if v in succ[v]:
                chosen.append(v)
            elif succ[v] and pred[v]:
                continue
            for u in succ.pop(v):
                if u != v:
                    pred[u].discard(v)
                    todo.add(u)
            for u in pred.pop(v):
                if u != v:
                    succ[u].discard(v)
                    todo.add(u)
            todo.discard(v)

    prune(set(succ))
    while succ:
        v = max(succ, key=static.get) if static else max(succ, key=lambda x: score(succ, pred, x))
        chosen.append(v)
        todo = set()
        for u in succ.pop(v):
            pred[u].discard(v)
            todo.add(u)
        for u in pred.pop(v):
            succ[u].discard(v)
            todo.add(u)
        prune(todo)
    return chosen


def pagerank(succ, pred, x):
    """Importance flows from a word to the words that define it."""
    if x is not None:
        return None
    nodes = list(succ)
    i = {v: k for k, v in enumerate(nodes)}
    src = np.array([i[v] for v in nodes for _ in pred[v]])
    dst = np.array([i[d] for v in nodes for d in pred[v]])
    deg = np.array([max(1, len(pred[v])) for v in nodes])
    r = np.full(len(nodes), 1 / len(nodes))
    for _ in range(60):
        r = 0.15 / len(nodes) + 0.85 * np.bincount(dst, r[src] / deg[src], len(nodes))
    return dict(zip(nodes, r))


BASELINES = {
    "Most used first": lambda s, p, x: {v: len(s[v]) for v in s} if x is None else None,
    "PageRank": pagerank,
    "Most used, updated each step": lambda s, p, x: None if x is None else len(s[x]),
    "Uses × definition length, updated each step": lambda s, p, x: None if x is None else len(s[x]) * len(p[x]),
}


def check(names, needs, known):
    stage = unlock_order(len(names), needs, known)
    assert min(stage) >= 0, f"{stage.count(-1)} words stay locked"
    return max(stage)


if __name__ == "__main__":
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    runs = int(sys.argv[2]) if len(sys.argv) > 2 else 14
    names, needs, undefined, loops, red = prepare()
    out_file = ROOT / "data/solution.json"
    old = json.loads(out_file.read_text(encoding="utf-8")) if out_file.exists() else {}

    baselines = {}
    for label, score in BASELINES.items():
        sol = greedy(names, needs, undefined, score)
        check(names, needs, list(undefined) + sol)
        baselines[label] = len(sol)
        print(f"{label}: {len(sol)}", flush=True)

    ids = sorted(red.s)
    pos = {v: i for i, v in enumerate(ids)}
    n = len(ids)
    succ = [sorted(pos[u] for u in red.s[v]) for v in ids]
    pred = [sorted(pos[u] for u in red.p[v]) for v in ids]
    sp, sd = csr(succ, n)
    pp, pd = csr(pred, n)
    none = np.empty(0, np.int64)
    anneal(n, sp, sd, pp, pd, 0.6, 0.1, 1000, 0, none)
    t = time.time()
    anneal(n, sp, sd, pp, pd, 0.6, 0.1, 2_000_000, 0, none)
    rate = 2_000_000 / (time.time() - t)
    moves = int(rate * secs * 0.6)
    print(f"{rate / 1e6:.1f}M moves/s, {moves / 1e6:.0f}M moves per run", flush=True)

    results = []
    with ProcessPoolExecutor(min(runs, 14)) as ex:
        base = int(time.time()) % 100000
        jobs = [(n, sp, sd, pp, pd, [0.6, 0.45, 0.35][i % 3], [0.12, 0.15][i % 2], moves, base + i, none) for i in range(runs)]
        for seed, o in ex.map(job, jobs):
            results.append(o)
            print(f"seed {seed}: kernel part {len(o)}, loop breakers {len(o) + len(red.forced)}", flush=True)

    best = min(results, key=len)
    sol = red.forced + [ids[i] for i in best]
    rounds = check(names, needs, list(undefined) + sol)
    print(f"best: {len(sol)} loop breakers + {len(undefined)} undefined = {len(sol) + len(undefined)}; {rounds} rounds")
    same = old.get("n_words") == len(names) and old.get("kernel") == n and old.get("forced") == len(red.forced)
    pool = [sorted(names[ids[i]] for i in o) for o in results if len(o) <= len(best) + 3]
    if same and len(old["breakers"]) <= len(sol):
        print("kept earlier solution of", len(old["breakers"]))
        sol_names = old["breakers"]
    else:
        sol_names = sorted(names[v] for v in sol)
    out_file.write_text(json.dumps({
        "n_words": len(names), "kernel": n, "forced": len(red.forced), "breakers": sol_names,
        "forced_words": sorted(names[v] for v in red.forced), "baselines": baselines,
        "pool": pool + (old.get("pool", []) if same else []),
        "lower_bound": old.get("lower_bound") if same else None,
    }, ensure_ascii=False), encoding="utf-8")
