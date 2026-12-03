"""The LIG1014A through its own web page at its network address (D-150).

A SYNTHETIC HTTPS switch on loopback (fake_lig_web), driven by the fake SSH switch: nothing
real is contacted. Fictional names; the login below exists only in these tests."""

import base64

import pytest
from fake_lig1014a import IMAGE_HEADER, FakeLig1014A
from fake_lig_web import FakeLigWeb
from fake_netmiko import Scenario, factory_for

from undm.drivers.base import ApplyMode, Credentials, DeviceTarget, FirmwareImageRef
from undm.drivers.blackbox.lig1014a_ssh import BlackBoxLig1014aSsh
from undm.drivers.blackbox.web import script_cookies
from undm.drivers.ssh import base as ssh_base
from undm.drivers.ssh.base import SshCliDriver

LOGIN = Credentials("admin", "Example-Web-Only-7")
FILE = ("hostname abc-bbsw01\nvlan 1001\n!\ninterface GigabitEthernet 1/1\n!\n"
        "interface GigabitEthernet 1/2\n!\ninterface vlan 1\n ip address 192.0.2.1 "
        "255.255.255.0\n!\nend\n")
# What a browser opens first (D-153): the start page and its frames.
START = [("GET", "/"), ("GET", "/top.htm"), ("GET", "/navbar.htm"), ("GET", "/main.htm")]
LIST = "/config/icfg_conf_get_file_list?op=upload"


def asked(page):
    return [(x.method, x.path) for x in page.received]


@pytest.fixture
def web(monkeypatch, tmp_path):
    monkeypatch.setattr(SshCliDriver, "poll_interval", 0.005)
    monkeypatch.setattr(BlackBoxLig1014aSsh, "command_quiet", 0.5)
    monkeypatch.setattr(BlackBoxLig1014aSsh, "restart_probe_interval", 0.0)
    monkeypatch.setattr(BlackBoxLig1014aSsh, "restart_grace", 0.5)
    monkeypatch.setattr(ssh_base, "tcp_port_open", lambda host, port, timeout=3.0: True)
    sw = FakeLig1014A(password=LOGIN.password)
    monkeypatch.setattr(SshCliDriver, "connection_factory",
                        staticmethod(factory_for(Scenario(device=sw))))
    page = FakeLigWeb(sw, LOGIN.username, LOGIN.password, tmp_path)
    port = page.start()
    monkeypatch.setattr(BlackBoxLig1014aSsh, "web_port", port)
    d = BlackBoxLig1014aSsh(DeviceTarget("bb1", "127.0.0.1", None), LOGIN)
    d.file_transport = "web"
    assert d.connect().ok
    data = IMAGE_HEADER + b"v00.01.01\n" + b"\0" * 20_000
    path = tmp_path / "LIG1014A_v00.01.01.dat"
    path.write_bytes(data)
    import hashlib
    img = FirmwareImageRef("v00.01.01", path.name, hashlib.sha256(data).hexdigest(),
                           len(data), str(path))
    yield d, sw, page, img
    page.stop()


def test_firmware_goes_through_its_web_page_as_its_page_sends_it(web):
    d, sw, page, img = web
    r = d.stage_firmware(img)
    assert r.ok, (r.message, r.diagnostics)
    assert "through its web page" in r.message and "closed the session to restart" in r.message
    assert asked(page) == START + [
        ("GET", "/upload.htm"), ("GET", "/config/firmware"), ("POST", "/config/firmware")]
    post = page.received[-1]
    assert post.authorized and list(post.fields) == ["firmware"]  # no coolstart (unticked)
    assert post.filenames["firmware"] == img.filename
    assert post.fields["firmware"].startswith(IMAGE_HEADER)
    assert d.web_seen_pin == page.fingerprint
    assert d.install_firmware().ok and d.reboot().ok
    assert not d.connect().ok and d.connect().ok
    assert d.get_firmware_information().data["running"] == "v00.01.01"
    assert LOGIN.password not in repr(r) and "Basic " not in repr(r)


