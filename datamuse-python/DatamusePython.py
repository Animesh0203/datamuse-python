"""
datamuse_python/DatamusePython.py
A clean, type-safe Python wrapper for the Datamuse API,
with persistent HTTP connections and in-memory TTL caching.

Usage:
    from datamuse_python import Datamuse

    dm = Datamuse()
    dm.rhymes("cat")               # ["bat", "hat", "mat", ...]
    dm.adjectives_for("ocean")     # ["deep", "vast", "blue", ...]
    dm.sounds_like("knight")       # ["night", "nite", ...]

    # Cache info
    dm.cache_info()   # {"size": 3, "hits": 5, "misses": 3, "ttl_seconds": 300}
    dm.clear_cache()
"""

import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from typing import Optional


_BASE_URL = "https://api.datamuse.com"


# ---------------------------------------------------------------------------
# TTL Cache
# ---------------------------------------------------------------------------

class _CacheEntry:
    """A single cached result with an expiry timestamp."""
    __slots__ = ("value", "expires_at")

    def __init__(self, value: list, ttl: float) -> None:
        self.value = value
        self.expires_at = time.monotonic() + ttl

    @property
    def is_valid(self) -> bool:
        return time.monotonic() < self.expires_at


class _TTLCache:
    """
    A minimal in-memory TTL cache.

    - Keyed by (endpoint, sorted param tuples).
    - Entries expire after ``ttl`` seconds.
    - Tracks hits and misses for diagnostics.
    """

    def __init__(self, ttl: float) -> None:
        self.ttl = ttl
        self._store: dict[tuple, _CacheEntry] = {}
        self._hits = 0
        self._misses = 0

    def _make_key(self, endpoint: str, params: dict) -> tuple:
        # Sort params so {"a":1,"b":2} and {"b":2,"a":1} map to the same key
        return (endpoint, tuple(sorted(params.items())))

    def get(self, endpoint: str, params: dict) -> Optional[list]:
        key = self._make_key(endpoint, params)
        entry = self._store.get(key)
        if entry and entry.is_valid:
            self._hits += 1
            return entry.value
        # Expired or missing — evict if stale
        if entry:
            del self._store[key]
        self._misses += 1
        return None

    def set(self, endpoint: str, params: dict, value: list) -> None:
        key = self._make_key(endpoint, params)
        self._store[key] = _CacheEntry(value, self.ttl)

    def clear(self) -> None:
        self._store.clear()
        self._hits = 0
        self._misses = 0

    def info(self) -> dict:
        # Evict expired entries before reporting size
        now = time.monotonic()
        self._store = {k: v for k, v in self._store.items() if v.expires_at > now}
        return {
            "size": len(self._store),
            "hits": self._hits,
            "misses": self._misses,
            "ttl_seconds": self.ttl,
        }


# ---------------------------------------------------------------------------
# HTTP Session with persistent connections + retry logic
# ---------------------------------------------------------------------------

