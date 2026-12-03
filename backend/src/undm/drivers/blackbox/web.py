"""The LIG1014A's own web page, used to send it a file from this PC (D-150).

At its network address the switch cannot fetch a file from this PC (TFTP through the BFW is
blocked, bench 2026-12-02/03), but this PC can reach its web page, as a person's upload there
showed. What is sent here is exactly what the switch's own pages send, read from their source
on the bench (2026-12-03, REFERENCE_ANALYSIS Q-72):

- Login: HTTP Basic (the browser's own pop-up; ``Authorization: Basic …``).
- Firmware (``upload.htm``, "Software Upload"): the page first asks ``GET /config/firmware``;
  its form posts ``multipart/form-data`` to ``/config/firmware`` with the file in the field
  ``firmware``. Its box "Force Cool Restart" (``coolstart``) is left unticked, the page's
  default, so no such field is sent. The switch then writes the image and restarts by itself.
- Every request of its pages (``lib/ajax.js`` ``loadXMLDoc``) is a GET with
  ``If-Modified-Since: 0``; the browser follows redirects by itself and sends back what the
  switch set as cookies; the answer header ``X-ReadOnly`` "null" means too few rights, "true"
  read only (D-151, after a first run was answered 302 on the bench).
- Configuration (``icfg_conf_upload.htm``, "Upload Configuration"): the page first asks
  ``GET /config/icfg_conf_get_file_list?op=upload``, answered ``OK*<file>*<file>*…*`` (names
  escaped), ``ERR_LOCK`` (another I/O operation is in progress) or ``ERR``; its form posts
  ``multipart/form-data`` to ``/config/icfg_conf_upload`` with ``file_name`` (the destination),
  ``merge`` and ``syntax_check`` ("false" unless the destination is running-config) and the
  file in ``source_file``.

The web page is HTTPS with a certificate the browser does not trust, and the switch's clock is
not set (it reads 2017), so the certificate cannot be checked by its chain or dates. UNDM pins
it instead: the SHA-256 of the certificate seen first is kept for the device; a different one
is refused **before** the login is sent (a person can make UNDM forget it, e.g. after the unit
was replaced). The login is sent only over that checked connection and never written to a log,
an event or the audit.
"""

from __future__ import annotations

import base64
import contextlib
import gzip
import hashlib
import http.client
import re
import ssl
import uuid
from dataclasses import dataclass
from html import unescape
from urllib.parse import unquote, urljoin, urlsplit

from undm.drivers.base import Credentials


class WebError(Exception):
    """The web page did not take the request. ``sent`` says whether the file left this PC."""

    def __init__(self, message: str, *, sent: bool = False) -> None:
        super().__init__(message)
        self.sent = sent


@dataclass(frozen=True)
class WebAnswer:
    status: int
    text: str  # the page's words, tags removed, at most 600 characters
    hops: tuple[str, ...] = ()  # redirects followed on this switch, e.g. "302 → /x"
    cookies: tuple[str, ...] = ()  # names of the cookies it set (values never shown)


_PAGE_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
CONFIG_PAGE, FIRMWARE_PAGE = "/icfg_conf_upload.htm", "/upload.htm"


def readable(text: str, limit: int = 120) -> str:
    """At most ``limit`` characters a person can read: page words, or a note that the answer
    was binary (never the bytes themselves)."""
    words = page_words(text) if "<" in text else " ".join(text.split())
    odd = sum(1 for c in words if not c.isprintable())
    if words and odd > len(words) // 10:
        return f"(an unreadable answer of {len(text)} bytes)"
    return words[:limit]


def _title(text: str) -> str:
    m = re.search(r"(?is)<title>(.*?)</title>", text)
    return " ".join(unescape(m.group(1)).split())[:80] if m else ""


def page_words(html: str) -> str:
    """The words of an answer page, for a person to read."""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<!--.*?-->", " ", text)
    text = unescape(re.sub(r"<[^>]+>", " ", text))
    return " ".join(text.split())[:600]


def multipart(fields: list[tuple[str, str]], file_field: str, filename: str, data: bytes,
              content_type: str) -> tuple[bytes, str]:
    """A multipart/form-data body as a browser sends the form: its fields in order, then the
    file."""
    boundary = f"----UNDMFormBoundary{uuid.uuid4().hex}"
    out = bytearray()
    for name, value in fields:
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
                f"{value}\r\n").encode()
    out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; "
            f"filename=\"{filename}\"\r\nContent-Type: {content_type}\r\n\r\n").encode()
    out += data + f"\r\n--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


