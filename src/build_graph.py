"""Turn parsed definitions into a graph: word -> the distinct words its definition uses.

Output: data/graph.json       {word: [words in its definition]}  (the dataset)
        data/undefined.json   {word: {"cat": category, "uses": n, "eg": example headword}}
"""
import json
import re
from collections import Counter, defaultdict

from parse import ROOT, ascii_fold

ABBREV = [
    (r"\bimp\.?\s*&\s*p\. ?p\.", "imperfect and past participle"), (r"\bp\. ?pr\.", "present participle"),
    (r"\bp\. ?p\.", "past participle"), (r"\bp\. ?a\.", "participial adjective"), (r"\bvb\. ?n\.", "verbal noun"),
    (r"\bimp\.", "imperfect"), (r"\bpl\b\.?", "plural"), (r"\bsing\.", "singular"), (r"\bpres\.", "present"),
    (r"\bpers\.", "person"), (r"\b3d\b", "third"), (r"\b2d\b", "second"), (r"\b1st\b", "first"),
    (r"\bcompar\.", "comparative"), (r"\bsuperl\.", "superlative"), (r"\bcontr\.", "contraction"),
    (r"\besp\b\.?", "especially"), (r"\bspecif\b\.?", "specifically"), (r"\bfig\.", "figuratively"),
    (r"\blit\.", "literally"), (r"\betc\b\.?", "et cetera"), (r"&c\b\.?", "et cetera"), (r"&", " and "),
    (r"\bi\. ?e\b\.?", "that is"), (r"\bviz\b\.?", "namely"), (r"\bcf\.", "compare"), (r"\blbs\b\.?", "pounds"),
    (r"\b[vn]\. ?[ti]\.", " "), (r",\s*(?:n|v|a|adv|prep)\b\.?(?=[\s,;]|$)", " "), (r"\bch\.", "chapter"),
    (r"\bobs\.", "obsolete"), (r"\badv\b\.?", "adverb"), (r"\borig\b\.?", "originally"), (r"\bsyn\b\.?", "synonym"),
    (r"\bvar\.", "variety"), (r"\bfem\.", "feminine"), (r"\bGr\.", "Greek"), (r"\bSt\.", "Saint"), (r"\bDr\.", "Doctor"),
    (r"\boz\b\.?", "ounces"), (r"\bSkr\.", "Sanskrit"), (r"\bprep\b\.?", "preposition"), (r"\bcomp\.", "compound"), (r"\bsp\. ?gr\.", "specific gravity"), (r"\bin\.(?=\s[a-z])", "inches"),
]
ABBREV = [(re.compile(p, re.I), r) for p, r in ABBREV]
TOKEN = re.compile(r"[A-Za-z]+(?:['\-][A-Za-z]+)*(?![\d])")


def normalise(d):
    d = ascii_fold(d)
    d = re.split(r"[,;]?\s*\be\. ?g\b", d)[0]
    d = re.sub(r"^(?:See|Cf)\b\.?(?:\s+(?:also|the Note|Note|under|in the Vocabulary))*\s*", "", d)
    d = re.sub(r"^(.{0,40}?\b(?:from|of) [A-Z][a-z]+),? (?:v|n|a|adv)\b.*", r"\1", d)
    for p, r in ABBREV:
        d = p.sub(r, d)
    return d


def tokens(d):
    """(word as printed, is mid-sentence capital, previous word). Digits and stray letters are skipped."""
    prev, prev_end = "", 0
    for m in TOKEN.finditer(d):
        if m.start() and d[m.start() - 1].isdigit():
            continue
        w = m.group(0)
        mid = bool(prev) and not re.search(r"[.:;?!]\s*$", d[prev_end:m.start()])
        cap, prev2 = w[0].isupper() and mid, prev
        prev, prev_end = w.lower(), m.end()
        w = re.sub(r"'s?$", "", w.lower())
        if len(w) > 1 or w in "aio":
            yield w, cap, prev2


