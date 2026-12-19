# datamuse-python

A clean, type-annotated Python wrapper for the [Datamuse API](https://www.datamuse.com/api/) — a free word-finding engine for rhymes, synonyms, associations, spelling patterns, and more.

Built with persistent HTTP connections and in-memory TTL caching, so repeated queries are fast and never hit the network twice.

---

## Installation

```bash
pip install datamuse-python
```

**Requirements:** Python 3.9+, `requests`

---

## Quick start

```python
from datamuse_python import Datamuse

dm = Datamuse()
dm.rhymes("cat")           # ["bat", "hat", "mat", ...]
dm.synonyms("fast")        # ["quick", "swift", "rapid", ...]
dm.adjectives_for("ocean") # ["deep", "vast", "blue", ...]
```

---

## Configuration

```python
dm = Datamuse(
    max_results = 10,    # words returned per query (1–1000, default 10)
    timeout     = 5.0,   # request timeout in seconds (default 5.0)
    cache_ttl   = 300,   # seconds to cache results (default 300 = 5 min); 0 to disable
    retries     = 3,     # retries on transient server errors (default 3)
)
```

### Context manager

Closes the HTTP session cleanly when you're done:

```python
with Datamuse() as dm:
    print(dm.rhymes("moon"))
```

---

## Method reference

### Rhyming

```python
dm.rhymes("moon")
# → ["june", "tune", "soon", "spoon", ...]

dm.near_rhymes("orange")
# → ["syringe", "porridge", ...]

dm.rhymes_related_to("day", "sun")
# Words that rhyme with "day" AND relate to "sun"
# → ["ray", "bay", "play", ...]
```

### Sound & Spelling

```python
dm.sounds_like("knight")
# → ["night", "nite", "nigh", ...]

dm.spelled_like("c?t")        # ? = exactly one letter
# → ["cat", "cut", "cot", ...]

dm.spelled_like("b*ful")      # * = any number of letters
# → ["beautiful", "boastful", ...]

dm.matching_pattern("wh??e")  # alias for spelled_like
# → ["where", "whole", "while", ...]
```

### Meaning

```python
dm.means_like("happy")
# → ["joyful", "pleased", "content", ...]

dm.synonyms("big")
# → ["large", "huge", "great", ...]

dm.antonyms("hot")
# → ["cold", "cool", "chilly", ...]

dm.more_specific("dog")       # hyponyms — kinds of "dog"
# → ["poodle", "husky", "beagle", ...]

dm.more_general("poodle")     # hypernyms — what "poodle" is a type of
# → ["dog", "canine", "animal", ...]
```

### Adjectives & Nouns

```python
dm.adjectives_for("ocean")
# → ["deep", "vast", "blue", "open", ...]

dm.adjectives_for("ocean", topic="weather")   # narrow by topic
# → ["stormy", "calm", "rough", ...]

dm.nouns_for("dark")
# → ["night", "sky", "room", "forest", ...]
```

### Sentence context

```python
dm.follows("blue")             # words that come after "blue"
# → ["sky", "eyes", "jays", ...]

dm.follows("blue", "sk")       # ...starting with "sk"
# → ["sky", "skies", ...]

dm.precedes("moon")            # words that come before "moon"
# → ["full", "half", "new", ...]

dm.precedes("moon", "h")       # ...starting with "h"
# → ["half", "honey", ...]
```

### Association

```python
dm.associated_with("music")
# → ["song", "band", "guitar", "concert", ...]
```

### Prefix & Suffix

```python
dm.with_prefix("walk", "str")
# Related to "walk", starting with "str"
# → ["stride", "stroll", "strut", ...]

dm.with_suffix("run", "ing")
# Related to "run", ending in "ing"
# → ["sprinting", "jogging", "dashing", ...]
```

### Autocomplete

```python
dm.suggestions("happ")
# → ["happy", "happiness", "happily", ...]
```

---

## Scores

Every method accepts `with_scores=True` to get relevance scores alongside words:

```python
dm.rhymes("cat", with_scores=True)
# → [{"word": "bat", "score": 300}, {"word": "hat", "score": 295}, ...]
```

Higher score = stronger match. Scores come directly from the Datamuse API.

---

## Caching

Results are cached in memory for `cache_ttl` seconds (default 5 minutes). Identical queries within that window never touch the network.

```python
dm.rhymes("cat")   # network call — result cached
dm.rhymes("cat")   # served from cache instantly
dm.rhymes("cat")   # still from cache

dm.cache_info()
# {"size": 1, "hits": 2, "misses": 1, "ttl_seconds": 300}

dm.clear_cache()   # evict all cached results
```

`with_scores=True` and the plain call share the same cache entry — fetched once, formatted differently.

To disable caching entirely:

```python
dm = Datamuse(cache_ttl=0)
dm.cache_info()  # {"enabled": False}
```

---

## Persistent connections

A single `requests.Session` is created when you instantiate `Datamuse` and reused for every call. This means:

- **No repeated TCP handshakes** — the connection to `api.datamuse.com` stays open between requests.
- **Connection pooling** — up to 10 parallel connections if you ever use threads.
- **Automatic retries** — transient server errors (500, 502, 503, 504) are retried up to 3 times with exponential back-off (0.3 s → 0.6 s → 1.2 s).

Call `dm.close()` or use the context manager to release connections when you're done.

---

## Changes from v1

| v1 | v2 |
|---|---|
| `BeautifulSoup` used to parse JSON (bug) | `r.json()` used correctly |
| New TCP connection on every call | Single persistent `Session` reused |
| No caching | TTL cache with `cache_info()` / `clear_cache()` |
| No retries | Automatic retry with back-off on 5xx errors |
| `rythming_word` / `getWordRythm` (typo) | `rhymes` |
| `getRhymingWords(base, rhyme)` | `rhymes_related_to(rhyme_word, meaning_word)` |
| `getWordsThatSoundSimilar` | `sounds_like` |
| `getWordSpelledSimilar` | `spelled_like` |
| `getNounsMatchingAdjective` | `nouns_for` |
| `getAdjectiveByRelation` | `adjectives_for` |
| `getWordWithDifferentPrefix` (name was swapped) | `with_suffix` (fixed) |
| `getWordWithDifferentSuffix` (name was swapped) | `with_prefix` (fixed) |
| `getWordTriggeredByAssociation` | `associated_with` |
| `getWordThatFollowWord` | `follows` |
| `getWordThatDescribesAdjective` (used invalid `rel_jib`) | Removed |
| `getWordSuggestions` | `suggestions` |
| `beautify_json` (unrelated utility) | Removed |
| — | `near_rhymes` (new) |
| — | `synonyms` / `antonyms` (new) |
| — | `more_specific` / `more_general` (new) |
| — | `precedes` (new) |
| — | `with_scores=True` on all methods (new) |

---

## License

MIT