"""HTTPS transport and redirect boundaries for GOG API calls and downloads."""
from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request


def require_https(url: str) -> str:
    try:
        parsed = urllib.parse.urlsplit(url)
        valid = (parsed.scheme == "https" and bool(parsed.hostname)
                 and parsed.username is None and parsed.password is None)
        port = parsed.port
        if not valid or (port is not None and not 0 < port <= 65535):
            raise ValueError
    except ValueError:
        # Signed URLs and OAuth parameters must not appear in UI error messages.
        raise ValueError("A valid HTTPS URL without embedded credentials is required.") from None
    return url


def is_gog_url(url: str) -> bool:
    require_https(url)
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    return parsed.port in (None, 443) and any(
        host == domain or host.endswith("." + domain)
        for domain in ("gog.com", "gog-statics.com")
    )


def gog_headers(url: str, token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token and is_gog_url(url) else {}


def _origin(url: str) -> tuple[str, str, int]:
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme, parsed.hostname or "", parsed.port or 443


class HttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require_https(newurl)
        crossing_origin = _origin(req.full_url) != _origin(newurl)
        sensitive_query = {"access_token", "refresh_token", "client_secret", "code"}
        query_keys = set(urllib.parse.parse_qs(urllib.parse.urlsplit(req.full_url).query))
        if crossing_origin and (req.data is not None or query_keys & sensitive_query):
            raise urllib.error.URLError("Refusing to redirect private request data to another origin.")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and crossing_origin:
            for name in tuple(redirected.headers):
                if name.lower() in {"authorization", "cookie", "cookie2", "proxy-authorization"}:
                    redirected.remove_header(name)
        return redirected


def open_https(request: urllib.request.Request | str, *, timeout: float = 30):
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    require_https(url)
    # A private opener leaves unrelated HTTP clients and test processes unchanged.
    return urllib.request.build_opener(HttpsRedirectHandler()).open(request, timeout=timeout)
