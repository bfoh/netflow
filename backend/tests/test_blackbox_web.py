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
from undm.drivers.ssh import base as ssh_base
from undm.drivers.ssh.base import SshCliDriver

LOGIN = Credentials("admin", "Example-Web-Only-7")
FILE = ("hostname abc-bbsw01\nvlan 1001\n!\ninterface GigabitEthernet 1/1\n!\n"
        "interface GigabitEthernet 1/2\n!\ninterface vlan 1\n ip address 192.0.2.1 "
        "255.255.255.0\n!\nend\n")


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
    assert [(x.method, x.path) for x in page.received] == [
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
    assert [(x.method, x.path) for x in page.received] == [
        ("GET", "/icfg_conf_upload.htm"), ("GET", "/config/icfg_conf_get_file_list?op=upload"),
        ("POST", "/config/icfg_conf_upload")]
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
    paths = [(x.method, x.path) for x in page.received]
    assert paths[:4] == [("GET", "/icfg_conf_upload.htm"),
                         ("GET", "/config/icfg_conf_get_file_list?op=upload"),
                         ("GET", page.list_redirect), ("GET", page.list_redirect)]
    assert "seid=abc123" in page.received[3].headers.get("Cookie", "")
    assert "seid=abc123" in page.received[-1].headers.get("Cookie", "")  # the upload too
    assert "abc123" not in repr(r)  # the cookie's value is never shown


def test_a_redirect_away_from_the_switch_is_not_followed(web):
    d, sw, page, img = web
    page.elsewhere = "https://198.51.100.200/config/x"
    r = d.apply_configuration(FILE, ApplyMode.REPLACE)
    assert not r.ok and r.diagnostics["unchanged"] is True
    assert "302 → https://198.51.100.200/config/x" in r.message
    assert "does not follow it or send the login there" in r.message
    assert len(page.received) == 2 and sw.startup is None  # the page, then the list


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
    lst, post = page.received[1], page.received[2]
    assert page.received[0].path == "/icfg_conf_upload.htm"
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


def test_the_firmware_page_is_loaded_first_too(web):
    d, sw, page, img = web
    page.gzip_all = True
    r = d.stage_firmware(img)
    assert r.ok, (r.message, r.diagnostics)
    get_fw = page.received[1]
    assert get_fw.path == "/config/firmware" and get_fw.headers["Referer"].endswith("/upload.htm")
    assert page.received[2].headers["Origin"].startswith("https://127.0.0.1")
    assert "Firmware update in progress" in " ".join(r.data["notes"])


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