def test_the_file_goes_into_its_startup_configuration_then_reload_cold(web):
    d, sw, page, img = web
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert r.ok, (r.message, r.diagnostics)
    assert "through its web page" in r.message and "reload cold" in r.message
    assert asked(page) == START + [
        ("GET", "/icfg_conf_upload.htm"), ("GET", LIST), ("POST", "/config/icfg_conf_upload")]
    post = page.received[-1]
    assert list(post.fields) == ["file_name", "merge", "syntax_check", "source_file"]
    assert (post.fields["file_name"], post.fields["merge"], post.fields["syntax_check"]) == (
        b"startup-config", b"false", b"false")
    assert post.fields["source_file"].decode() == FILE and sw.restarts == 1
    assert "reload cold" in sw.commands


def test_another_certificate_is_refused_before_the_login_is_sent(web):
    d, sw, page, img = web
    d.web_pin = "0" * 64  # not the one it shows
    r = d.stage_firmware(img)
    assert not r.ok and r.diagnostics["unchanged"] is True
    assert "not the one UNDM saw before" in r.message and "did not send the login" in r.message
    assert page.received == []  # not even a request
    assert sw.restarts == 0


def test_a_refused_login_and_a_busy_switch_change_nothing(web):
    d, sw, page, img = web
    page.password = "another"
    r = d.stage_firmware(img)
    assert not r.ok and "refused the login (HTTP 401)" in r.message
    assert r.diagnostics["unchanged"] is True and sw.restarts == 0
    page.password = LOGIN.password
    page.file_list = "ERR_LOCK"
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and "another I/O operation is in progress" in r.message
    assert r.diagnostics["unchanged"] is True and sw.restarts == 0 and sw.startup is None


def test_an_answer_with_error_words_does_not_restart_it(web):
    d, sw, page, img = web
    page.config_answer = "<html><body><p>Error: invalid file</p></body></html>"  # synthetic
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and "Error: invalid file" in r.message and "was not restarted" in r.message
    assert "reload cold" not in sw.commands


def test_the_login_header_is_basic_and_never_in_a_message(web):
    d, sw, page, img = web
    token = base64.b64encode(f"{LOGIN.username}:{LOGIN.password}".encode()).decode()
    r = d.stage_firmware(img)
    assert r.ok and token not in repr(r)


# -- as its pages send it (D-151) -------------------------------------------------------------
def test_gets_carry_if_modified_since_as_its_pages_ajax_does(web):
    d, sw, page, img = web
    page.require_ims = True  # without it: 302 → / (synthetic)
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert r.ok, (r.message, r.diagnostics)
    gets = [x for x in page.received if x.method == "GET"]
    assert gets and all(x.headers.get("If-Modified-Since") == "0" for x in gets)
    post = [x for x in page.received if x.method == "POST"][0]
    assert "If-Modified-Since" not in post.headers


def test_a_redirect_on_the_switch_is_followed_and_its_cookie_sent_back(web):
    d, sw, page, img = web
    page.list_redirect = "/config/icfg_conf_get_file_list_x?op=upload"
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert r.ok, (r.message, r.diagnostics)
    assert asked(page)[4:8] == [("GET", "/icfg_conf_upload.htm"), ("GET", LIST),
                                ("GET", page.list_redirect), ("GET", page.list_redirect)]
    assert "seid=abc123" in page.received[7].headers.get("Cookie", "")
    assert "seid=abc123" in page.received[-1].headers.get("Cookie", "")  # the upload too
    assert "abc123" not in repr(r)  # the cookie's value is never shown


def test_a_redirect_away_from_the_switch_is_not_followed(web):
    d, sw, page, img = web
    page.elsewhere = "https://198.51.100.200/config/x"
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and r.diagnostics["unchanged"] is True
    assert "302 → https://198.51.100.200/config/x" in r.message
    assert "does not follow it or send the login there" in r.message
    assert asked(page) == START + [("GET", "/icfg_conf_upload.htm"), ("GET", LIST)]
    assert sw.startup is None


def test_a_read_only_login_is_refused_before_any_upload(web):
    d, sw, page, img = web
    for value, words in (("true", "may only read"), ("null", "too few rights")):
        page.x_readonly = value
        page.received.clear()
        r = d.apply_configuration(FILE, ApplyMode.REPLACE)
        assert not r.ok and words in r.message and r.diagnostics["unchanged"] is True
        assert not any(x.method == "POST" for x in page.received) and sw.startup is None


