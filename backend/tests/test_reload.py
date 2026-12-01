"""A new configuration on a staged unit (D-144): a FortiGate's base-then-site plan made outside
Stage a system leaves the finished system finished; every team model says what to know before
reloading. Simulated FortiGate, synthetic files."""

import pytest
from api_helpers import make_client
from test_fortios_files import BACKUP, SCRIPT


@pytest.fixture
def client(tmp_path):
    c, _ = make_client(data_dir=str(tmp_path))
    with c:
        yield c


def fortigate(c):
    pid = c.post("/api/projects", json={"name": "Site 41"}).json()["id"]
    did = c.post(f"/api/projects/{pid}/devices", json={
        "name": "abc-fw-1", "manufacturer": "Fortinet", "category": "firewall",
        "model": "FortiGate-101F", "os_family": "FortiOS", "driver_id": "mock.fortinet.fortios",
        "management_address": "192.0.2.99"}).json()["id"]
    base = c.post(f"/api/devices/{did}/configs/import",
                  json={"filename": "base.conf", "text": BACKUP}).json()["id"]
    site = c.post(f"/api/devices/{did}/configs/import",
                  json={"filename": "site.txt", "text": SCRIPT}).json()["id"]
    return pid, did, base, site


def base_then_site(c, pid, did, base, site, **extra):
    r = c.post(f"/api/projects/{pid}/staging-plans",
               json={"device_id": did, "base_version_id": base, "site_version_id": site, **extra})
    assert r.status_code == 201, r.text
    return r.json()["staging_id"]


def run(c, sid):
    c.post(f"/api/staging-plans/{sid}/approve", json={})
    done = c.post(f"/api/staging-plans/{sid}/execute?background=false").json()
    assert all(s["state"] == "succeeded" for s in done["steps"]), done


def test_a_reload_leaves_a_finished_system_finished_and_staging_still_reopens_it(client):
    pid, did, base, site = fortigate(client)
    run(client, base_then_site(client, pid, did, base, site))
    assert client.post(f"/api/projects/{pid}/finish", json={"device_ids": [did]}).status_code == 200
    # A new configuration on the live unit: the system stays finished, even once it ran.
    sid = base_then_site(client, pid, did, base, site, reopen_system=False)
    assert client.get(f"/api/projects/{pid}").json()["staged_at"]
    run(client, sid)
    assert client.get(f"/api/projects/{pid}").json()["staged_at"]
    # Stage a system's own plan (the default) still reopens it (D-108).
    base_then_site(client, pid, did, base, site)
    assert client.get(f"/api/projects/{pid}").json()["staged_at"] is None


def test_every_team_model_says_what_to_know_before_a_reload(client):
    drivers = {d["driver_id"]: d for d in client.get("/api/drivers").json()}
    for driver_id in ("ssh.fortinet.fortios", "ssh.blackbox.lig1014a", "ssh.aruba.aos_switch",
                      "console.nokia.sar", "guided.nokia.flexi", "mock.fortinet.fortios"):
        assert drivers[driver_id]["reload_notes"], driver_id
    assert "base file, then its site file" in drivers["ssh.fortinet.fortios"]["reload_notes"][0]
    assert "network address" in drivers["ssh.fortinet.fortios"]["reload_network_note"]
    assert any("no tftp client" in n for n in drivers["ssh.aruba.aos_switch"]["reload_notes"])
    assert "console cable" in drivers["console.nokia.sar"]["reload_notes"][0]
    assert drivers["ssh.blackbox.lig1014a"]["reload_network_note"] == ""
