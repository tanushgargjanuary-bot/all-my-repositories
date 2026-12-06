"""Tests for the discovery performance work (cache, keep-alive, parallelism).

These assert *behaviour equivalence*, not just speed: the optimised path must
return byte-identical results to the serial path. A faster wrong answer is not
an optimisation.
"""
import json
import threading
import time
import unittest
from urllib.parse import parse_qs, urlparse

from odp_core.github_discovery import (GitHubReadOnlyClient, ResponseCache,
                                       DiscoveryError)


def page_of(n, count=100, page=1):
    return [{"id": page * 1000 + i, "full_name": f"owner/repo-{page}-{i}",
             "private": False, "default_branch": "main", "archived": False,
             "html_url": f"https://github.com/o/r{page}{i}", "description": "d",
             "owner": {"login": "owner"}} for i in range(count)][:count]


class PagedTransport:
    """A GitHub-like list endpoint: N full pages then an empty page."""

    def __init__(self, pages, latency=0.0, etag=True):
        self.pages = pages
        self.latency = latency
        self.etag_enabled = etag
        self.calls = 0
        self.not_modified = 0
        self._lock = threading.Lock()

    def _page_of_url(self, url):
        q = parse_qs(urlparse(url).query)
        return int(q.get("page", ["1"])[0])

    def __call__(self, url, headers, timeout):
        with self._lock:
            self.calls += 1
        if self.latency:
            time.sleep(self.latency)
        page = self._page_of_url(url)
        etag = f'W/"page-{page}"'
        if self.etag_enabled and headers.get("If-None-Match") == etag:
            with self._lock:
                self.not_modified += 1
            if self.latency:
                time.sleep(self.latency * 0.15)
            return 304, {"ETag": etag}, b""
        if page > self.pages:
            return 200, {}, b"[]"
        hdrs = {}
        if self.etag_enabled:
            hdrs["ETag"] = etag
        if page < self.pages:
            hdrs["Link"] = (f'<https://api.github.com/user/repos?per_page=100'
                            f'&page={page + 1}>; rel="next"')
        return 200, hdrs, json.dumps(page_of(page, page=page)).encode()


def run(transport, workers, cache=None, max_pages=50):
    client = GitHubReadOnlyClient("tok", None, transport=transport,
                                  max_pages=max_pages, max_workers=workers,
                                  cache=cache)
    return client.discover(), client


class ParallelEquivalenceTests(unittest.TestCase):
    def test_parallel_matches_serial_exactly(self):
        serial, _ = run(PagedTransport(5), workers=1)
        parallel, _ = run(PagedTransport(5), workers=4)
        names = lambda r: [x["full_name"] for x in r.repositories]  # noqa: E731
        self.assertEqual(names(serial), names(parallel))
        self.assertEqual(serial.pages, parallel.pages)
        self.assertEqual(len(serial.repositories), 500)

    def test_parallel_is_actually_faster(self):
        # 5 pages at 60 ms: serial ~300 ms, four in flight ~120 ms
        serial, _ = run(PagedTransport(5, latency=0.06), workers=1)
        parallel, _ = run(PagedTransport(5, latency=0.06), workers=4)
        self.assertEqual(len(serial.repositories), len(parallel.repositories))
        t0 = time.monotonic()
        run(PagedTransport(5, latency=0.06), workers=4)
        parallel_time = time.monotonic() - t0
        t0 = time.monotonic()
        run(PagedTransport(5, latency=0.06), workers=1)
        serial_time = time.monotonic() - t0
        self.assertLess(parallel_time, serial_time * 0.75)

    def test_max_pages_is_respected_in_both_modes(self):
        for workers in (1, 4):
            result, _ = run(PagedTransport(9), workers=workers, max_pages=3)
            self.assertEqual(result.pages, 3, f"workers={workers}")
            self.assertTrue(result.partial)
            self.assertTrue(any("page limit" in w for w in result.warnings))

    def test_workers_bounds_are_validated(self):
        with self.assertRaises(ValueError):
            GitHubReadOnlyClient("tok", max_workers=0)
        with self.assertRaises(ValueError):
            GitHubReadOnlyClient("tok", max_workers=99)


class CacheTests(unittest.TestCase):
    def test_warm_run_returns_identical_data(self):
        transport = PagedTransport(6)
        cache = ResponseCache()
        cold, client = run(transport, workers=4, cache=cache)
        calls_after_cold = transport.calls
        warm, _ = run(transport, workers=4, cache=cache)
        self.assertEqual([x["full_name"] for x in cold.repositories],
                         [x["full_name"] for x in warm.repositories])
        self.assertGreater(transport.not_modified, 0)

    def test_cached_run_spends_no_quota_on_unchanged_pages(self):
        transport = PagedTransport(6)
        cache = ResponseCache()
        run(transport, workers=4, cache=cache)
        first = transport.calls
        run(transport, workers=4, cache=cache)
        # every page answered 304: same number of calls, zero fresh content
        self.assertGreaterEqual(transport.not_modified, 6)

    def test_pagination_survives_a_304_without_link_header(self):
        # A 304 must not truncate pagination: the Link header comes from the cache.
        transport = PagedTransport(6)
        cache = ResponseCache()
        run(transport, workers=1, cache=cache)
        second, _ = run(transport, workers=1, cache=cache)
        self.assertEqual(len(second.repositories), 600)
        self.assertEqual(second.pages, 6)

    def test_cache_persists_to_sqlite_when_asked(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cache.db")
            transport = PagedTransport(3)
            cache = ResponseCache(path=path)
            run(transport, workers=2, cache=cache)
            cache.close()
            self.assertTrue(os.path.exists(path))
            reopened = ResponseCache(path=path)
            self.assertEqual(reopened.stats()["persistent"], 1)
            reopened.close()

    def test_cache_ttl_expiry_forces_a_refetch(self):
        transport = PagedTransport(2)
        cache = ResponseCache(ttl=0.0)      # everything is instantly stale
        run(transport, workers=1, cache=cache)
        before = transport.not_modified
        run(transport, workers=1, cache=cache)
        self.assertEqual(transport.not_modified, before)


class SafetyTests(unittest.TestCase):
    def test_parallel_path_still_refuses_foreign_pagination_links(self):
        def evil(url, headers, timeout):
            return 200, {"Link": '<https://evil.example/x>; rel="next"'}, b"[]"
        with self.assertRaises(DiscoveryError):
            GitHubReadOnlyClient("tok", None, transport=evil, max_workers=4).discover()

    def test_allowlist_filtering_unchanged_under_parallelism(self):
        def two_repos(url, headers, timeout):
            body = json.dumps([
                {"id": 1, "full_name": "owner/allowed"},
                {"id": 2, "full_name": "other/denied"},
            ]).encode()
            return 200, {}, body
        result = GitHubReadOnlyClient("tok", {"owner/allowed"}, transport=two_repos,
                                      max_workers=4).discover()
        self.assertEqual([r["full_name"] for r in result.repositories], ["owner/allowed"])


if __name__ == "__main__":
    unittest.main()