def test_a_303_after_the_upload_is_followed_and_its_words_are_the_answer(web):
    d, sw, page, img = web
    page.post_redirect = "/icfg_conf_upload_done.htm"
    page.config_answer = "<html><body><p>Upload of startup-config done</p></body></html>"
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert r.ok, (r.message, r.diagnostics)
    assert ("GET", page.post_redirect) in [(x.method, x.path) for x in page.received]
    notes = " | ".join(r.data["notes"])
    assert "switch (web page): Upload of startup-config done" in notes
    assert "web page redirected: 303 → /icfg_conf_upload_done.htm" in notes


# -- the page first, browser headers, compressed answers (D-152) ------------------------------
def test_the_page_is_loaded_first_and_named_in_referer_with_answers_compressed(web):
    d, sw, page, img = web
    page.gzip_all = page.require_page = True  # synthetic: list only from its page
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert r.ok, (r.message, r.diagnostics)
    lst, post = page.received[5], page.received[6]
    assert page.received[4].path == "/icfg_conf_upload.htm" and lst.path == LIST
    assert lst.headers["Referer"].endswith("/icfg_conf_upload.htm")
    assert lst.headers["If-Modified-Since"] == "0" and lst.headers["Accept"] == "*/*"
    assert post.headers["Referer"].endswith("/icfg_conf_upload.htm")
    assert post.headers["Origin"].startswith("https://127.0.0.1")
    assert post.fields["source_file"].decode() == FILE


def test_being_sent_to_the_start_page_is_said_in_words_not_bytes(web):
    d, sw, page, img = web
    page.gzip_all = page.list_to_root = True
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and r.diagnostics["unchanged"] is True and sw.startup is None
    assert "the switch sent UNDM to its start page (302 → /, titled 'LIG1014A Industrial " \
           "Managed Ethernet Switch') instead of /config/icfg_conf_get_file_list?op=upload" \
           in r.message
    assert "\\x8b" not in r.message and "\x8b" not in r.message
    assert "it gave UNDM no cookie (a browser on its page sends seid and sesslid)" in r.message
    assert asked(page).count(("GET", LIST)) == 1  # no cookie came: not asked again


def test_the_firmware_page_is_loaded_first_too(web):
    d, sw, page, img = web
    page.gzip_all = True
    r = d.stage_firmware(img)
    assert r.ok, (r.message, r.diagnostics)
    get_fw = page.received[5]
    assert get_fw.path == "/config/firmware" and get_fw.headers["Referer"].endswith("/upload.htm")
    assert page.received[6].headers["Origin"].startswith("https://127.0.0.1")
    assert "Firmware update in progress" in " ".join(r.data["notes"])


# -- the start page first, its session cookies (D-153) ---------------------------------------
def test_the_start_page_is_opened_first_and_its_cookies_go_with_every_request(web):
    d, sw, page, img = web
    page.gzip_all, page.session_cookies = True, "start"  # synthetic
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert r.ok, (r.message, r.diagnostics)
    assert asked(page) == START + [("GET", "/icfg_conf_upload.htm"), ("GET", LIST),
                                   ("POST", "/config/icfg_conf_upload")]
    for x in page.received[1:]:
        assert x.headers["Cookie"] == "seid=101; sesslid=202", x.path
    assert all(x.headers["Referer"].endswith(f"127.0.0.1:{d.web_port}/")
               for x in page.received[1:5])
    assert "web page cookies: seid, sesslid" in r.data["notes"]
    assert "101" not in repr(r) and "202" not in repr(r)  # values never shown
    assert sw.startup == FILE


def test_the_firmware_goes_with_the_cookies_of_its_start_page(web):
    d, sw, page, img = web
    page.session_cookies = "start"
    r = d.stage_firmware(img)
    assert r.ok, (r.message, r.diagnostics)
    assert asked(page)[:5] == START + [("GET", "/upload.htm")]
    assert page.received[-1].headers["Cookie"] == "seid=101; sesslid=202"


def test_a_cookie_given_on_the_way_to_the_start_page_is_used_once_more(web):
    d, sw, page, img = web
    page.session_cookies = "redirect"  # synthetic: the 302 → / sets them
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert r.ok, (r.message, r.diagnostics)
    assert asked(page) == START + [
        ("GET", "/icfg_conf_upload.htm"), ("GET", LIST), ("GET", "/"),
        ("GET", "/icfg_conf_upload.htm"), ("GET", LIST), ("POST", "/config/icfg_conf_upload")]
    assert page.received[-2].headers["Cookie"] == "seid=101; sesslid=202"


