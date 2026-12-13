"""Compute layout and statistics from the solution and pack them for the web page (web/data)."""
import csv
import gzip
import json
import math
import shutil
from collections import Counter

import numpy as np
from numba import njit

from parse import ROOT
from reduce import load, sccs, unlock_order

OUT = ROOT / "web/data"
NO_ENTRY, CIRCULAR, BREAKER, UNLOCKED = 0, 1, 2, 3
SHARD = 512


def csr(adj):
    ptr = np.zeros(len(adj) + 1, np.uint32)
    ptr[1:] = np.cumsum([len(a) for a in adj])
    return ptr, np.fromiter((u for a in adj for u in a), np.uint32, int(ptr[-1]))


@njit(cache=True)
def reach_counts(n, ptr, dat, order, backwards):
    """For every word: how many others it rests on (forwards), or how many rest on it (backwards).
    order lists unlocked words by round; 64 sources are propagated at once as bits."""
    total = np.zeros(n, np.uint32)
    mask = np.zeros(n, np.uint64)
    for lo in range(0, n, 64):
        mask[:] = 0
        for b in range(lo, min(lo + 64, n)):
            mask[b] |= np.uint64(1) << np.uint64(b - lo)
        if not backwards:
            for v in order:
                m = mask[v]
                for k in range(ptr[v], ptr[v + 1]):
                    m |= mask[dat[k]]
                mask[v] = m
        else:
            for i in range(len(order) - 1, -1, -1):
                v = order[i]
                m = mask[v]
                if m:
                    for k in range(ptr[v], ptr[v + 1]):
                        mask[dat[k]] |= m
        for v in range(n):
            m = mask[v]
            c = 0
            while m:
                m &= m - np.uint64(1)
                c += 1
            total[v] += c
    return total - 1


def layout(n, stage, parent, cat, uses):
    """Core disc of starting words (most used at the centre), then one full ring per round, like a trunk.
    Within a ring, words keep the order of the words that unlocked them, so branches run outward
    without crossing; each ring is turned to sit as close to its parents as possible."""
    angle = np.zeros(n)
    x, y = np.zeros(n, np.float32), np.zeros(n, np.float32)
    rank = {BREAKER: 0, CIRCULAR: 1, NO_ENTRY: 2}
    core = sorted((v for v in range(n) if stage[v] == 0), key=lambda v: (rank[cat[v]], -uses[v]))
    golden = math.pi * (3 - math.sqrt(5))
    for i, v in enumerate(core):
        r, angle[v] = math.sqrt(i + 0.5), (i * golden) % math.tau
        x[v], y[v] = r * math.cos(angle[v]), r * math.sin(angle[v])
    by_stage = [[] for _ in range(max(stage) + 1)]
    for v in range(n):
        by_stage[stage[v]].append(v)
    gap = 1.15
    edge = math.sqrt(len(core)) + 4
    radii = [edge]
    for s in range(1, len(by_stage)):
        ring = sorted(by_stage[s], key=lambda v: (angle[parent[v]], parent[v], (v * 2654435761) % 2**32))
        k = len(ring)
        per_row = math.tau * edge / gap
        rows = max(1, round(k / per_row))
        base = np.arange(k) * math.tau / k
        want = angle[[parent[v] for v in ring]]
        turn = np.angle(np.exp(1j * (want - base)).sum())
        full = min(1.0, k / per_row) ** 0.5
        a = base + turn
        a += (1 - full) * np.angle(np.exp(1j * (want - a)))
        for i, v in enumerate(ring):
            angle[v] = a[i] % math.tau
            r = edge + (i % rows + 0.5) * gap
            x[v], y[v] = r * math.cos(a[i]), r * math.sin(a[i])
        edge += gap * max(0.45, rows if rows > 1 else min(1.0, 1.2 * k / per_row))
        radii.append(edge)
    return x, y, radii


def write_gz(path, data):
    with open(str(path) + ".gz", "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", compresslevel=9, mtime=0) as g:
        g.write(data)