def _build_session(retries: int) -> requests.Session:
    """
    Create a requests.Session with:
    - HTTP keep-alive (reuses the TCP connection across calls)
    - Connection pooling (up to 10 connections to api.datamuse.com)
    - Automatic retry on transient failures (500, 502, 503, 504)
    """
    session = requests.Session()
    retry_policy = Retry(
        total=retries,
        backoff_factor=0.3,           # waits 0.3s, 0.6s, 1.2s between retries
        status_forcelist={500, 502, 503, 504},
        allowed_methods={"GET"},
        raise_on_status=False,
    )
    adapter = HTTPAdapter(
        max_retries=retry_policy,
        pool_connections=1,           # one connection pool for datamuse.com
        pool_maxsize=10,              # up to 10 parallel connections if needed
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


# ---------------------------------------------------------------------------
# Main client
# ---------------------------------------------------------------------------

class Datamuse:
    """
    A wrapper around the Datamuse word-finding API.

    Features
    --------
    - **Persistent connections**: a single ``requests.Session`` is reused
      across all calls, avoiding TCP handshake overhead on every request.
    - **TTL cache**: identical queries are served from memory for
      ``cache_ttl`` seconds (default 5 minutes), so repeated lookups
      never hit the network.
    - **Automatic retries**: transient server errors (5xx) are retried
      up to ``retries`` times with exponential back-off.

    Parameters
    ----------
    max_results : int
        Words returned per query (default 10, max 1000).
    timeout : float
        Per-request timeout in seconds (default 5.0).
    cache_ttl : float
        Seconds to keep a cached result (default 300 = 5 min).
        Pass ``0`` to disable caching entirely.
    retries : int
        How many times to retry on transient server errors (default 3).

    Examples
    --------
    Basic usage::

        dm = Datamuse()
        dm.rhymes("cat")           # network call → cached
        dm.rhymes("cat")           # served from cache, no network

    Context manager (ensures the session is closed cleanly)::

        with Datamuse() as dm:
            print(dm.synonyms("fast"))

    Check cache stats::

        dm.cache_info()
        # {"size": 4, "hits": 7, "misses": 4, "ttl_seconds": 300}
    """

    def __init__(
        self,
        max_results: int = 10,
        timeout: float = 5.0,
        cache_ttl: float = 300.0,
        retries: int = 3,
    ) -> None:
        if not 1 <= max_results <= 1000:
            raise ValueError("max_results must be between 1 and 1000")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if cache_ttl < 0:
            raise ValueError("cache_ttl must be 0 (disabled) or positive")

        self.max_results = max_results
        self.timeout = timeout
        self._cache: Optional[_TTLCache] = _TTLCache(cache_ttl) if cache_ttl > 0 else None
        self._session = _build_session(retries)

    # ------------------------------------------------------------------
    # Context manager — lets you use `with Datamuse() as dm:`
    # ------------------------------------------------------------------

    def __enter__(self) -> "Datamuse":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP session and release connections."""
        self._session.close()

    # ------------------------------------------------------------------
    # Cache controls
    # ------------------------------------------------------------------

    def cache_info(self) -> dict:
        """
        Return a snapshot of the cache state::

            {"size": 4, "hits": 7, "misses": 4, "ttl_seconds": 300}

        Returns ``{"enabled": False}`` when caching is disabled.
        """
        if self._cache is None:
            return {"enabled": False}
        return self._cache.info()

    def clear_cache(self) -> None:
        """Evict all cached results."""
        if self._cache:
            self._cache.clear()

    # ------------------------------------------------------------------
    # Internal fetch
    # ------------------------------------------------------------------

    def _fetch(
        self,
        endpoint: str,
        params: dict,
        with_scores: bool = False,
    ) -> list:
        """
        Core method: check cache → fetch if needed → cache result → return.

        The raw API data (list of dicts) is always cached. The
        ``with_scores`` flag only affects how results are formatted
        *after* the cache lookup, so the same cache entry can serve
        both plain-word and scored requests.
        """
        params = {**params, "max": self.max_results}

        # 1. Cache hit?
        if self._cache:
            cached = self._cache.get(endpoint, params)
            if cached is not None:
                return self._format(cached, with_scores)

        # 2. Network request (session keeps the connection alive)
        response = self._session.get(
            f"{_BASE_URL}{endpoint}",
            params=params,
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()

        # 3. Store raw data in cache
        if self._cache:
            self._cache.set(endpoint, params, data)

        return self._format(data, with_scores)

    @staticmethod
    def _format(data: list, with_scores: bool) -> list:
        if with_scores:
            return [{"word": item["word"], "score": item.get("score", 0)} for item in data]
        return [item["word"] for item in data]

    # ------------------------------------------------------------------
    # Rhyming
    # ------------------------------------------------------------------

    def rhymes(self, word: str, *, with_scores: bool = False) -> list:
        """
        Words that perfectly rhyme with ``word``.

        Example::

            dm.rhymes("moon")  # → ["june", "tune", "soon", ...]
        """
        return self._fetch("/words", {"rel_rhy": word}, with_scores=with_scores)

    def near_rhymes(self, word: str, *, with_scores: bool = False) -> list:
        """
        Words that approximately (near) rhyme with ``word``.

        Example::

            dm.near_rhymes("orange")  # → ["syringe", "porridge", ...]
        """
        return self._fetch("/words", {"rel_nry": word}, with_scores=with_scores)

    def rhymes_related_to(
        self,
        rhyme_word: str,
        meaning_word: str,
        *,
        with_scores: bool = False,
    ) -> list:
        """
        Words that rhyme with ``rhyme_word`` and are also related
        in meaning to ``meaning_word``.

        Example::

            dm.rhymes_related_to("day", "sun")  # → ["ray", "bay", "play", ...]
        """
        return self._fetch(
            "/words",
            {"rel_rhy": rhyme_word, "ml": meaning_word},
            with_scores=with_scores,
        )

    # ------------------------------------------------------------------
    # Sound & Spelling
    # ------------------------------------------------------------------

    def sounds_like(self, word: str, *, with_scores: bool = False) -> list:
        """
        Words that are pronounced similarly to ``word``.

        Example::

            dm.sounds_like("knit")  # → ["nit", "nite", "nittie", ...]
        """
        return self._fetch("/words", {"sl": word}, with_scores=with_scores)

    def spelled_like(self, word: str, *, with_scores: bool = False) -> list:
        """
        Words spelled similarly to ``word``.
        Supports wildcards: ``*`` (any letters) and ``?`` (one letter).

        Example::

            dm.spelled_like("c?t")   # → ["cat", "cut", "cot", "cit", ...]
            dm.spelled_like("b*ful") # → ["beautiful", "boastful", ...]
        """
        return self._fetch("/words", {"sp": word}, with_scores=with_scores)

    def matching_pattern(self, pattern: str, *, with_scores: bool = False) -> list:
        """
        Alias for ``spelled_like``.
        Use ``*`` for multiple letters and ``?`` for a single letter.

        Example::

            dm.matching_pattern("wh??e")  # → ["where", "whole", "while", ...]
        """
        return self.spelled_like(pattern, with_scores=with_scores)

    # ------------------------------------------------------------------
    # Meaning
    # ------------------------------------------------------------------

    def means_like(self, word: str, *, with_scores: bool = False) -> list:
        """
        Words with a meaning similar to ``word`` (synonyms and near-synonyms).

        Example::

            dm.means_like("happy")  # → ["joyful", "pleased", "content", ...]
        """
        return self._fetch("/words", {"ml": word}, with_scores=with_scores)

    def synonyms(self, word: str, *, with_scores: bool = False) -> list:
        """
        Synonyms of ``word``.

        Example::

            dm.synonyms("big")  # → ["large", "huge", "great", ...]
        """
        return self._fetch("/words", {"rel_syn": word}, with_scores=with_scores)

    def antonyms(self, word: str, *, with_scores: bool = False) -> list:
        """
        Antonyms (opposites) of ``word``.

        Example::

            dm.antonyms("hot")  # → ["cold", "cool", "chilly", ...]
        """
        return self._fetch("/words", {"rel_ant": word}, with_scores=with_scores)

    def more_specific(self, word: str, *, with_scores: bool = False) -> list:
        """
        More specific words (hyponyms) — things that are a kind of ``word``.

        Example::

            dm.more_specific("dog")  # → ["poodle", "husky", "beagle", ...]
        """
        return self._fetch("/words", {"rel_spc": word}, with_scores=with_scores)

    def more_general(self, word: str, *, with_scores: bool = False) -> list:
        """
        More general words (hypernyms) — the broader category ``word`` belongs to.

        Example::

            dm.more_general("poodle")  # → ["dog", "canine", "animal", ...]
        """
        return self._fetch("/words", {"rel_gen": word}, with_scores=with_scores)

    # ------------------------------------------------------------------
    # Adjectives & Nouns
    # ------------------------------------------------------------------

    def adjectives_for(
        self,
        noun: str,
        topic: Optional[str] = None,
        *,
        with_scores: bool = False,
    ) -> list:
        """
        Adjectives commonly used to describe ``noun``,
        optionally narrowed by a ``topic``.

        Example::

            dm.adjectives_for("ocean")             # → ["deep", "vast", "blue", ...]
            dm.adjectives_for("ocean", "weather")  # → ["stormy", "calm", ...]
        """
        params: dict = {"rel_jjb": noun}
        if topic:
            params["topics"] = topic
        return self._fetch("/words", params, with_scores=with_scores)

    def nouns_for(self, adjective: str, *, with_scores: bool = False) -> list:
        """
        Nouns commonly described by ``adjective``.

        Example::

            dm.nouns_for("dark")  # → ["night", "sky", "room", "forest", ...]
        """
        return self._fetch("/words", {"rel_jja": adjective}, with_scores=with_scores)

    # ------------------------------------------------------------------
    # Sentence context
    # ------------------------------------------------------------------

    def follows(
        self,
        word: str,
        starts_with: str = "",
        *,
        with_scores: bool = False,
    ) -> list:
        """
        Words that frequently follow ``word`` in a sentence,
        optionally filtered to those starting with ``starts_with``.

        Example::

            dm.follows("blue")        # → ["sky", "eyes", "jays", ...]
            dm.follows("blue", "sk")  # → ["sky", "skies", ...]
        """
        params: dict = {"lc": word}
        if starts_with:
            params["sp"] = f"{starts_with}*"
        return self._fetch("/words", params, with_scores=with_scores)

    def precedes(
        self,
        word: str,
        starts_with: str = "",
        *,
        with_scores: bool = False,
    ) -> list:
        """
        Words that frequently appear immediately before ``word`` in a sentence.

        Example::

            dm.precedes("moon")       # → ["full", "half", "new", ...]
            dm.precedes("moon", "h")  # → ["half", "honey", ...]
        """
        params: dict = {"rc": word}
        if starts_with:
            params["sp"] = f"{starts_with}*"
        return self._fetch("/words", params, with_scores=with_scores)

    # ------------------------------------------------------------------
    # Association
    # ------------------------------------------------------------------

    def associated_with(self, word: str, *, with_scores: bool = False) -> list:
        """
        Words triggered by mental association with ``word``.

        Example::

            dm.associated_with("music")  # → ["song", "band", "guitar", ...]
        """
        return self._fetch("/words", {"rel_trg": word}, with_scores=with_scores)

    # ------------------------------------------------------------------
    # Prefix / Suffix helpers
    # ------------------------------------------------------------------

    def with_prefix(
        self,
        base_word: str,
        prefix: str,
        *,
        with_scores: bool = False,
    ) -> list:
        """
        Words related in meaning to ``base_word`` that start with ``prefix``.

        Example::

            dm.with_prefix("walk", "str")  # → ["stride", "stroll", "strut", ...]
        """
        return self._fetch(
            "/words",
            {"ml": base_word, "sp": f"{prefix}*"},
            with_scores=with_scores,
        )

    def with_suffix(
        self,
        base_word: str,
        suffix: str,
        *,
        with_scores: bool = False,
    ) -> list:
        """
        Words related in meaning to ``base_word`` that end with ``suffix``.

        Example::

            dm.with_suffix("run", "ing")  # → ["sprinting", "jogging", ...]
        """
        return self._fetch(
            "/words",
            {"ml": base_word, "sp": f"*{suffix}"},
            with_scores=with_scores,
        )

    # ------------------------------------------------------------------
    # Autocomplete
    # ------------------------------------------------------------------

    def suggestions(self, partial: str, *, with_scores: bool = False) -> list:
        """
        Autocomplete suggestions for a partial word or phrase.

        Example::

            dm.suggestions("happ")  # → ["happy", "happiness", "happily", ...]
        """
        return self._fetch("/sug", {"s": partial}, with_scores=with_scores)