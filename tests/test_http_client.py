import base64
import gzip
import io
import unittest
import urllib.error
import zlib
from unittest import mock

from medlookup_monitor.http_client import MIN_PAUSE_SECONDS, HttpClient, UnpackError, describe, unpack
from tests.fakes import rules


class FakeResp:
    def __init__(self, status, body=b"{}", headers=None, url="https://a.test/"):
        self.status, self._body, self.headers, self._url = status, body, _Headers(headers or {}), url

    def geturl(self):
        return self._url

    def read(self, n=-1):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Headers(dict):
    def items(self):
        return list(super().items())


class Opener:
    def __init__(self, answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request, timeout):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def http_error(code, headers=None, body=b""):
    return urllib.error.HTTPError("https://x.test/", code, "err", _Headers(headers or {}), io.BytesIO(body))


class Client(unittest.TestCase):
    def make(self, answers):
        self.slept, self.now = [], [100.0]
        self.opener = Opener(answers)
        return HttpClient(rules(), opener=self.opener, sleep=self.slept.append, clock=lambda: self.now[0])

    def test_json_suite_headers_and_login_header(self):
        client = self.make([FakeResp(200, b'{"a": 1}')])
        resp = client.get_json("https://site.test/wp-json/x", login=("bill", "abcd efgh"))
        self.assertTrue(resp.ok)
        self.assertEqual(resp.data, {"a": 1})
        req = self.opener.requests[0]
        self.assertEqual(req.get_header("X-test-headers"), "from-the-suite")
        self.assertEqual(req.get_header("Authorization"),
                         "Basic " + base64.b64encode(b"bill:abcd efgh").decode())

    def test_pause_between_requests_to_one_host(self):
        client = self.make([FakeResp(200), FakeResp(200), FakeResp(200)])
        client.get_json("https://a.test/1")
        self.now[0] += 0.5
        client.get_json("https://a.test/2")
        client.get_json("https://b.test/1")          # another host: no wait
        self.assertEqual(self.slept, [MIN_PAUSE_SECONDS - 0.5])

    def test_429_waits_and_retries_once(self):
        client = self.make([http_error(429, {"Retry-After": "7"}), FakeResp(200, b"[]")])
        resp = client.get_json("https://a.test/")
        self.assertEqual(resp.status, 200)
        self.assertIn(7.0, self.slept)

    def test_block_is_reported_not_hidden(self):
        client = self.make([http_error(403, body=b"Access denied")])
        resp = client.get_json("https://a.test/")
        self.assertEqual(resp.blocked, "HTTP 403")
        self.assertFalse(resp.ok)

    def test_unreachable_and_not_json(self):
        client = self.make([urllib.error.URLError("no route"), FakeResp(200, b"<html>")])
        self.assertEqual(client.get_json("https://a.test/").status, 0)
        resp = client.get_json("https://b.test/")
        self.assertFalse(resp.ok)
        self.assertIn("JSON", resp.error)


    def test_a_page_instead_of_json_is_described(self):
        page = (b"<html><head><title>Just a moment&hellip;</title><style>p{}</style></head>"
                b"<body><script>x()</script><p>Checking your   browser</p></body></html>")
        client = self.make([FakeResp(200, page, {"Content-Type": "text/html; charset=UTF-8"},
                                     url="https://a.test/wp-login.php")])
        resp = client.get_json("https://a.test/wp-json/x")
        self.assertFalse(resp.ok)
        self.assertEqual(resp.content_type, "text/html; charset=UTF-8")
        self.assertEqual(resp.final_url, "https://a.test/wp-login.php")
        self.assertEqual(resp.preview, 'page titled "Just a moment…": Just a moment… Checking your browser')

    def test_compressed_answers_are_unpacked(self):
        payload = b'{"drugs": [1, 2, 3]}'
        packer = zlib.compressobj(wbits=-zlib.MAX_WBITS)
        raw_deflate = packer.compress(payload) + packer.flush()
        client = self.make([
            FakeResp(200, gzip.compress(payload), {"Content-Encoding": "gzip"}),
            FakeResp(200, zlib.compress(payload), {"Content-Encoding": "deflate"}),
            FakeResp(200, raw_deflate, {"Content-Encoding": "Deflate"}),
        ])
        for host in ("a", "b", "c"):
            with self.subTest(host=host):
                self.assertEqual(client.get_json(f"https://{host}.test/").data, {"drugs": [1, 2, 3]})

    def test_block_detection_reads_the_unpacked_page(self):
        seen = []
        client = self.make([FakeResp(200, gzip.compress(b"<title>Attention Required</title>"),
                                     {"Content-Encoding": "gzip"})])
        client.rules.is_blocked = lambda status, headers, body: seen.append(body) or None
        client.get_json("https://a.test/")
        self.assertEqual(seen, [b"<title>Attention Required</title>"])

    def test_unknown_or_broken_compression_is_an_error_not_garbage(self):
        client = self.make([FakeResp(200, b"\x8b\x00junk", {"Content-Encoding": "br"}),
                            FakeResp(200, b"not gzip at all", {"Content-Encoding": "gzip"})])
        first = client.get_json("https://a.test/")
        self.assertIn("compressed as 'br'", first.error)
        self.assertIn("couldn't unpack", client.get_json("https://b.test/").error)

    def test_unpacking_stops_at_the_size_limit(self):
        with mock.patch("medlookup_monitor.http_client.MAX_BODY", 1000):
            with self.assertRaises(UnpackError):
                unpack(gzip.compress(b"x" * 5000), "gzip")

    def test_binary_answer_is_not_printed(self):
        self.assertTrue(describe(bytes(range(256)) * 4).startswith("unreadable data (1,024 bytes)"))

    def test_json_after_a_byte_order_mark(self):
        client = self.make([FakeResp(200, "\ufeff{\"a\": 1}".encode())])
        self.assertEqual(client.get_json("https://a.test/").data, {"a": 1})


if __name__ == "__main__":
    unittest.main()
