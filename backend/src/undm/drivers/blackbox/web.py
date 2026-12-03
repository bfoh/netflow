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
import hashlib
import http.client
import re
import ssl
import uuid
from dataclasses import dataclass
from html import unescape
from urllib.parse import unquote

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

    def request(self, method: str, path: str, body: bytes | None = None,
                content_type: str | None = None, timeout: float | None = None) -> WebAnswer:
        conn = self._connect(timeout or self.timeout)
        headers = {"Authorization": self._authorization, "Connection": "close"}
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
        text = raw.decode("iso-8859-1", "replace")
        if response.status == 401:
            raise WebError("its web page refused the login (HTTP 401): check the device's "
                           "login", sent=False)
        if response.status >= 400:
            raise WebError(f"its web page answered HTTP {response.status} to {method} {path}: "
                           f"{page_words(text)[:200]}", sent=body is not None)
        return WebAnswer(response.status, page_words(text) if "<" in text else text.strip())

    # -- what the switch's pages do ---------------------------------------------------------
    def upload_firmware(self, data: bytes, filename: str, timeout: float) -> WebAnswer:
        """'Software Upload': the page's own request, then the form (no coolstart)."""
        self.request("GET", "/config/firmware")
        body, ctype = multipart([], "firmware", filename, data, "application/octet-stream")
        return self.request("POST", "/config/firmware", body, ctype, timeout=timeout)

    def file_list(self) -> list[str]:
        """'Upload Configuration': the files the switch offers as a destination."""
        answer = self.request("GET", "/config/icfg_conf_get_file_list?op=upload")
        fields = answer.text.split("*")
        if fields[0] == "ERR_LOCK":
            raise WebError("its web page says another I/O operation is in progress; try again "
                           "later")
        if fields[0] != "OK":
            raise WebError(f"its web page could not list its files ({answer.text[:80]!r})")
        return [unquote(f) for f in fields[1:] if f]

    def upload_config(self, text: str, destination: str, filename: str,
                      timeout: float) -> WebAnswer:
        """'Upload Configuration' to ``destination``: replace, no syntax check (D-150)."""
        merge = syntax = "false"
        body, ctype = multipart([("file_name", destination), ("merge", merge),
                                 ("syntax_check", syntax)], "source_file", filename,
                                text.encode(), "text/plain")
        return self.request("POST", "/config/icfg_conf_upload", body, ctype, timeout=timeout)