class Resolver:
    """Map a printed word to a dictionary headword, trying the least invasive match first."""

    def __init__(self, entries, forms):
        self.e, self.forms, self.cache = entries, forms, {}

    def live(self, w):
        return w in self.e and not self.e[w]["obs"]

    def inflections(self, w):
        if w in self.forms:
            yield self.forms[w]
        if w.endswith("ies") or w.endswith("ied"):
            yield w[:-3] + "y"
        if w.endswith("ves"):
            yield w[:-3] + "f"
            yield w[:-3] + "fe"
        if w.endswith("es"):
            yield w[:-1]
            yield w[:-2]
        elif w.endswith("s") and not w.endswith("ss"):
            yield w[:-1]
        for suf in ("ed", "ing", "er", "est"):
            if w.endswith(suf) and len(w) > len(suf) + 2:
                st = w[: -len(suf)]
                if len(st) > 2 and st[-1] == st[-2]:
                    yield st[:-1]
                yield st + "e"
                yield st
                if st.endswith("i"):
                    yield st[:-1] + "y"
                if st.endswith("ck"):
                    yield st[:-1]

        if len(w) > 5:
            for a, b in (("ae", "a"), ("i", "us"), ("a", "um"), ("a", "on"), ("ata", "a"), ("ices", "ex"), ("ices", "ix")):
                if w.endswith(a):
                    yield w[: -len(a)] + b

    def derivations(self, w):
        if w.endswith("ily"):
            yield w[:-3] + "y"
        if w.endswith("ally"):
            yield w[:-4]
        if w.endswith("ly"):
            yield w[:-2]
            yield w[:-1] + "e"
        if w.endswith("iness"):
            yield w[:-5] + "y"
        if w.endswith("ness"):
            yield w[:-4]
        if w.endswith("like") and len(w) > 6:
            yield w[:-4]

    def variants(self, w):
        for a, b in (("our", "or"), ("or", "our"), ("is", "iz"), ("ys", "yz"), ("ae", "e"), ("oe", "e"), ("ll", "l"),
                     ("l", "ll"), ("re", "er"), ("ence", "ense"), ("gray", "grey"), ("grey", "gray"), ("ue", ""),
                     ("in", "en"), ("en", "in")):
            i = w.find(a)
            while i >= 0:
                yield w[:i] + b + w[i + len(a):]
                i = w.find(a, i + 1)

    def lookup(self, w):
        if w in self.e and self.live(w):
            return w
        for c in self.inflections(w):
            if self.live(c):
                return c
        if w in self.e:
            return w
        for gen in (self.inflections, self.derivations):
            for c in gen(w):
                if c in self.e:
                    return c
        for c in self.inflections(w):
            for d in self.derivations(c):
                if d in self.e:
                    return d
        return None

    def resolve(self, w):
        """List of headwords for a printed word, or None when the dictionary has no match."""
        if w not in self.cache:
            self.cache[w] = self._resolve(w)
        return self.cache[w]

    def _resolve(self, w):
        hit = self.lookup(w)
        if hit:
            return [hit]
        if "-" in w:
            hit = self.lookup(w.replace("-", "")) or self.lookup(w.replace("-", " "))
            if hit:
                return [hit]
            return None
        for pre in ("un", "non", "semi"):
            if w.startswith(pre) and len(w) > len(pre) + 3 and pre + "-" in self.e:
                base = self.lookup(w[len(pre):])
                if base:
                    return [pre + "-", base]
        if w.endswith("less") and len(w) > 6:
            base = self.lookup(w[:-4])
            if base:
                return [base, "-less"]
        for v in self.variants(w):
            if len(v) > 3:
                hit = self.lookup(v)
                if hit:
                    return [hit]
        for k in range(3, len(w) - 2):
            for sep in ("-", " "):
                if w[:k] + sep + w[k:] in self.e:
                    return [w[:k] + sep + w[k:]]
        return None


LATIN_END = re.compile(r"(?:us|um|is|ae|a|i|ata|ens|ensis|ii|ides|oides|ix|ex|on|os)$")


def one_edit(w):
    abc = "abcdefghijklmnopqrstuvwxyz"
    for i in range(len(w) + 1):
        a, b = w[:i], w[i:]
        if b:
            yield a + b[1:]
            for c in abc:
                yield a + c + b[1:]
        if len(b) > 1:
            yield a + b[1] + b[0] + b[2:]
        for c in abc:
            yield a + c + b


def find_corrections(missing, rs, uses, modern):
    """Scan errors: a lowercase, unknown word one letter away from a word definitions often use,
    or two common words run together. Real words (per WordNet) and Latin names are left alone."""
    fixes = {}
    for w, m in missing.items():
        if len(w) < 5 or w in modern or m["cap"] or m["taxon"] or "-" in w:
            continue
        near = {}
        for c in one_edit(w):
            if len(c) < 4 or c[0] != w[0]:
                continue
            hit = rs.lookup(c)
            if hit and uses[hit] >= 5:
                near[c] = uses[hit] + (10**6 if c in rs.e or c in modern else 0)
        if near and not (LATIN_END.search(w) and max(near.values()) % 10**6 < 40):
            fixes[w] = [max(near, key=near.get)]
            continue
        splits = [(min(uses[rs.lookup(w[:k]) or ""], uses[rs.lookup(w[k:]) or ""]), k) for k in range(3, len(w) - 2)
                  if w[:k] in rs.e and w[k:] in rs.e]
        if splits and max(splits)[0] >= 25:
            k = max(splits)[1]
            fixes[w] = [w[:k], w[k:]]
    return fixes