def main():
    names, needs, undefined = load()
    n = len(names)
    idx = {w: i for i, w in enumerate(names)}
    defs = json.loads((ROOT / "data/definitions.json").read_text(encoding="utf-8"))
    und = json.loads((ROOT / "data/undefined.json").read_text(encoding="utf-8"))
    sol = json.loads((ROOT / "data/solution.json").read_text(encoding="utf-8"))
    breakers = {idx[w] for w in sol["breakers"]}
    self_ref = {v for v in breakers if v in needs[v]}
    assert not breakers & undefined

    cat = [UNLOCKED] * n
    for v in undefined:
        cat[v] = NO_ENTRY
    for v in breakers:
        cat[v] = CIRCULAR if v in self_ref else BREAKER
    stage = unlock_order(n, needs, undefined | breakers)
    assert min(stage) == 0, "solution does not unlock everything"
    uses = Counter(d for ds in needs for d in ds)

    parent = [-1] * n
    for v in range(n):
        if stage[v] > 0:
            parent[v] = min(needs[v], key=lambda d: (-stage[d], uses[d], d))
            assert stage[parent[v]] == stage[v] - 1

    ptr, dat = csr(needs)
    order = np.array(sorted((v for v in range(n) if stage[v] > 0), key=lambda v: stage[v]), np.int64)
    rests_on = reach_counts(n, ptr, dat, order, False)
    opens = reach_counts(n, ptr, dat, order, True)
    x, y, radii = layout(n, stage, parent, cat, uses)

    # Overwrite in place: a sync client may hold a lock on a folder that is deleted and recreated.
    (OUT / "defs").mkdir(parents=True, exist_ok=True)
    write_gz(OUT / "words.txt", "\n".join(names).encode())
    core = b"".join([
        x.astype("<f4").tobytes(), y.astype("<f4").tobytes(), np.array(parent, "<i4").tobytes(),
        np.array([uses[v] for v in range(n)], "<u4").tobytes(), rests_on.astype("<u4").tobytes(),
        opens.astype("<u4").tobytes(), np.array(stage, "<u2").tobytes(), np.array(cat, "u1").tobytes()])
    write_gz(OUT / "core.bin", core)
    write_gz(OUT / "links.bin", ptr.astype("<u4").tobytes() + dat.astype("<u4").tobytes())
    for lo in range(0, n, SHARD):
        rows = []
        for w in names[lo:lo + SHARD]:
            e = defs.get(w)
            rows.append([e["def"], e["pos"], e["label"]] if e else 0)
        write_gz(OUT / f"defs/{lo // SHARD}.json", json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode())

    def row(v, *extra):
        return [names[v], *extra]

    main_words = [v for v in range(n) if stage[v] > 0 and " " not in names[v]]
    deepest = sorted(main_words, key=lambda v: (-stage[v], -int(rests_on[v])))[:12]
    heaviest = sorted(main_words, key=lambda v: -int(rests_on[v]))[:12]
    common = sorted((v for v in main_words if uses[v] >= 100), key=lambda v: -stage[v])[:12]
    chain, v = [], deepest[0]
    while v >= 0:
        chain.append(names[v])
        v = parent[v]
    top = [v for v, _ in uses.most_common(400)]
    grammar = set("""of a the or to in and one an as by which with being who having for from that is on not any same also
        other at like be into two it its are but out their his he such more than when up there some this between without
        et\xa0cetera each no etc upon under over through so if those these was all only very often either has have been
        usually especially et""".replace("\xa0", " ").split()) | {"et cetera"}
    need_len = [(len(needs[v]), v) for v in range(n)]
    pairs = []
    sets = {v: set(needs[v]) for v in range(n)}
    for v in range(n):
        for d in needs[v]:
            if d > v and v in sets[d]:
                pairs.append((uses[v] + uses[d], v, d))
    pairs.sort(reverse=True)
    big = max(sccs(needs, list(range(n))), key=len)
    pool = sol["pool"]
    always = set(sol["forced_words"])
    if pool:
        always |= set.intersection(*[set(p) for p in pool]) if pool else set()
    ever = set(sol["forced_words"]) | {w for p in pool for w in p}
    und_cats = Counter(u["cat"] for u in und.values())

    subtree = np.ones(n, np.int64)
    for v in order[::-1]:
        subtree[parent[v]] += subtree[v]
    gates = sorted((v for v in range(n) if stage[v] > 5), key=lambda v: -subtree[v])
    released = Counter(parent[v] for v in range(n) if stage[v] > 1)

    stats = {
        "releasers": [row(v, k, stage[v]) for v, k in released.most_common(12)],
        "n": n, "headwords": len(defs), "links": int(ptr[-1]), "shard": SHARD,
        "start": len(undefined) + len(breakers), "noEntry": len(undefined), "circular": len(self_ref),
        "breakers": len(breakers) - len(self_ref), "lower": len(undefined) + (sol["lower_bound"] or 0),
        "kernel": sol["kernel"], "forced": sol["forced"], "knot": len(big), "rounds": max(stage),
        "perRound": [Counter(stage)[s] for s in range(max(stage) + 1)], "radii": [round(r, 2) for r in radii],
        "baselines": {k: b + len(undefined) for k, b in sol["baselines"].items()},
        "runs": len(pool), "always": len(always), "ever": len(ever),
        "neverUsed": sum(1 for v in range(n) if uses[v] == 0), "undefinedCats": und_cats,
        "mostUsed": [row(v, uses[v], cat[v]) for v in top[:20]],
        "mostUsedContent": [row(v, uses[v], cat[v]) for v in top if names[v] not in grammar][:20],
        "opens": [row(v, int(opens[v]), cat[v]) for v in sorted(range(n), key=lambda v: -int(opens[v])) if names[v] not in grammar and stage[v] == 0][:20],
        "opensGrammar": [row(v, int(opens[v]), cat[v]) for v in sorted(range(n), key=lambda v: -int(opens[v]))[:20]],
        "deepest": [row(v, stage[v], int(rests_on[v])) for v in deepest],
        "heaviest": [row(v, int(rests_on[v]), stage[v]) for v in heaviest],
        "deepestCommon": [row(v, stage[v], uses[v]) for v in common],
        "chain": chain[::-1],
        "longestDef": [row(v, k) for k, v in sorted(need_len, reverse=True)[:8]],
        "pairs": [[names[a], names[b]] for _, a, b in pairs if names[a] not in grammar and names[b] not in grammar][:24],
        "pairCount": len(pairs),
        "missingUsed": [[w, u["uses"], u["cat"]] for w, u in sorted(und.items(), key=lambda kv: -kv[1]["uses"])[:20]],
        "maxRests": int(max(rests_on)),
    }
    write_gz(OUT / "stats.json", json.dumps(stats, ensure_ascii=False).encode())
    write_gz(OUT / "undefined.json", json.dumps([[w, u["cat"], u["uses"], u["eg"]] for w, u in sorted(und.items())], ensure_ascii=False).encode())

    kind = {NO_ENTRY: "no definition in dictionary", CIRCULAR: "defined using itself", BREAKER: "breaks a circular chain"}
    with open(ROOT / "data/starting_words.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f)
        wr.writerow(["word", "reason", "undefined type", "times used in definitions", "words that stay locked without it"])
        for v in sorted((v for v in range(n) if stage[v] == 0), key=lambda v: -uses[v]):
            wr.writerow([names[v], kind[cat[v]], und.get(names[v], {}).get("cat", ""), uses[v], int(opens[v])])
    shutil.copy(ROOT / "data/starting_words.csv", OUT / "starting_words.csv")

    print("gatekeepers", [(names[v], int(subtree[v]), stage[v]) for v in gates[:200:8]])
    brief = {k: v for k, v in stats.items() if k not in ("perRound", "radii")}
    print(json.dumps(brief, ensure_ascii=False, indent=None))
    print("page data:", round(sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
