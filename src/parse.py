"""Parse Project Gutenberg's Webster's Unabridged (1913) into one definition per headword.

Output: data/entries.json  {word: {"def": main definition, "pos": ..., "label": ..., "obs": bool}}
        data/forms.json    {inflected form: headword}, as stated by the dictionary itself

The main definition of a word is the first sentence of its first non-obsolete sense,
without quotations, usage examples, editorial notes, subject labels or etymology.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/raw/pg29765.txt"

LIGATURES = str.maketrans({"æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ð": "th", "þ": "th", "’": "'", "‘": "'"})


def ascii_fold(s):
    s = unicodedata.normalize("NFKD", s.translate(LIGATURES))
    return "".join(c for c in s if not unicodedata.combining(c))


def letters(s):
    return re.sub(r"[^a-z]", "", ascii_fold(s).lower())


# Spellings whose everyday word is not the most developed entry: start of the sense to use instead.
MAIN_SENSE = {"i": "The nominative case", "may": "An auxiliary verb", "will": "As an auxiliary",
              "well": "In a good or proper manner", "mean": "To have in the mind", "saw": "An instrument for cutting"}

# Headwords whose capitalised form lost an accented letter in the source file.
BROKEN_HEADS = {"CAADA": "CANADA", "CAONCITO": "CANONCITO", "PION": "PINON", "SEOR": "SENOR", "SEORA": "SENORA",
                "SEORITA": "SENORITA", "ZUIAN": "ZUNIAN", "PI CLOTH": "PINA CLOTH"}

HEAD = re.compile(r"^-?[A-Z][A-Z0-9 ;.,'&\-]*$")


def split_entries(lines):
    """Yield (headword line, body lines). A headword line is capitals, after a blank line,
    and is repeated with stress marks at the start of the next line."""
    starts = []
    for i in range(1, len(lines) - 1):
        ln = lines[i]
        if not HEAD.match(ln) or lines[i - 1].strip():
            continue
        ln = lines[i] = BROKEN_HEADS.get(ln, ln)
        head, nxt = letters(ln.split(";")[0]), letters(lines[i + 1])
        is_letter = re.fullmatch(r"[A-Z]\.?", ln) and not lines[i + 1].strip() and lines[i + 2].strip()
        if is_letter or (head and nxt.startswith(head[:3])):
            starts.append(i)
    for a, b in zip(starts, starts[1:] + [len(lines)]):
        yield lines[a], lines[a + 1:b]


ABBR = r"(?:etc|e\. ?g|i\. ?e|viz|St|Mr|Mrs|Dr|Sir|cf|Cf|esp|Esp|U|S|N|E|W|A|B|C|D|v|n|a|p|pl|vol|No|Fig|fig|Gr|L|F|AS|Lat|Eng|Scot|Amer|Fahr|approx|sp|spp|var)"
SENT_END = re.compile(r"(?<!\b" + r")(?<!\b".join(
    ["e. g", "i. e", "viz", "St", "Mr", "Mrs", "Dr", "cf", "Cf", "esp", "Esp", "U", "S", "No", "Fig", "fig",
     "Fahr", "sp", "v", "pl", "Gr", "Lat", "Eng"]) + r")[.?!][\"')]*(?=\s+[\"'(\[A-Z0-9]|\s*$)")


# Entries whose text is garbled in the source file but still readable.
REPAIRS = {
    "Defn: [fragrans. -antis, p.pr. of fragrare to emit a smell of": "Defn: [",
    "fragrance: cf. OF. fragrant. Affecting the olfactory nerves": "] Affecting the olfactory nerves",
    "Defn: [friabilis, fr. friare to rub, break, or crumble into small": "Defn: [",
    "pieces, cf. fricare to rub, E. fray. cf. F. friable.) Easily": "] Easily",
    "1. To exist actually, or in the world of fact; to have ex": "1. To exist actually, or in the world of fact; to have existence.",
}


def join_lines(lines):
    """Join wrapped lines. The text wraps near 70 columns, so an early break before a capital is a
    quotation starting on its own line, even where its punctuation was lost."""
    out = lines[0].strip()
    for prev, ln in zip(lines, lines[1:]):
        ln = ln.strip()
        early = len(prev.rstrip()) + 1 + len(ln.split(" ")[0]) < 66
        out += (" ¶ " if early and re.match(r"[\"'(]?[A-Z]", ln) else " ") + ln
    return out


def strip_brackets(s):
    prev = None
    while prev != s:
        prev, s = s, re.sub(r"\[[^\[\]]*\]", " ", s)
    s = re.sub(r"\[[^\]]*$", " ", s)
    return s.replace("]", " ")


def clean_definition(text):
    """First sentence of a sense with labels, examples and usage remarks removed."""
    t = re.sub(r"(?<=[a-z;,.])\s*¶\s*", ". ", text).replace("¶", " ")
    t = re.sub(r"\[[^\[\]]*\](?=\s+[\"A-Z])", ". ", t)
    t = strip_brackets(t)
    t = re.sub(r"(?<=[a-z]{3})\.(?=[A-Z][a-z])", ". ", t)
    t = re.sub(r"\{[^}]*\}", " ", t)
    # Subject labels and scientific names, e.g. (Zoöl.) and (Mus musculus), start with a capital.
    t = re.sub(r"\(\s*[A-Z][^()]*\)", " ", t)
    t = re.sub(r"\((?:[a-z]|\d{1,2})\)", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ;,:-")
    t = re.sub(r"^[.\s(]+", "", t)
    m = SENT_END.search(t)
    if m:
        t = t[:m.start()]
    t = re.split(r"[;:,.]?\s+(?:as|thus)[,:](?:\s|$)|[;:]\s+as\s", t)[0]
    parts = re.split(r"\s+--\s*|\s*--\s+", t)
    if letters(parts[0]):
        t = parts[0]
    t = re.sub(r"\"[^\"]*\"?", lambda q: q.group(0).strip('"') if len(q.group(0).split()) <= 3 else " ", t)
    t = re.sub(r"[;:,]\s+(?:as|thus|viz)\s*[:;,.]?\s*$", "", t)
    return re.sub(r"\s+", " ", t).strip(" ;,:-.")


OBS = re.compile(r"\[[^\]]*\bObs(?:\.|oles)")


def is_obsolete(text):
    """True when an [Obs.] tag belongs to the first sentence, not to a phrase listed further on."""
    m = OBS.search(text)
    if not m:
        return False
    before = text[:m.start()].rstrip()
    return not any(e.end() < len(before) for e in SENT_END.finditer(before))


BLOCK = re.compile(r"^(?:(\d{1,3})\.\s|Defn:|\(([a-z])\)\s|Note:|Syn\.|-- )")


def senses(body):
    """Yield (text, obsolete) for every sense in an entry, in printed order."""
    blocks, cur = [], []
    for ln in body:
        if not ln.strip():
            if cur:
                blocks.append(cur)
            cur = []
        else:
            if cur and BLOCK.match(ln) and (ln.startswith("(a)") or ln.startswith("Defn:")):
                blocks.append(cur)
                cur = []
            cur.append(ln)
    if cur:
        blocks.append(cur)
    if not blocks:
        return "", []

    # An etymology bracket can span a blank line; the header runs until its brackets balance.
    header = " ".join(blocks[0])
    rest = blocks[1:]
    out, pending_label = [], ""
    for b in rest:
        text = join_lines(b)
        m = BLOCK.match(text)
        if text.startswith(("Note:", "Syn.", "-- ")) or not m:
            if not out and not m and len(text) > 3 and not text.startswith(("Syn", "Note")):
                out.append((text, is_obsolete(text)))
            continue
        if text.startswith("Defn:"):
            body_text = pending_label + " " + text[5:]
            pending_label = ""
        else:
            body_text = re.sub(r"^\d{1,3}\.\s", "", text)
            body_text = re.sub(r"^Etym:\s*\[[^\]]*\]?", "", body_text).strip()
            if not letters(clean_definition(body_text)):
                pending_label = body_text
                continue
            pending_label = ""
        out.append((body_text, is_obsolete(body_text)))
    if not out:
        ref = re.search(r"((?:imp|p\. ?p|p\. ?pr|pl|pres|obs|compar|superl|sing|3d pers|contr)\b.{0,60}? of [A-Z][a-z\-]+)", strip_brackets(header), re.I)
        if ref:
            out.append((ref.group(1), False))
            return header, out
        inline = re.split(r"(?:,|`|\"|\s)\s*(?:n|a|v\. ?t|v\. ?i|adv|n\. ?pl|prep|interj)\.(?=\s|$)", strip_brackets(header), maxsplit=1)
        if len(inline) == 2:
            out.append((inline[1], bool(OBS.search(header))))
    return header, out


POS = re.compile(r"(?:,|\.|\)|\s)\s*(n|a|adj|adv|v|prep|conj|interj|pron|p|imp|prefix|suffix)\.?\s*(?:[,&.(;\[]|t\.|i\.|pl\.|Etym|$|\s)")
POS_NAME = {"n": "noun", "a": "adjective", "adj": "adjective", "adv": "adverb", "v": "verb", "prep": "preposition",
            "conj": "conjunction", "interj": "interjection", "pron": "pronoun", "p": "participle", "imp": "verb form"}

FORM_KEYS = re.compile(
    r"(?:imp|p\. ?p|p\. ?pr|p\. ?a|vb\. ?n|pl|[Cc]ompar|[Ss]uperl|Obj|Poss|obs\. ?p|pres|3d pers|fem)\.?(?:\s*(?:&|and)\s*(?:p\. ?p|vb\. ?n|p\. ?a)\.?)*",
)


def header_forms(header):
    """Inflected forms printed in the entry header: [imp. Ran or Run; p. p. Run; p. pr. Running], pl. Mice."""
    head = header.split("Etym:")[0]
    forms = set()
    for m in re.finditer(FORM_KEYS.pattern + r"\s+((?:[A-Z][A-Za-z'\"`*\-]+)(?:\s*(?:\([^)]*\))?(?:,| or| and|, or)\s+[A-Z][A-Za-z'\"`*\-]+)*)", head):
        for w in re.split(r"\s*(?:\([^)]*\))?(?:,| or| and)\s+", m.group(1)):
            w = re.sub(r"[^a-z\-]", "", ascii_fold(w).lower()).strip("-")
            if len(w) > 1:
                forms.add(w)
    return forms


RUN_ON = re.compile(r"--\s+([A-Z][A-Za-z\"`*'\-]+),\s+(n|a|adv|v)\.")


def parse():
    lines = RAW.read_text(encoding="utf-8").splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("*** START"))
    end = next(i for i, l in enumerate(lines) if l.startswith("*** END"))
    lines = [REPAIRS.get(l.rstrip(), l) for l in lines[start + 1:end]]

    cands, forms = {}, {}
    n_entries = 0
    for head, body in split_entries(lines):
        n_entries += 1
        header, sens = senses(body)
        names = []
        for h in head.split(";"):
            h = re.sub(r"\s+", " ", re.sub(r"[.,]", "", ascii_fold(h).lower())).strip()
            if letters(h):
                names.append(h)
        pm = POS.search(header.split("Etym:")[0])
        pos = POS_NAME.get(pm.group(1), pm.group(1)) if pm else ""
        head_obs = bool(re.search(r"\bobs\.", header.split("Etym:")[0])) or bool(OBS.search(header))
        label = ""
        lm = re.search(r"\(([A-Z][^()]{1,28}\.)\)", strip_brackets(header))
        if lm:
            label = lm.group(1)

        cleaned = []
        for text, obs in sens:
            d = clean_definition(text)
            if letters(d):
                lab = re.search(r"^\s*\(([A-Z][^()]{1,28})\)", text)
                cleaned.append((d, obs or head_obs, lab.group(1) if lab else label))
        for name in names:
            slot = cands.setdefault(name, [])
            for d, obs, lab in cleaned:
                slot.append({"def": d, "pos": pos, "label": lab, "obs": obs, "dev": len(cleaned)})
        main = names[0] if names else None
        if main and " " not in main:
            for f in header_forms(header):
                forms.setdefault(f, main)
            for m in RUN_ON.finditer(" ".join(body)):
                f = re.sub(r"[^a-z\-]", "", ascii_fold(m.group(1)).lower())
                if len(f) > 2 and f[:2] == main[:2]:
                    forms.setdefault(f, main)

    def rank(c):
        is_ref = bool(re.match(r"(?:See|Cf)\b", c["def"]))
        is_affix = bool(re.match(r"An? (?:\w+ )*?(?:prefix|suffix)\b", c["def"]))
        is_letter_name = bool(re.search(r"\bletter of the English\b", c["def"])) and not c["def"].startswith("The nominative")
        is_stub = len(letters(c["def"])) < 3
        # Of several entries with one spelling, the most developed stands for the everyday word.
        return (is_stub, c["obs"], is_ref, is_affix, is_letter_name, -c["dev"])

    entries = {}
    for w, cs in cands.items():
        cs = sorted(cs, key=rank)
        entries[w] = min(cs, key=rank) if cs else {"def": "", "pos": "", "label": "", "obs": False}
        if w in MAIN_SENSE:
            hit = [c for c in cs if c["def"].startswith(MAIN_SENSE[w])]
            if not hit:
                print("MAIN_SENSE not found:", w, [c["def"][:70] for c in cs])
            entries[w] = hit[0] if hit else entries[w]
        # Other usable senses, in order of preference, for words whose main sense turns out circular.
        alts = [c for c in cs if c is not entries[w] and rank(c)[:5] == (False,) * 5]
        entries[w] = {k: v for k, v in entries[w].items() if k != "dev"}
        entries[w]["alts"] = [] if w in MAIN_SENSE else [[c["def"], c["pos"], c["label"]] for c in alts]
        entries[w]["senses"] = len(cs)
    return entries, forms, n_entries


if __name__ == "__main__":
    entries, forms, n = parse()
    out = ROOT / "data"
    (out / "entries.json").write_text(json.dumps(entries, ensure_ascii=False, indent=0), encoding="utf-8")
    (out / "forms.json").write_text(json.dumps(forms, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    empty = [w for w, e in entries.items() if not e["def"]]
    print(f"{n} entries, {len(entries)} distinct headwords, {len(empty)} without a definition, {len(forms)} stated forms")
    print("no definition:", empty)
    for w in sys.argv[1:]:
        print(f"{w!r}: {entries.get(w)}")