def build():
    entries = json.loads((ROOT / "data/entries.json").read_text(encoding="utf-8"))
    forms = json.loads((ROOT / "data/forms.json").read_text(encoding="utf-8"))
    modern = set((ROOT / "data/raw/wordnet_words.txt").read_text(encoding="utf-8").split("\n"))
    rs = Resolver(entries, forms)
    fixes = {}

    def words_of(text, head, missing):
        deps = {}

        def add(w, cap, prev):
            hit = rs.resolve(w)
            if hit is None and w in fixes:
                for c in fixes[w]:
                    add(c, False, "")
                return
            if hit is None and "-" in w:
                for part in w.split("-"):
                    if len(part) > 1 or part in "aio":
                        add(part, cap, prev)
                return
            if hit:
                deps.update(dict.fromkeys(hit))
                return
            deps[w] = None
            m = missing[w]
            m["uses"] += 1
            m["cap"] += cap
            m["taxon"] += bool(re.search(r"(?:idae|inae|aceae)$", w)) or prev in TAXON_WORDS or prev in missing and missing[prev]["taxon"] > 0
            m["eg"] = m["eg"] or head

        for w, cap, prev in tokens(normalise(text).replace("et cetera", " etcetera ")):
            if w == "etcetera":
                deps["et cetera"] = None
            else:
                add(w, cap, prev)
        return list(deps)

    def run():
        graph, missing = {}, defaultdict(lambda: {"uses": 0, "cap": 0, "taxon": 0, "eg": None})
        scratch = defaultdict(lambda: {"uses": 0, "cap": 0, "taxon": 0, "eg": None})
        for head, e in entries.items():
            if head in words_of(e["def"], head, scratch):
                for i, (d, pos, label) in enumerate(e["alts"]):
                    if head not in words_of(d, head, scratch):
                        e.update({"def": d, "pos": pos, "label": label, "alts": []})
                        break
            graph[head] = words_of(e["def"], head, missing)
        return graph, missing

    graph, missing = run()
    uses = Counter(d for ds in graph.values() for d in ds)
    fixes.update(find_corrections(missing, rs, uses, modern))
    graph, missing = run()

    undefined = {}
    for w, m in missing.items():
        if m["taxon"]:
            cat = "scientific name"
        elif m["cap"] * 2 > m["uses"]:
            cat = "proper name"
        elif w in modern and len(w) > 3:
            cat = "ordinary word"
        else:
            cat = "fragment"
        undefined[w] = {"cat": cat, "uses": m["uses"], "eg": m["eg"]}
    uses = Counter(d for ds in graph.values() for d in ds)
    for w, ds in graph.items():
        if not ds:
            undefined[w] = {"cat": "empty entry", "uses": uses[w], "eg": None}
    for e in entries.values():
        e.pop("alts", None)
    return entries, graph, undefined, fixes


TAXON_WORDS = {"genus", "genera", "family", "families", "order", "suborder", "tribe", "subgenus", "subfamily", "genus,"}


if __name__ == "__main__":
    entries, graph, undefined, fixes = build()
    (ROOT / "data/definitions.json").write_text(json.dumps(entries, ensure_ascii=False, indent=0), encoding="utf-8")
    (ROOT / "data/corrections.json").write_text(json.dumps({w: " ".join(f) for w, f in sorted(fixes.items())}, indent=0), encoding="utf-8")
    (ROOT / "data/graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=0), encoding="utf-8")
    (ROOT / "data/undefined.json").write_text(json.dumps(undefined, ensure_ascii=False, indent=0), encoding="utf-8")
    loops = [w for w, d in graph.items() if w in d]
    print(f"{len(graph)} headwords, {sum(map(len, graph.values()))} links, {len(undefined)} undefined, {len(loops)} self-referring")
    print(Counter(u["cat"] for u in undefined.values()))
    print(len(fixes), "corrections:", [f"{w}>{' '.join(f)}" for w, f in list(fixes.items())[::12]][:110])
    print("self-referring:", [f"{w}: {entries[w]['def'][:90]}" for w in loops[::14]])
    for cat in ("ordinary word", "proper name", "scientific name", "fragment", "empty entry"):
        ws = sorted((w for w in undefined if undefined[w]["cat"] == cat), key=lambda w: -undefined[w]["uses"])
        print(f"\n{cat}: {len(ws)}, used once: {sum(undefined[w]['uses'] <= 1 for w in ws)}")
        print([f"{w}:{undefined[w]['uses']}" for w in ws[:60]])
        print("   tail:", ws[len(ws) // 2: len(ws) // 2 + 50])
