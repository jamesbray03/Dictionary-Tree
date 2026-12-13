# The Dictionary Tree

What is the smallest set of words you need to know to work out every other word in a dictionary
from its definitions alone?

**Open it: https://jamesbray03.github.io/Dictionary-Tree/**

## Publishing

Every push to `main` publishes the `web/` folder to GitHub Pages (`.github/workflows/pages.yml`).

## Run it on your own network

Double-click `start.bat`, or run `py serve.py`. It prints two addresses: one for this laptop and one
for other devices on the same Wi-Fi. Only Python is needed. To use another port: `py serve.py 9000`.

If other devices cannot connect, Windows Firewall is blocking Python. This happens when the Wi-Fi is set
to "Public". On a network you trust, change it in Settings > Network & internet > Wi-Fi > (network)
properties > Private network.

## Files

| Path | Contents |
|---|---|
| `data/graph.json` | The dataset: every word and the words in its definition |
| `data/definitions.json` | The main definition chosen for each word |
| `data/starting_words.csv` | The starting words, why each is needed, and what it holds up |
| `data/undefined.json` | Words used in definitions that have no definition themselves |
| `data/corrections.json` | Scanning errors that were corrected |
| `data/solution.json` | Loop breakers, proven lower bound and alternative answers |
| `web/` | The page |

## Rebuild

Needs `numpy numba highspy ortools` (`uv pip install numpy numba highspy ortools`). Run in order:

    python src/parse.py          # dictionary text -> one definition per word
    python src/build_graph.py    # definitions -> graph
    python src/solve.py 900 12   # search: seconds per run, number of runs
    python src/bound.py 200 2400 # proof: seconds for cutting planes, then branch and bound
    python src/export_web.py     # layout and statistics for the page

`solve.py` and `bound.py` keep the best result so far, so running them again can only improve it.

## Rules used

- Source: Webster's Unabridged Dictionary (1913), Project Gutenberg eBook 29765.
- A word's definition is the first sentence of its first meaning that is not marked obsolete. If that
  uses the word itself, the next meaning that does not is used. Quotations and examples are left out.
- Where a spelling has several entries, the one with the most meanings counts.
- Word forms map to their base word unless they have their own entry.
- Words with no definition must be known from the start.
- `data/raw/wordnet_words.txt` (Princeton WordNet 3.0) is used only to tell scanning errors from real words.

## Third-party material

- `data/raw/pg29765.txt`: Project Gutenberg eBook 29765, with its licence at the end of the file.
- `data/raw/wordnet_words.txt`: word list from WordNet 3.0, licence in `data/raw/WORDNET_LICENSE.txt`.
- `web/fonts/`: Besley and Instrument Sans, SIL Open Font License, texts alongside the fonts.
