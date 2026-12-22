"""Exercise real urllib redirect handling without contacting external services."""
from __future__ import annotations

import email.message
import io
import unittest
import urllib.error
import urllib.request
import urllib.response
from unittest import mock

from nebula_app.core.network import HttpsRedirectHandler, gog_headers, open_https, require_https


class FakeHttps(urllib.request.HTTPSHandler):
    def __init__(self, destination):
        super().__init__()
        self.destination = destination
        self.requests = []

    def https_open(self, request):
        self.requests.append(request)
        headers = email.message.Message()
        redirect = len(self.requests) == 1
        if redirect:
            headers["Location"] = self.destination
        response = urllib.response.addinfourl(io.BytesIO(b"" if redirect else b"installer"), headers,
                                             request.full_url, 302 if redirect else 200)
        response.msg = "Found" if redirect else "OK"
        return response


class TestHttpsTransport(unittest.TestCase):
    def open_redirect(self, destination, *, source="https://embed.gog.com/download", data=None):
        transport = FakeHttps(destination)
        opener = urllib.request.build_opener(transport, HttpsRedirectHandler())
        request = urllib.request.Request(source, data=data, headers={
            "Authorization": "Bearer test-only", "Cookie": "session=test-only",
            "Proxy-Authorization": "test-only", "Range": "bytes=3-", "User-Agent": "Nebula test",
        })
        return transport, lambda: opener.open(request, timeout=2)

    def test_cross_origin_redirect_drops_private_headers_and_keeps_range(self):
        transport, request = self.open_redirect("https://cdn.gog.com/game.bin?ticket=test")
        with request() as response:
            self.assertEqual(response.read(), b"installer")
        target = transport.requests[1]
        self.assertIsNone(target.get_header("Authorization"))
        self.assertIsNone(target.get_header("Cookie"))
        self.assertIsNone(target.get_header("Proxy-authorization"))
        self.assertEqual(target.get_header("Range"), "bytes=3-")

    def test_same_origin_redirect_keeps_authorization(self):
        transport, request = self.open_redirect("https://embed.gog.com:443/game.bin")
        with request():
            pass
        self.assertEqual(transport.requests[1].get_header("Authorization"), "Bearer test-only")

    def test_port_change_drops_authorization(self):
        transport, request = self.open_redirect("https://embed.gog.com:8443/game.bin")
        with request():
            pass
        self.assertIsNone(transport.requests[1].get_header("Authorization"))

    def test_redirect_downgrade_is_rejected_before_contact(self):
        for target in ("http://cdn.gog.com/game.bin", "file:///private", "https://name:secret@cdn.gog.com/file"):
            with self.subTest(target=target):
                transport, request = self.open_redirect(target)
                with self.assertRaises((ValueError, urllib.error.HTTPError)):
                    request()
                self.assertEqual(len(transport.requests), 1)

    def test_private_request_body_or_oauth_query_never_redirects_off_origin(self):
        for source, data in (("https://auth.gog.com/token?refresh_token=test-only", None),
                             ("https://auth.gog.com/token", b"refresh_token=test-only")):
            transport, request = self.open_redirect("https://other.example/", source=source, data=data)
            with self.assertRaises(urllib.error.URLError):
                request()
            self.assertEqual(len(transport.requests), 1)

    def test_initial_url_requires_https_without_leaking_query(self):
        for url in ("http://gog.com/?refresh_token=test-only", "file:///private", "https://u:test-only@gog.com/",
                    "https://gog.com:wrong/file", "https:///file"):
            with self.subTest(url=url), mock.patch("urllib.request.build_opener") as build:
                with self.assertRaises(ValueError) as error:
                    open_https(url)
                self.assertNotIn("test-only", str(error.exception))
                build.assert_not_called()

    def test_gog_credentials_are_scoped_to_expected_https_hosts(self):
        for url in ("https://gog.com/file", "https://embed.gog.com/file", "https://cdn.gog-statics.com/file"):
            self.assertEqual(gog_headers(url, "test-only"), {"Authorization": "Bearer test-only"})
        for url in ("https://gog.com.other.example/file", "https://other-gog.com/file",
                    "https://other.example/file", "https://gog.com:8443/file"):
            self.assertEqual(gog_headers(url, "test-only"), {})

