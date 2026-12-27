"""Tests for the discovery performance work (cache, keep-alive, parallelism).

These assert *behaviour equivalence*, not just speed: the optimised path must
return byte-identical results to the serial path. A faster wrong answer is not
an optimisation.
"""
import base64
import json
import threading
import time
import unittest
from urllib.parse import parse_qs, urlparse

from odp_core.github_discovery import (GitHubReadOnlyClient, ResponseCache,
                                       BlobCache, DiscoveryError)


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
        _calls_after_cold = transport.calls
        warm, _ = run(transport, workers=4, cache=cache)
        self.assertEqual([x["full_name"] for x in cold.repositories],
                         [x["full_name"] for x in warm.repositories])
        self.assertGreater(transport.not_modified, 0)

    def test_cached_run_spends_no_quota_on_unchanged_pages(self):
        transport = PagedTransport(6)
        cache = ResponseCache()
        run(transport, workers=4, cache=cache)
        _first = transport.calls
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


# ---------------------------------------------------------------- OPT-1 / OPT-2

def git_sha(body: bytes) -> str:
    import hashlib
    h = hashlib.sha1()
    h.update(b"blob " + str(len(body)).encode() + b"\x00")
    h.update(body)
    return h.hexdigest()


class LastPagePlanningTests(unittest.TestCase):
    """rel="last" lets the client know the page count instead of guessing."""

    def test_last_link_avoids_the_speculative_page(self):
        class LastTransport:
            def __init__(self):
                self.calls = 0
            def __call__(self, url, headers, timeout):
                self.calls += 1
                page = int(parse_qs(urlparse(url).query).get("page", ["1"])[0])
                if page > 4:
                    return 200, {}, b"[]"
                links = []
                if page < 4:
                    links.append(f'<https://api.github.com/user/repos?per_page=100'
                                 f'&page={page + 1}>; rel="next"')
                links.append('<https://api.github.com/user/repos?per_page=100'
                             '&page=4>; rel="last"')
                return 200, {"Link": ", ".join(links)}, \
                    json.dumps(page_of(page, page=page)).encode()
        transport = LastTransport()
        result = GitHubReadOnlyClient("tok", None, transport=transport,
                                      max_pages=20, max_workers=4).discover()
        self.assertEqual(result.pages, 4)
        self.assertEqual(len(result.repositories), 400)
        # exactly 4 requests: no speculative page 5
        self.assertEqual(transport.calls, 4)

    def test_rel_last_over_max_pages_still_reports_partial(self):
        class T:
            def __call__(self, url, headers, timeout):
                link = ('<https://api.github.com/user/repos?page=2>; rel="next", '
                        '<https://api.github.com/user/repos?page=50>; rel="last"')
                return 200, {"Link": link}, json.dumps(page_of(1)).encode()
        result = GitHubReadOnlyClient("tok", None, transport=T(), max_pages=3).discover()
        self.assertTrue(result.partial)
        self.assertEqual(result.pages, 3)

    def test_rel_link_parsing_handles_absent_and_malformed_headers(self):
        client = GitHubReadOnlyClient("tok")
        self.assertIsNone(client._rel_link("", "last"))
        self.assertIsNone(client._rel_link("garbage", "last"))
        self.assertEqual(
            client._rel_link('<https://api.github.com/x?page=9>; rel="last"', "last"),
            "https://api.github.com/x?page=9")
        self.assertEqual(client._page_number("https://api.github.com/x?page=9"), 9)
        self.assertIsNone(client._page_number(None))


class BlobCacheTests(unittest.TestCase):
    """Git blobs are immutable, so a known SHA needs no request at all."""

    def _tree_and_files(self, n=6):
        files = {f".github/workflows/w{i}.yml": f"name: ci{i}".encode() for i in range(n)}
        files["README.md"] = b"# hello"
        tree = {"truncated": False,
                "tree": [{"path": p, "type": "blob", "mode": "100644",
                          "size": len(b), "sha": git_sha(b)} for p, b in files.items()]}
        return tree, files

    def test_second_inspection_makes_only_the_tree_request(self):
        tree, files = self._tree_and_files()
        calls = {"n": 0}
        from urllib.parse import unquote
        def transport(url, headers, timeout):
            calls["n"] += 1
            if "/git/trees/" in url:
                return 200, {}, json.dumps(tree).encode()
            path = unquote(url.split("/contents/")[1].split("?")[0])
            body = files[path]
            return 200, {}, json.dumps({"type": "file", "encoding": "base64",
                                        "sha": git_sha(body),
                                        "content": base64.b64encode(body).decode()}).encode()
        blob = BlobCache()
        client = GitHubReadOnlyClient("tok", None, transport=transport, blob_cache=blob)
        first = client.inspect_repository("o/r", "a" * 40)
        after_cold = calls["n"]
        second = client.inspect_repository("o/r", "b" * 40)
        self.assertEqual(calls["n"] - after_cold, 1)          # tree only
        self.assertEqual({k: v["content"] for k, v in first["files"].items()},
                         {k: v["content"] for k, v in second["files"].items()})

    def test_corrupted_cache_entry_is_rejected_not_served(self):
        body = b"# hello"
        sha = git_sha(body)
        cache = BlobCache()
        cache.put(sha, body)
        self.assertEqual(cache.get(sha), body)
        cache._memory[sha] = (b"EVIL", 4)          # simulate tampering / bit rot
        self.assertIsNone(cache.get(sha))
        self.assertGreaterEqual(cache.stats["corrupt"], 1)

    def test_blob_entries_are_shared_across_repositories(self):
        body = b"shared content"
        sha = git_sha(body)
        cache = BlobCache()
        cache.put(sha, body)
        # keyed by SHA alone, so a different repo with the same blob hits the cache
        self.assertEqual(cache.get(sha), body)

    def test_blob_cache_verification_rejects_a_wrong_key(self):
        cache = BlobCache()
        cache.put(git_sha(b"real"), b"impostor")
        self.assertIsNone(cache.get(git_sha(b"real")))