def test_frames_from_its_script_are_the_ones_a_browser_loaded(web):
    d, sw, page, img = web
    page.start_html = ("<html><head><title>x</title><script src='lib/frames_handler.js'>"
                       "</script></head><body></body></html>")  # frames written by script
    assert "startup-config" in d._web().file_list()
    assert asked(page)[:4] == START
    page.received.clear()
    page.start_html = ('<frameset><frame src="https://198.51.100.200/top.htm">'
                       '<frame src="menu.htm"></frameset>')
    assert "startup-config" in d._web().file_list()
    assert asked(page)[:3] == [("GET", "/"), ("GET", "/menu.htm"),
                               ("GET", "/icfg_conf_upload.htm")]  # never another host


def test_the_start_page_after_the_upload_is_no_answer_and_nothing_restarts(web):
    d, sw, page, img = web
    page.post_redirect = "/"
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and r.diagnostics["unchanged"] is False
    assert "after the upload the switch sent UNDM to its start page (303 → /" in r.message
    assert "cannot tell whether it took it" in r.message and "check it" in r.message
    assert sw.restarts == 0 and "reload cold" not in sw.commands


def test_x_readonly_is_read_on_its_scripts_requests_not_on_a_page(web):
    d, sw, page, img = web
    page.x_readonly = "true"
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and "may only read" in r.message
    assert asked(page)[-1] == ("GET", LIST)  # the pages opened; the list refused it


# -- the cookies its start page's script makes (D-154) ---------------------------------------
def _session(x):
    return dict(c.strip().partition("=")[::2] for c in x.headers.get("Cookie", "").split(";"))


def test_the_cookies_its_start_page_script_makes_go_with_every_request(web):
    d, sw, page, img = web
    page.gzip_all, page.session_cookies = True, "script"  # synthetic
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert r.ok, (r.message, r.diagnostics)
    assert asked(page) == START + [("GET", "/icfg_conf_upload.htm"), ("GET", LIST),
                                   ("POST", "/config/icfg_conf_upload")]
    assert "Cookie" not in page.received[0].headers  # the start page is asked without
    lst, post = _session(page.received[-2]), _session(page.received[-1])
    assert set(lst) == {"seid", "sesslid"} and lst == post == page.session_seen
    assert all(v.isdigit() and 1 <= int(v) <= 10**9 for v in lst.values())
    assert "web page cookies: seid, sesslid" in r.data["notes"]
    for value in lst.values():
        assert f"={value}" not in repr(r) and f"={value}" not in str(r.data)
    assert sw.startup == FILE


def test_the_firmware_goes_with_the_cookies_its_start_page_script_makes(web):
    d, sw, page, img = web
    page.session_cookies, page.script_bound = "script", "1e9"
    r = d.stage_firmware(img)
    assert r.ok, (r.message, r.diagnostics)
    assert _session(page.received[-1]) == page.session_seen
    assert ("POST", "/config/firmware") in asked(page)


def test_without_its_script_cookies_the_switch_still_refuses_and_says_so(web):
    d, sw, page, img = web
    page.session_cookies = "script"
    page.script_bound = "Number.MAX_VALUE"  # a way UNDM does not read: nothing made
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and r.diagnostics["unchanged"] is True and sw.startup is None
    assert "its start page makes the cookies seid, sesslid in a way UNDM does not read" \
           in r.message


def test_its_script_cookies_are_read_from_the_page():
    # the bench switch's form (+ 1), without the offset, an exponent, and a form not read
    page = ('document.cookie = "seid=" + Math.floor(Math.random() * 1000000000 + 1);'
            "document.cookie='sesslid='+Math.floor( Math.random()*1e9 );"
            'document.cookie = "uid=" + Math.floor(Math.random() * 1000000000 - 1);'
            'document.cookie = "lang=" + navigator.language;')
    assert script_cookies(page) == ({"seid": (10**9, 1), "sesslid": (10**9, 0)},
                                    ["lang", "uid"])
    assert script_cookies("<html><frameset></frameset></html>") == ({}, [])
    assert script_cookies('document.cookie = "x=" + Math.floor(Math.random() * 1);')[0] == {}


def test_a_cookie_the_switch_already_set_is_kept_not_made_again(web):
    d, sw, page, img = web
    page.session_cookies = "script"
    client = d._web()
    client._cookies["seid"] = "4242"  # as if the switch had set it
    client.open_start_page()
    assert client._cookies["seid"] == "4242" and client._cookies["sesslid"].isdigit()
    assert client._made == ["sesslid"]


