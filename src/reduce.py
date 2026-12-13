"""Exact reductions for the minimum feedback vertex set (no reduction can change the optimum).

Edges run from a definition word to the word it helps unlock. References: Levy & Low (1988) for
IN0/OUT0/LOOP/IN1/OUT1, Lin & Jou (2000) for PIE/CORE/DOME.
"""
import json
from parse import ROOT


def load():
    graph = json.loads((ROOT / "data/graph.json").read_text(encoding="utf-8"))
    undefined = json.loads((ROOT / "data/undefined.json").read_text(encoding="utf-8"))
    names = sorted(set(graph) | set(undefined))
    idx = {w: i for i, w in enumerate(names)}
    needs = [[] for _ in names]
    for w, ds in graph.items():
        needs[idx[w]] = [idx[d] for d in ds]
    return names, needs, {idx[w] for w in undefined}


def sccs(succ, nodes):
    """Tarjan's algorithm, iterative. succ: dict or list of iterables."""
    index, low, on, stack, out, n = {}, {}, set(), [], [], 0
    for root in nodes:
        if root in index:
            continue
        index[root] = low[root] = n
        n += 1
        stack.append(root)
        on.add(root)
        work = [(root, iter(succ[root]))]
        while work:
            v, it = work[-1]
            for u in it:
                if u not in index:
                    index[u] = low[u] = n
                    n += 1
                    stack.append(u)
                    on.add(u)
                    work.append((u, iter(succ[u])))
                    break
                if u in on and index[u] < low[v]:
                    low[v] = index[u]
            else:
                work.pop()
                if work and low[v] < low[work[-1][0]]:
                    low[work[-1][0]] = low[v]
                if low[v] == index[v]:
                    comp = []
                    while True:
                        u = stack.pop()
                        on.discard(u)
                        comp.append(u)
                        if u == v:
                            break
                    out.append(comp)
    return out


class Reducer:
    def __init__(self, succ, pred):
        self.s, self.p = succ, pred
        self.forced = []
        self.stats = {}

    def drop(self, v, todo):
        for u in self.s.pop(v):
            if u != v:
                self.p[u].discard(v)
                todo.add(u)
        for u in self.p.pop(v):
            if u != v:
                self.s[u].discard(v)
                todo.add(u)
        todo.discard(v)

    def count(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n

    def local(self, todo):
        s, p = self.s, self.p
        while todo:
            v = todo.pop()
            if v not in s:
                continue
            if v in s[v]:
                self.forced.append(v)
                self.count("loop")
                self.drop(v, todo)
            elif not s[v] or not p[v]:
                self.count("acyclic")
                self.drop(v, todo)
            elif len(p[v]) == 1 or len(s[v]) == 1:
                ins, outs = list(p[v]), list(s[v])
                self.count("merged")
                self.drop(v, todo)
                for a in ins:
                    for b in outs:
                        s[a].add(b)
                        p[b].add(a)
                todo.update(ins)
                todo.update(outs)

    def cut(self, a, b, todo):
        self.s[a].discard(b)
        self.p[b].discard(a)
        todo.add(a)
        todo.add(b)

    def pie(self, todo):
        """Edges between components, or between components once 2-cycles are ignored, lie on no minimal cycle of use."""
        one_way = {v: [u for u in self.s[v] if v not in self.s[u]] for v in self.s}
        comp = {}
        for i, c in enumerate(sccs(one_way, list(self.s))):
            for v in c:
                comp[v] = i
        cuts = [(v, u) for v in self.s for u in one_way[v] if comp[v] != comp[u]]
        for e in cuts:
            self.cut(*e, todo)
        self.count("edges cut (PIE)", len(cuts))

    def core(self, todo):
        """If v's neighbours are all two-way and form a clique with v, take the neighbours."""
        s, p = self.s, self.p
        for v in list(s):
            if v not in s or s[v] != p[v]:
                continue
            nb = s[v]
            if all(len(s[u]) >= len(nb) and len(p[u]) >= len(nb) for u in nb) and all(
                w in s[u] for u in nb for w in nb if w != u
            ):
                for u in list(nb):
                    self.forced.append(u)
                    self.count("clique")
                    self.drop(u, todo)

    def dome(self, todo):
        """Drop one-way edge a->b when every cycle through it contains a shorter one.
        Cuts apply immediately: two edges could otherwise each justify removing the other."""
        s, p, n = self.s, self.p, 0
        for a in s:
            pi_p = [x for x in p[a] if x not in s[a]]
            for b in list(s[a]):
                if a in s[b]:
                    continue
                if all(x in p[b] for x in pi_p) or all(x in s[a] for x in s[b] if x not in p[b]):
                    self.cut(a, b, todo)
                    n += 1
        self.count("edges cut (DOME)", n)

    def run(self, verbose=False):
        self.local(set(self.s))
        while True:
            n, m = len(self.s), sum(map(len, self.s.values()))
            if verbose:
                print(f"  kernel: {n} words, {m} links, {len(self.forced)} forced so far")
            todo = set()
            self.pie(todo)
            self.core(todo)
            self.dome(todo)
            self.local(todo)
            if (n, m) == (len(self.s), sum(map(len, self.s.values()))):
                return self


def prepare(verbose=True):
    """Returns names, needs, undefined, self_loops, reducer (with the kernel in .s/.p)."""
    names, needs, undefined = load()
    succ = {v: set() for v in range(len(names)) if v not in undefined}
    pred = {v: set() for v in succ}
    for v in succ:
        for d in needs[v]:
            if d not in undefined:
                succ[d].add(v)
                pred[v].add(d)
    self_loops = {v for v in succ if v in succ[v]}
    if verbose:
        print(f"{len(names)} words; {len(undefined)} undefined, {len(self_loops)} self-referring")
        big = max(sccs(succ, list(succ)), key=len)
        print(f"largest knot of mutually dependent words: {len(big)}")
    red = Reducer(succ, pred).run(verbose)
    return names, needs, undefined, self_loops, red


def unlock_order(names_n, needs, known):
    """Rounds of unlocking from a starting set. stage[v] = 0 for known, k for round k, -1 if never unlocked."""
    stage = [-1] * names_n
    left = [len(d) for d in needs]
    users = [[] for _ in range(names_n)]
    for v, ds in enumerate(needs):
        for d in ds:
            users[d].append(v)
    frontier = list(known)
    for v in frontier:
        stage[v] = 0
    k = 0
    while frontier:
        k += 1
        nxt = []
        for d in frontier:
            for v in users[d]:
                left[v] -= 1
                if left[v] == 0 and stage[v] < 0:
                    stage[v] = k
                    nxt.append(v)
        frontier = nxt
    return stage


if __name__ == "__main__":
    import time
    t = time.time()
    names, needs, undefined, loops, red = prepare()
    print(red.stats, f"{time.time() - t:.1f}s")
    s = red.s
    print("kernel", len(s), "links", sum(map(len, s.values())), "forced", len(red.forced))
    two = sum(1 for v in s for u in s[v] if v in s[u])
    print("links in 2-cycles:", two, "SCC sizes:", sorted(map(len, sccs(s, list(s))), reverse=True)[:10])