class LigWebClient:
    """One device's web page: pinned certificate, Basic login."""

    def __init__(self, address: str, credentials: Credentials | None, *, port: int = 443,
                 pin: str | None = None, timeout: float = 60.0) -> None:
        if credentials is None:
            raise WebError("No login is chosen for the device: its web page needs one.")
        self.address, self.port, self.timeout = address, port, timeout
        self.pin = pin  # expected SHA-256 of the certificate (hex), None on first use
        self.seen: str | None = None  # the certificate's SHA-256 this time
        self._cookies: dict[str, str] = {}  # set by the switch, sent back (values never shown)
        token = base64.b64encode(f"{credentials.username}:{credentials.password}".encode())
        self._authorization = "Basic " + token.decode()

    def _connect(self, timeout: float) -> http.client.HTTPSConnection:
        context = ssl.create_default_context()
        # Self-signed, and the switch's clock is not set: the pin below is the check.
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        conn = http.client.HTTPSConnection(self.address, self.port, timeout=timeout,
                                           context=context)
        try:
            conn.connect()
        except OSError as e:
            raise WebError(f"its web page did not answer at {self.address}:{self.port} "
                           f"({type(e).__name__})") from e
        sock = conn.sock
        der = sock.getpeercert(binary_form=True) if isinstance(sock, ssl.SSLSocket) else None
        if not der:
            conn.close()
            raise WebError("its web page showed no certificate")
        self.seen = hashlib.sha256(der).hexdigest()
        if self.pin and self.seen != self.pin:
            conn.close()
            raise WebError(
                f"its web certificate is not the one UNDM saw before ({self.pin[:16]}…, now "
                f"{self.seen[:16]}…): UNDM did not send the login. If the unit was replaced or "
                "its certificate renewed, use Forget its web certificate on its device menu.")
        return conn

    def _url(self, path: str = "") -> str:
        port = "" if self.port == 443 else f":{self.port}"
        return f"https://{self.address}{port}{path}"

    def _once(self, method: str, path: str, body: bytes | None, content_type: str | None,
              timeout: float, page: str | None) -> tuple[int, http.client.HTTPMessage, str]:
        """One request on a checked connection, with what a browser sends along on the page
        it belongs to (D-151, D-152)."""
        conn = self._connect(timeout)
        headers = {"Authorization": self._authorization, "Connection": "close",
                   "Accept-Encoding": "gzip"}
        loading_page = method == "GET" and (path == "/" or path.split("?")[0].endswith(".htm"))
        headers["Accept"] = _PAGE_ACCEPT if loading_page or method == "POST" else "*/*"
        if method == "GET":
            headers["If-Modified-Since"] = "0"  # as its pages' lib/ajax.js loadXMLDoc sends
        if page:  # the page the request belongs to, as a browser names it on the same switch
            headers["Referer"] = self._url(page)
        if method == "POST":
            headers["Origin"] = self._url()
        if self._cookies:  # as a browser sends back what the switch set
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self._cookies.items())
        if content_type:
            headers["Content-Type"] = content_type
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            raw = response.read()
        except (OSError, http.client.HTTPException) as e:
            raise WebError(f"its web page stopped answering during {method} {path} "
                           f"({type(e).__name__})", sent=body is not None) from e
        finally:
            conn.close()
        for value in response.msg.get_all("Set-Cookie") or []:
            name, _, rest = value.split(";", 1)[0].partition("=")
            if name.strip():
                self._cookies[name.strip()] = rest.strip()
        # It compresses its answers (Content-Encoding: gzip, bench 2026-12-03), even unasked.
        if (response.msg.get("Content-Encoding") or "").lower() == "gzip" \
                or raw[:2] == b"\x1f\x8b":
            # Not gzip after all: kept as it is (readable() hides binary).
            with contextlib.suppress(OSError, EOFError):
                raw = gzip.decompress(raw)
        return response.status, response.msg, raw.decode("iso-8859-1", "replace")

    def _same_switch(self, current: str, location: str) -> str | None:
        """The path a redirect asks for, if it stays on this switch over HTTPS; else None."""
        base = f"https://{self.address}:{self.port}{current}"
        target = urlsplit(urljoin(base, location))
        if target.scheme != "https" or target.hostname != self.address \
                or (target.port or 443) != self.port:
            return None
        return (target.path or "/") + (f"?{target.query}" if target.query else "")

    def request(self, method: str, path: str, body: bytes | None = None,
                content_type: str | None = None, timeout: float | None = None, *,
                page: str | None = None, data: bool = False) -> WebAnswer:
        """A request as a browser makes it on ``page``: redirects followed on this switch only
        (at most 3; after a form POST, 302/303 become one GET), cookies kept, ``X-ReadOnly``
        read. ``data``: the request expects data, so landing on the start page is a refusal."""
        wait = timeout or self.timeout
        posted = method == "POST"
        asked = path
        hops: list[str] = []
        status, msg, text = self._once(method, path, body, content_type, wait, page)
        while status in (301, 302, 303, 307, 308):
            location = msg.get("Location") or ""
            if method == "POST" and status in (307, 308):
                raise WebError(f"its web page answered {status} → {location or '?'} to the "
                               "upload; UNDM does not send it again", sent=True)
            target = self._same_switch(path, location) if location else None
            if target is None:
                raise WebError(f"its web page answered {status} → {location or '(nowhere)'}: "
                               "not this switch over HTTPS, so UNDM does not follow it or send "
                               "the login there", sent=posted)
            if len(hops) >= 3:
                raise WebError(f"its web page keeps redirecting ({'; '.join(hops)})", sent=posted)
            hops.append(f"{status} → {target}")
            method, path, body, content_type = "GET", target, None, None
            status, msg, text = self._once(method, path, body, content_type, wait, page)
        via = f" (after {'; '.join(hops)})" if hops else ""
        if data and hops and path == "/":
            title = _title(text)
            raise WebError(f"the switch sent UNDM to its start page ({'; '.join(hops)}"
                           f"{', titled ' + repr(title) if title else ''}) instead of {asked}",
                           sent=posted)
        if status == 401:
            raise WebError(f"its web page refused the login (HTTP 401){via}: check the "
                           "device's login", sent=posted and bool(hops))
        if status >= 400:
            raise WebError(f"its web page answered HTTP {status} to {method} {path}{via}: "
                           f"{readable(text, 200)}", sent=posted)
        # Its pages' lib/ajax.js: "null" → insuf_priv_lvl.htm, "true" → read only.
        readonly = msg.get("X-ReadOnly")
        if readonly == "null":
            raise WebError("its web page says this login has too few rights (X-ReadOnly: "
                           "null)", sent=posted)
        if readonly == "true":
            raise WebError("its web page says this login may only read (X-ReadOnly: true)",
                           sent=posted)
        words = readable(text, 600)
        return WebAnswer(status, words, tuple(hops), tuple(sorted(self._cookies)))

    # -- what the switch's pages do ---------------------------------------------------------
    def upload_firmware(self, data: bytes, filename: str, timeout: float) -> WebAnswer:
        """'Software Upload' as a browser goes through it (D-152): the page, its own request,
        then the form (no coolstart)."""
        self.request("GET", FIRMWARE_PAGE)
        self.request("GET", "/config/firmware", page=FIRMWARE_PAGE)
        body, ctype = multipart([], "firmware", filename, data, "application/octet-stream")
        return self.request("POST", "/config/firmware", body, ctype, timeout=timeout,
                            page=FIRMWARE_PAGE)

    def file_list(self) -> list[str]:
        """'Upload Configuration': the page, then the files its script asks for (D-152)."""
        self.request("GET", CONFIG_PAGE)
        answer = self.request("GET", "/config/icfg_conf_get_file_list?op=upload",
                              page=CONFIG_PAGE, data=True)
        fields = answer.text.split("*")
        if fields[0] == "ERR_LOCK":
            raise WebError("its web page says another I/O operation is in progress; try again "
                           "later")
        if fields[0] != "OK":
            via = f" after {'; '.join(answer.hops)}" if answer.hops else ""
            raise WebError(f"its web page did not list its files (HTTP {answer.status}{via}: "
                           f"{answer.text[:120]})")
        return [unquote(f) for f in fields[1:] if f]

    def upload_config(self, text: str, destination: str, filename: str,
                      timeout: float) -> WebAnswer:
        """'Upload Configuration' to ``destination``: replace, no syntax check (D-150)."""
        merge = syntax = "false"
        body, ctype = multipart([("file_name", destination), ("merge", merge),
                                 ("syntax_check", syntax)], "source_file", filename,
                                text.encode(), "text/plain")
        return self.request("POST", "/config/icfg_conf_upload", body, ctype, timeout=timeout,
                            page=CONFIG_PAGE)