def test_a_start_page_redirect_with_its_cookies_says_they_were_sent(web):
    d, sw, page, img = web
    page.session_cookies, page.list_to_root = "script", True
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and r.diagnostics["unchanged"] is True
    assert "UNDM sent the cookies seid and sesslid that its start page's script makes" \
           in r.message


# -- a plan at the network address (service, D-150) ------------------------------------------
def test_a_plan_at_the_network_address_uses_the_web_page_and_keeps_its_certificate(
        monkeypatch, tmp_path):
    import keyring
    from api_helpers import make_client
    from memory_keyring import MemoryKeyring
    from test_blackbox_files import SAMPLE

    from undm.db.models import Device
    from undm.services import reach

    previous = keyring.get_keyring()
    keyring.set_keyring(MemoryKeyring())
    monkeypatch.setattr(SshCliDriver, "poll_interval", 0.005)
    monkeypatch.setattr(BlackBoxLig1014aSsh, "command_quiet", 0.5)
    monkeypatch.setattr(reach, "through_bfw", lambda device, registry: None)
    client, factory = make_client(data_dir=str(tmp_path), tftp_host="127.0.0.1", tftp_port=0,
                                  firmware_reboot_wait_seconds=0, firmware_reboot_wait_attempts=4,
                                  enable_real_device_writes=True, allow_production_deployments=True)
    sw = FakeLig1014A(password=LOGIN.password, page_after=20)
    page = FakeLigWeb(sw, LOGIN.username, LOGIN.password, tmp_path, host="127.0.0.2")
    monkeypatch.setattr(BlackBoxLig1014aSsh, "web_port", page.start())
    monkeypatch.setattr(SshCliDriver, "connection_factory",
                        staticmethod(factory_for(Scenario(device=sw))))
    try:
        with client:
            pid = client.post("/api/projects", json={"name": "BB web"}).json()["id"]
            ref = client.post(f"/api/projects/{pid}/credential-refs",
                              json={"name": "approved"}).json()["id"]
            client.put(f"/api/credential-refs/{ref}/secret",
                       json={"username": LOGIN.username, "password": LOGIN.password})
            did = client.post(f"/api/projects/{pid}/devices", json={
                "name": "lab-bb", "manufacturer": "Black Box", "category": "switch",
                "model": "LIG1014A", "driver_id": "ssh.blackbox.lig1014a",
                "environment": "lab", "management_address": "127.0.0.1",
                "credential_ref_id": ref}).json()["id"]
            with factory() as s:  # loopback is refused as a network address through the API
                s.get(Device, did).network_address = "127.0.0.2"
                s.commit()
            v = client.post(f"/api/devices/{did}/configs/import",
                            json={"filename": "lab-bbsw.txt", "text": SAMPLE}).json()
            dep = client.post(f"/api/projects/{pid}/deployments", json={
                "device_ids": [did], "apply_mode": "replace", "config_versions": {did: v["id"]},
                "via": "network"}).json()
            assert dep["state"] == "awaiting_approval", dep
            assert dep["targets"][0]["via"] == "network"
            client.post(f"/api/deployments/{dep['id']}/approve")
            out = client.post(f"/api/deployments/{dep['id']}/execute").json()
            events = " | ".join(e["message"] for e in out["events"])
            assert out["state"] == "succeeded", events
            assert "through the switch's web page" in events and "through its web page" in events
            assert ("POST", "/config/icfg_conf_upload") in [(r.method, r.path)
                                                           for r in page.received]
            assert not client.app.state.transfer_hub.running and sw.restarts == 1
            facts = client.get(f"/api/devices/{did}").json()["observed_facts"]
            assert facts["web_certificate_sha256"] == page.fingerprint
            audit = client.get("/api/audit").json()
            assert any(a["action"] == "device.web_certificate_pinned" for a in audit)
            assert LOGIN.password not in repr(out) and LOGIN.password not in repr(audit)
            r = client.post(f"/api/devices/{did}/web-certificate/forget")
            assert r.status_code == 200
            assert "web_certificate_sha256" not in (
                client.get(f"/api/devices/{did}").json()["observed_facts"] or {})
            assert client.post(f"/api/devices/{did}/web-certificate/forget").status_code == 409
    finally:
        page.stop()
        keyring.set_keyring(previous)

