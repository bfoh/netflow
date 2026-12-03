"""A SYNTHETIC LIG1014A web page for tests (D-150): HTTPS on loopback with a certificate made
here, HTTP Basic login, and the two upload forms as the switch's pages post them (Q-72). It
records what it was sent and drives a FakeLig1014A, so the switch restarts after a firmware
upload as the real one does. Its answer pages are invented: the real wording is not known."""

from __future__ import annotations

import base64
import datetime
import email.parser
import email.policy
import gzip
import hashlib
import http.server
import ssl
import threading
from dataclasses import dataclass, field
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def self_signed(directory: Path) -> tuple[Path, Path, str]:
    """A certificate and key for 127.0.0.1, and the certificate's SHA-256 (hex)."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "abc-switch")])
    now = datetime.datetime(2017, 1, 1, tzinfo=datetime.UTC)  # its clock is not set
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=3650))
            .sign(key, hashes.SHA256()))
    cert_path, key_path = directory / "web.crt", directory / "web.key"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    der = cert.public_bytes(serialization.Encoding.DER)
    return cert_path, key_path, hashlib.sha256(der).hexdigest()


SESSION = ("seid=101; Path=/", "sesslid=202; Path=/")  # synthetic values
# SYNTHETIC, written for these tests in the form the bench switch's start page uses (Q-72).
SCRIPT = ("<script type=\"text/javascript\">\nif (!document.cookie.match(/seid=[^;]+/)) {\n"
          "document.cookie = \"seid=\" + Math.floor(Math.random() * {N} + 1);\n}\n"
          "if (!document.cookie.match(/sesslid=[^;]+/)) {\n"
          "var loc = String(window.parent.document.location);\n"
          "if (loc.indexOf(\"https://\") != -1) {\n"
          "document.cookie = \"sesslid=\" + Math.floor(Math.random() * {N} + 1);\n}\n}\n</script>")


@dataclass
class Received:
    method: str
    path: str
    authorized: bool
    fields: dict[str, bytes] = field(default_factory=dict)
    filenames: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class FakeLigWeb:
    switch: object  # FakeLig1014A
    username: str
    password: str
    directory: Path
    host: str = "127.0.0.1"
    file_list: str = "OK*startup-config*running-config*"
    config_answer: str = "<html><body><h1>Upload Configuration</h1><p>Done</p></body></html>"
    firmware_answer: str = ("<html><body><h1>Firmware update in progress</h1><p>The uploaded "
                            "firmware image is being transferred to flash.</p></body></html>")
    received: list[Received] = field(default_factory=list)
    fingerprint: str = ""
    # Behaviours for D-151 (SYNTHETIC; what the bench switch does is not fully known):
    require_ims: bool = False  # a GET without "If-Modified-Since: 0" is sent 302 → /
    list_redirect: str | None = None  # the file list is sent 302 there; that path sets a
    #                                   cookie and answers the list only with that cookie
    elsewhere: str | None = None  # the file list is sent 302 to this absolute URL
    x_readonly: str | None = None  # sent as X-ReadOnly on every GET answer
    post_redirect: str | None = None  # the configuration upload is answered 303 there
    # D-152 (SYNTHETIC): every answer gzip-compressed (as the bench switch sends top.css);
    # the list sent 302 → / unless its page was loaded first and named in Referer; or always.
    gzip_all: bool = False
    require_page: bool = False
    list_to_root: bool = False
    pages_loaded: set[str] = field(default_factory=set)
    # D-153 (SYNTHETIC; where the bench switch's session cookies come from is not known, Q-72):
    # "start": its start page sets seid and sesslid; "redirect": the 302 → / of a request
    # without them sets them. Either way /config/... without both is sent 302 → /.
    # D-154 "script": its start page's script makes them (as the bench switch's does); the
    # switch sets none, and the first values it sees must come back on every later request.
    session_cookies: str | None = None
    script_bound: str = "1000000000"  # the N of the synthetic script
    session_seen: dict[str, str] = field(default_factory=dict)
    start_html: str = ('<html><head><title>LIG1014A Industrial Managed Ethernet Switch</title>'
                       '</head><frameset rows="80,*"><frame src="top.htm" name="top">'
                       '<frameset cols="200,*"><frame src="navbar.htm" name="contents">'
                       '<frame src="main.htm" name="main"></frameset></frameset></html>')
    _server: http.server.ThreadingHTTPServer | None = None

    def start(self) -> int:
        cert, key, self.fingerprint = self_signed(self.directory)
        web = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:  # quiet
                return

            def _authorized(self) -> bool:
                token = base64.b64encode(f"{web.username}:{web.password}".encode()).decode()
                return self.headers.get("Authorization") == f"Basic {token}"

            def _has_session(self) -> bool:
                sent = {c.strip() for c in (self.headers.get("Cookie") or "").split(";")}
                if web.session_cookies != "script":
                    return all(c.split(";")[0] in sent for c in SESSION)
                values = dict(c.partition("=")[::2] for c in sent if "=" in c)
                if not all(values.get(n, "").isdigit() for n in ("seid", "sesslid")):
                    return False
                for name in ("seid", "sesslid"):
                    if web.session_seen.setdefault(name, values[name]) != values[name]:
                        return False
                return True

            def _send(self, status: int, body: str, ctype: str = "text/html",
                      extra: dict[str, str] | None = None,
                      cookies: tuple[str, ...] = ()) -> None:
                data = body.encode("iso-8859-1")
                if web.gzip_all:
                    data = gzip.compress(data)
                self.send_response(status)
                if web.gzip_all:
                    self.send_header("Content-Encoding", "gzip")
                if status == 401:
                    self.send_header("WWW-Authenticate", 'Basic realm="switch"')
                for name, value in (extra or {}).items():
                    self.send_header(name, value)
                for cookie in cookies:
                    self.send_header("Set-Cookie", cookie)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                ok = self._authorized()
                web.received.append(Received("GET", self.path, ok, headers={
                    k: v for k, v in self.headers.items() if k != "Authorization"}))
                if not ok:
                    return self._send(401, "Unauthorized")
                redirect = ("<html><body><h1>302 Found</h1>Redirect Please continue here."
                            "</body></html>")
                ro = {"X-ReadOnly": web.x_readonly} if web.x_readonly else {}
                if web.require_ims and self.headers.get("If-Modified-Since") != "0":
                    return self._send(302, redirect, extra={"Location": "/"})
                if self.path == "/" and web.session_cookies == "script":
                    return self._send(200, web.start_html.replace(
                        "<head>", "<head>" + SCRIPT.replace("{N}", web.script_bound), 1))
                if self.path == "/":
                    return self._send(200, web.start_html, cookies=SESSION if
                                      web.session_cookies == "start" else ())
                if web.session_cookies and self.path.startswith("/config/") \
                        and not self._has_session():
                    return self._send(302, redirect, extra={"Location": "/"}, cookies=SESSION
                                      if web.session_cookies == "redirect" else ())
                if self.path.endswith(".htm"):
                    web.pages_loaded.add(self.path)
                if self.path == "/config/icfg_conf_get_file_list?op=upload" and (
                        web.list_to_root or web.require_page and not (
                            "/icfg_conf_upload.htm" in web.pages_loaded
                            and (self.headers.get("Referer") or "").endswith(
                                "/icfg_conf_upload.htm"))):
                    return self._send(302, redirect, extra={"Location": "/"})
                if self.path == "/config/icfg_conf_get_file_list?op=upload":
                    if web.elsewhere:
                        return self._send(302, redirect, extra={"Location": web.elsewhere})
                    if web.list_redirect:
                        return self._send(302, redirect, extra={"Location": web.list_redirect})
                    return self._send(200, web.file_list, "text/plain", ro)
                if web.list_redirect and self.path == web.list_redirect:
                    if "seid=abc123" in (self.headers.get("Cookie") or ""):
                        return self._send(200, web.file_list, "text/plain", ro)
                    return self._send(302, redirect, extra={
                        "Location": web.list_redirect, "Set-Cookie": "seid=abc123; Path=/"})
                if web.post_redirect and self.path == web.post_redirect:
                    return self._send(200, web.config_answer, extra=ro)
                return self._send(200, "<html><body></body></html>", extra=ro)

            def do_POST(self) -> None:  # noqa: N802
                ok = self._authorized()
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                rec = Received("POST", self.path, ok, headers={
                    k: v for k, v in self.headers.items() if k != "Authorization"})
                message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
                    f"Content-Type: {self.headers.get('Content-Type')}\r\n\r\n".encode() + body)
                for part in message.iter_parts():
                    name = part.get_param("name", header="content-disposition")
                    rec.fields[str(name)] = part.get_payload(decode=True) or b""
                    if part.get_filename():
                        rec.filenames[str(name)] = str(part.get_filename())
                web.received.append(rec)
                if not ok:
                    return self._send(401, "Unauthorized")
                if web.session_cookies and not self._has_session():
                    return self._send(302, "Found", extra={"Location": "/"})
                if self.path == "/config/firmware":
                    web.switch.web_image(rec.fields.get("firmware", b""))  # type: ignore[attr-defined]
                    return self._send(200, web.firmware_answer)
                if self.path == "/config/icfg_conf_upload":
                    web.switch.startup = rec.fields.get("source_file", b"").decode()  # type: ignore[attr-defined]
                    if web.post_redirect:
                        return self._send(303, "See other", extra={"Location": web.post_redirect})
                    return self._send(200, web.config_answer)
                return self._send(404, "Not found")

        server = http.server.ThreadingHTTPServer((self.host, 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        self._server = server
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return int(server.server_address[1])

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
