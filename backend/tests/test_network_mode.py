"""Each device at its network address and at its bench address, not one or the other (D-135).

UNDM tries the network address first (through the BFW), then the bench address, and uses the
first whose management port answers. A real device's network address is tried only when this
PC is in a network of the BFW; at that address the production rules apply.

Fictional systems, RFC 5737 addresses and simulated devices; real-driver devices are only
built, never connected: the probe and this PC's routing are replaced (conftest), no program is
started and no device is contacted."""

import keyring
import pytest
from api_helpers import make_client
from memory_keyring import MemoryKeyring

from undm.db.models import Device, Project
from undm.drivers.base import Capability
from undm.drivers.mock.lab import default_lab
from undm.drivers.registry import DriverRegistry, default_registry
from undm.services import devices as devsvc
from undm.services import reach
from undm.services.deployments import DeploymentService
from undm.services.errors import ForbiddenError
from undm.services.policy import Policy

BENCH_FW, BENCH_SW = "192.168.1.99", "192.168.1.1"
NET_FW, NET_SW = "198.51.100.1", "198.51.100.11"
PC_AT_THE_BFW, PC_ELSEWHERE = "198.51.100.50", "203.0.113.7"
TEAM_FILE = ("; JL260A Configuration Editor; Created on release #WC.16.10.0025\n"
             "hostname \"abc-sw-a\"\nvlan 222\n   name \"OOBM\"\n   untagged 2\n"
             "   ip address 192.168.1.1 255.255.255.0\n   exit\n")
BFW_FILE = ("#config-version=FG101F-7.6.5\nconfig system interface\n"
            "    edit \"mgmt\"\n        set ip 192.168.1.99 255.255.255.0\n"
            "        set allowaccess ping https ssh\n    next\n"
            "    edit \"port3\"\n        set ip 198.51.100.1 255.255.255.0\n"
            "        set allowaccess ping https ssh\n    next\nend\n")


@pytest.fixture
def env(tmp_path):
    previous = keyring.get_keyring()
    keyring.set_keyring(MemoryKeyring())
    c, factory = make_client(data_dir=str(tmp_path), enable_real_device_writes=True)
    with c:
        yield c, factory
    keyring.set_keyring(previous)


def make_system(c, *, real=False, name="Practice B007"):
    pid = c.post("/api/projects", json={"name": name}).json()["id"]
    ref = c.post(f"/api/projects/{pid}/credential-refs", json={"name": "approved"}).json()
    c.put(f"/api/credential-refs/{ref['id']}/secret",
          json={"username": "admin", "password": "Example-Only-1"})
    env = "lab" if real else "simulated"
    fw = c.post(f"/api/projects/{pid}/devices", json={
        "name": "abc-fw", "manufacturer": "Fortinet", "category": "firewall",
        "model": "FortiGate-101F", "environment": env, "credential_ref_id": ref["id"],
        "driver_id": "ssh.fortinet.fortios" if real else "mock.fortinet.fortios",
        "management_address": BENCH_FW}).json()
    sw = c.post(f"/api/projects/{pid}/devices", json={
        "name": "abc-sw-a", "manufacturer": "Aruba", "category": "switch", "model": "2930F",
        "environment": env, "credential_ref_id": ref["id"],
        "driver_id": "ssh.aruba.aos_switch" if real else "mock.aruba.aos_switch",
        "management_address": BENCH_SW}).json()
    assert c.post(f"/api/devices/{fw['id']}/configs/import", json={
        "filename": "abc-fw.cfg", "text": BFW_FILE}).status_code == 201
    return pid, fw["id"], sw["id"], ref["id"]


def give_network_addresses(c, fw, sw):
    assert c.put(f"/api/devices/{fw}/network-address", json={"address": NET_FW}).status_code \
        == 200
    assert c.put(f"/api/devices/{sw}/network-address",
                 json={"address": NET_SW, "file": "abc-sw-a.pcc", "line": 12}).status_code == 200


def pc_at(monkeypatch, address):
    monkeypatch.setattr(reach, "pc_address_towards", lambda target: address)


def answering(monkeypatch, *addresses):
    asked: list[str] = []

    def answers(address, port):
        asked.append(address)
        return address in addresses

    monkeypatch.setattr(reach, "answers", answers)
    return asked


def test_without_a_network_address_nothing_changes(env):
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    device = c.get(f"/api/devices/{sw}").json()
    assert device["connection"]["via"] == "bench"
    assert device["connection"]["address"] == BENCH_SW
    assert [p["via"] for p in device["connection"]["paths"]] == ["bench"]
    assert "reached_via" not in c.get(f"/api/projects/{pid}").json()
    assert c.post(f"/api/devices/{sw}/operations/check_reachability").json()["status"] \
        == "success"


def test_a_simulated_device_is_reached_at_its_network_address_and_keeps_its_bench_one(env):
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    facts = c.post(f"/api/devices/{sw}/operations/get_facts").json()["data"]
    give_network_addresses(c, fw, sw)
    device = c.get(f"/api/devices/{sw}").json()
    conn = device["connection"]
    assert (conn["via"], conn["address"], conn["driver_id"]) == \
        ("network", NET_SW, "mock.aruba.aos_switch")
    assert [(p["via"], p["address"], p["problem"]) for p in conn["paths"]] == [
        ("network", NET_SW, None), ("bench", BENCH_SW, None)]
    assert device["management_address"] == BENCH_SW  # the bench address is kept
    again = c.post(f"/api/devices/{sw}/operations/get_facts").json()
    assert again["via"] == "network" and again["address"] == NET_SW
    assert again["data"]["serial_number"] == facts["serial_number"]  # the same simulated unit
    assert default_lab().get(NET_SW) is default_lab().get(BENCH_SW)
    assert device["environment"] == "simulated"  # simulated devices stay simulated
    by_file = [a for a in c.get("/api/audit").json() if a["action"] ==
               "device.network_address_set" and (a.get("details") or {}).get("file")
               == "abc-sw-a.pcc"]
    assert by_file and by_file[0]["details"]["line"] == 12


def test_the_bfw_is_chosen_without_moving_anything(env):
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    assert c.put(f"/api/projects/{pid}/reached-via", json={"via": "network"}).status_code \
        in (404, 405)
    r = c.put(f"/api/projects/{pid}/network-gateway", json={"device_id": sw})
    assert r.status_code == 200 and r.json()["network_gateway_id"] == sw  # a person's choice
    r = c.put(f"/api/projects/{pid}/network-gateway", json={"device_id": "not-a-device"})
    assert r.status_code == 404
    assert any(a["action"] == "system.gateway_set" for a in c.get("/api/audit").json())


def test_a_real_device_is_tried_at_its_network_address_then_its_bench_address(
        env, monkeypatch):
    c, factory = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_THE_BFW)
    registry = default_registry()
    with factory() as s:
        device = s.get(Device, sw)
        asked = answering(monkeypatch, NET_SW, BENCH_SW)
        assert reach.reach_of(device, registry).address == NET_SW
        assert asked == [NET_SW]
        asked = answering(monkeypatch, BENCH_SW)
        where = reach.reach_of(device, registry)
        assert (where.via, where.address, where.no_answer) == ("bench", BENCH_SW, (NET_SW,))
        assert asked == [NET_SW, BENCH_SW]
        assert reach.last_used(sw) == "bench"
        asked = answering(monkeypatch)  # nothing answers: the one that answered last
        where = reach.reach_of(device, registry)
        assert where.address == BENCH_SW and where.no_answer == (NET_SW,)
        assert "UNDM also tried 198.51.100.11" in reach.no_answer_note(where)
        # The screens never wait for a device: nothing is probed for them.
        asked.clear()
        assert devsvc.connection(device, registry)["via"] == "bench" and asked == []
        # Only one way: nothing to choose, nothing probed.
        assert reach.reach_of(device, registry, "bench").address == BENCH_SW and asked == []


def test_a_network_address_is_not_tried_unless_this_pc_is_in_a_network_of_the_bfw(
        env, monkeypatch):
    """Elsewhere the same address may be a stranger's, which must not get the login."""
    c, factory = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    registry = default_registry()
    with factory() as s:
        device = s.get(Device, sw)
        asked = answering(monkeypatch, NET_SW, BENCH_SW)
        pc_at(monkeypatch, PC_ELSEWHERE)
        network = reach.paths(device, registry)[0]
        assert network.via == "network" and "not in a network of abc-fw" in network.problem
        assert reach.reach_of(device, registry).address == BENCH_SW
        assert NET_SW not in asked
        pc_at(monkeypatch, None)
        assert "no route" in reach.paths(device, registry)[0].problem
        pc_at(monkeypatch, "192.168.1.50")  # on the BFW's own port, routed through it
        assert reach.paths(device, registry)[0].problem is None
        s.get(Project, pid).network_gateway_id = sw  # a BFW whose file gives no networks
        assert "reads no networks from abc-sw-a" in reach.paths(device, registry)[0].problem


def test_at_its_network_address_a_real_device_follows_the_production_rules(env, monkeypatch):
    c, factory = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_THE_BFW)
    answering(monkeypatch, NET_SW, BENCH_SW)
    registry = default_registry()
    assert {c.get(f"/api/devices/{d}").json()["environment"] for d in (fw, sw)} == {"lab"}
    with factory() as s:
        device = s.get(Device, sw)
        closed = devsvc.read_rule(device, registry, Policy())
        assert reach.environment_at(device, reach.paths(device, registry)[0], registry) \
            == "production"
        assert reach.environment_at(device, reach.paths(device, registry)[1], registry) \
            == "lab"
        # Reads not allowed there: UNDM uses the bench address, where they are.
        assert reach.reach_of(device, registry, allowed=closed).address == BENCH_SW
        opened = devsvc.read_rule(device, registry, Policy(allow_production_read_only=True))
        assert reach.reach_of(device, registry, allowed=opened).address == NET_SW
        # Its only way is the network address: refused, with the start-up setting named.
        device.management_address = ""
        with pytest.raises(ForbiddenError, match="Log in to production devices is off"):
            devsvc.build_driver(device, registry, allowed=closed)
        assert devsvc.build_driver(device, registry, allowed=opened).target \
            .management_address == NET_SW


def test_a_plan_runs_at_an_address_its_rules_permit(env, monkeypatch):
    c, factory = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_THE_BFW)
    answering(monkeypatch, NET_SW, BENCH_SW)
    registry = default_registry()
    with factory() as s:
        device = s.get(Device, sw)
        writes = DeploymentService(s, registry, Policy(enable_real_device_writes=True))
        # Production deployments are off: the plan runs at the bench address.
        assert writes._policy_problem(device, False) is None
        assert writes._driver(device, "configuration", False)[0].target.management_address \
            == BENCH_SW
        everywhere = DeploymentService(s, registry, Policy(
            enable_real_device_writes=True, allow_production_deployments=True))
        assert everywhere._driver(device, "configuration", False)[0].target \
            .management_address == NET_SW
        # A new unit's first login and "Make room" are bench work, whatever answers.
        for kind in ("first_login", "free_address"):
            assert everywhere._driver(device, kind, False)[0].target.management_address \
                == BENCH_SW
        device.management_address = ""  # only the network address: the production rule
        assert "Plans on production devices is off" in writes._policy_problem(device, False)
        assert everywhere._policy_problem(device, False) is None


def test_a_plan_runs_where_the_person_chose_and_nowhere_else(env, monkeypatch):
    # D-146: "Where it runs" per plan. Bench only: the bench address, even where the network
    # one answers and is permitted; network only: that address, under its production rules.
    c, factory = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_THE_BFW)
    answering(monkeypatch, NET_SW, BENCH_SW)
    registry = default_registry()
    with factory() as s:
        device = s.get(Device, sw)
        everywhere = DeploymentService(s, registry, Policy(
            enable_real_device_writes=True, enable_real_device_firmware=True,
            allow_production_deployments=True))
        for kind in ("configuration", "firmware", "restart"):
            assert everywhere._driver(device, kind, False, "bench")[0].target \
                .management_address == BENCH_SW, kind
            assert everywhere._driver(device, kind, False, "network")[0].target \
                .management_address == NET_SW, kind
        # Bench work stays on the bench, whatever was chosen.
        assert everywhere._driver(device, "first_login", False, "network")[0].target \
            .management_address == BENCH_SW
        # Network only, with production deployments off: refused, with the rule named; bench
        # only is permitted.
        writes = DeploymentService(s, registry, Policy(enable_real_device_writes=True))
        assert "Plans on production devices is off" in writes._policy_problem(
            device, False, chosen="network")
        assert writes._policy_problem(device, False, chosen="bench") is None
        # No such address: said, not silently replaced by the other one.
        device.network_address = None
        assert "has no network address" in everywhere._policy_problem(
            device, False, chosen="network")


def test_where_a_plan_runs_is_kept_and_shown(env):
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    give_network_addresses(c, fw, sw)
    body = {"device_ids": [fw], "dry_run": True, "apply_mode": "replace"}
    first = c.post(f"/api/projects/{pid}/deployments", json=body)
    assert first.status_code == 201, first.text
    assert first.json()["via_choice"] is None
    t = first.json()["targets"][0]
    assert (t["via"], t["address"]) == ("network", NET_FW)  # network address first (D-135)
    bench = c.post(f"/api/projects/{pid}/deployments", json={**body, "via": "bench"}).json()
    assert bench["via_choice"] == "bench"
    t = bench["targets"][0]
    assert (t["via"], t["address"]) == ("bench", BENCH_FW)
    assert c.post(f"/api/projects/{pid}/deployments",
                  json={**body, "via": "elsewhere"}).status_code == 422
    made = [a for a in c.get("/api/audit").json() if a["action"] == "deployment.create"
            and a["target_id"] == bench["id"]]
    assert made and made[0]["details"]["via"] == "bench"


def test_the_modem_is_reached_over_ssh_in_the_network_and_loaded_there_or_over_its_console(env):
    c, factory = env
    pid = c.post("/api/projects", json={"name": "Practice B009"}).json()["id"]
    modem = c.post(f"/api/projects/{pid}/devices", json={
        "name": "abc-modem", "manufacturer": "Nokia", "category": "router",
        "model": "7705 SAR-Hmc", "environment": "lab", "driver_id": "console.nokia.sar",
        "console_port": "COM3"}).json()
    assert "id" in modem, modem
    c.put(f"/api/devices/{modem['id']}/network-address", json={"address": "198.51.100.31"})
    registry = default_registry()
    with factory() as s:
        device = s.get(Device, modem["id"])
        ways = reach.paths(device, registry)
        assert [(r.via, r.driver_id, r.console) for r in ways] == [
            ("network", "ssh.nokia.sar", False), ("bench", "console.nokia.sar", True)]
        loads = reach.paths(device, registry, need=Capability.CONFIGURATION_APPLY)
        # D-156: its file is loaded over SSH at its network address too, the cable after it.
        assert [(r.via, r.console) for r in loads] == [("network", False), ("bench", True)]


def test_plans_console_setup_and_guided_steps_work_with_a_network_address(env):
    c, _ = env
    pid, fw, sw, ref = make_system(c)
    version = c.post(f"/api/devices/{sw}/configs/import", json={
        "filename": "abc-sw-a.pcc", "text": TEAM_FILE}).json()["id"]
    give_network_addresses(c, fw, sw)
    plan = c.post(f"/api/projects/{pid}/deployments", json={
        "device_ids": [sw], "dry_run": False, "apply_mode": "replace",
        "config_versions": {sw: version}})
    assert plan.status_code == 201 and plan.json()["state"] == "awaiting_approval", plan.text
    r = c.post(f"/api/devices/{sw}/provisioning/console-bootstrap/preview", json={})
    assert r.status_code != 409 or "bench" not in r.json()["error"], r.text
    bbu = c.post(f"/api/projects/{pid}/devices", json={
        "name": "abc-bbu", "manufacturer": "Nokia", "category": "other", "model": "FSMF",
        "driver_id": "mock.nokia.flexi", "environment": "simulated",
        "management_address": "192.168.255.1", "management_port": 443}).json()
    c.put(f"/api/devices/{bbu['id']}/network-address", json={"address": "198.51.100.41"})
    step = c.get(f"/api/devices/{bbu['id']}/guided").json()["steps"][0]["key"]
    r = c.post(f"/api/devices/{bbu['id']}/guided/{step}", json={"note": "seen it"})
    assert r.status_code == 200, r.text


def test_a_real_device_added_stays_a_lab_device(env):
    c, _ = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    added = c.post(f"/api/projects/{pid}/devices", json={
        "name": "abc-sw-b", "manufacturer": "Aruba", "category": "switch", "model": "2930F",
        "driver_id": "ssh.aruba.aos_switch", "environment": "lab",
        "management_address": "192.168.1.2"}).json()
    assert added["environment"] == "lab"
    assert c.patch(f"/api/devices/{sw}", json={"environment": "lab"}).status_code == 200


def test_network_addresses_are_checked(env):
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    for bad in ("fw.example", "198.51.100.0/24", "224.0.0.1", "0.0.0.0", "198.51.100.255",
                "-198.51.100.1", "127.0.0.1"):
        r = c.put(f"/api/devices/{fw}/network-address", json={"address": bad})
        assert r.status_code == 409, bad
    c.put(f"/api/devices/{fw}/network-address", json={"address": NET_FW})
    r = c.put(f"/api/devices/{sw}/network-address", json={"address": NET_FW})
    assert r.status_code == 409 and "abc-fw" in r.json()["error"]
    cleared = c.put(f"/api/devices/{fw}/network-address", json={"address": None}).json()
    assert cleared["network_address"] is None


def test_a_locked_device_keeps_its_network_address(env):
    c, factory = env
    pid, fw, sw, _ = make_system(c)
    with factory() as s:
        s.get(Device, sw).locked_by_deployment_id = "running-plan"
        s.commit()
    r = c.put(f"/api/devices/{sw}/network-address", json={"address": NET_SW})
    assert r.status_code == 409


def test_the_live_status_tries_the_network_address_then_the_bench_address(env, monkeypatch):
    c, _ = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_THE_BFW)
    asked = answering(monkeypatch, NET_FW, BENCH_SW)
    rows = {r["device_id"]: r for r in c.get(f"/api/projects/{pid}/reachability").json()}
    assert (rows[fw]["state"], rows[fw]["via"], rows[fw]["address"]) == \
        ("answers", "network", NET_FW)
    assert (rows[sw]["state"], rows[sw]["via"], rows[sw]["address"]) == \
        ("answers", "bench", BENCH_SW)
    assert sorted(asked) == sorted([NET_FW, NET_SW, BENCH_SW])
    # What answered is what the screens show, with nothing sent for them.
    conn = c.get(f"/api/devices/{sw}").json()["connection"]
    assert (conn["via"], conn["address"], conn["answered"]) == ("bench", BENCH_SW, True)
    answering(monkeypatch)
    rows = {r["device_id"]: r for r in c.get(f"/api/projects/{pid}/reachability").json()}
    assert rows[sw]["state"] == "no_answer"


def test_check_all_checks_each_address_and_says_which_it_did_not_try(env, monkeypatch):
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    give_network_addresses(c, fw, sw)
    rows = c.post(f"/api/projects/{pid}/troubleshoot/check-all", json={"source": "pc"}).json()
    assert sorted((r["device_id"], r["via"], r["address"], r["state"]) for r in rows) == \
        sorted([(fw, "network", NET_FW, "simulated"), (fw, "bench", BENCH_FW, "simulated"),
                (sw, "network", NET_SW, "simulated"), (sw, "bench", BENCH_SW, "simulated")])
    real_pid, real_fw, real_sw, _ = make_system(c, real=True, name="Practice B009")
    c.put(f"/api/devices/{real_sw}/network-address", json={"address": "198.51.100.12"})
    pc_at(monkeypatch, PC_ELSEWHERE)
    monkeypatch.setattr("undm.services.pc_tools.ping", lambda address, count: (0, [], ""))
    rows = c.post(f"/api/projects/{real_pid}/troubleshoot/check-all",
                  json={"source": "pc"}).json()
    network = next(r for r in rows if r["device_id"] == real_sw and r["via"] == "network")
    assert network["state"] == "not_tried" and "not in a network of abc-fw" in network["note"]
    bench = next(r for r in rows if r["device_id"] == real_sw and r["via"] == "bench")
    assert bench["state"] == "no_answer" and bench["port_open"] is False


def test_the_system_package_carries_network_addresses(env):
    c, _ = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    package = c.get(f"/api/projects/{pid}/export").content
    r = c.post("/api/systems/import", files={"file": ("p.undm", package)},
               data={"name": "Copy B009"})
    assert r.status_code == 201, r.text
    copy = r.json()["project"]
    devices = {d["name"]: d for d in c.get(f"/api/projects/{copy['id']}/devices").json()}
    assert devices["abc-sw-a"]["network_address"] == NET_SW
    assert devices["abc-sw-a"]["environment"] == "lab"


def test_the_ssh_window_opens_at_the_address_that_answers(env, monkeypatch):
    c, factory = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_THE_BFW)
    with factory() as s:
        answering(monkeypatch, NET_SW, BENCH_SW)
        argv = devsvc.ssh_command(s.get(Device, sw), default_registry())
        assert argv[-1] == f"admin@{NET_SW}"
        answering(monkeypatch, BENCH_SW)
        argv = devsvc.ssh_command(s.get(Device, sw), default_registry())
        assert argv[-1] == f"admin@{BENCH_SW}"


def test_every_endpoint_that_reaches_a_simulated_device_uses_its_network_address_first(
        env, monkeypatch):
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    give_network_addresses(c, fw, sw)
    reached: list[str] = []
    create = DriverRegistry.create

    def recording(self, driver_id, target, credentials=None):
        reached.append(target.management_address)
        return create(self, driver_id, target, credentials)

    monkeypatch.setattr(DriverRegistry, "create", recording)
    for device in (fw, sw):
        for op in ("check_reachability", "get_facts", "backup_configuration",
                   "get_firmware_information"):
            r = c.post(f"/api/devices/{device}/operations/{op}")
            assert r.status_code == 200, (op, r.text)
    assert reached and set(reached) <= {NET_FW, NET_SW}, reached


def test_the_modems_ssh_window_allows_the_host_key_its_unit_offers(env, monkeypatch):
    """D-137, bench 2026-11-30: the 7705 SAR-Hmc offered only ssh-rsa and ssh-dss host keys,
    which Windows' ssh turns off by default; its window allows ssh-rsa, and only its window."""
    c, factory = env
    pid, fw, sw, _ = make_system(c, real=True)
    give_network_addresses(c, fw, sw)
    modem = c.post(f"/api/projects/{pid}/devices", json={
        "name": "abc-modem", "manufacturer": "Nokia", "category": "router",
        "model": "7705 SAR-Hmc", "environment": "lab", "driver_id": "console.nokia.sar",
        "console_port": "COM3"}).json()["id"]
    c.put(f"/api/devices/{modem}/network-address", json={"address": "198.51.100.31"})
    pc_at(monkeypatch, PC_AT_THE_BFW)
    answering(monkeypatch, "198.51.100.31", NET_SW, BENCH_SW)
    with factory() as s:
        argv = devsvc.ssh_command(s.get(Device, modem), default_registry())
        assert argv[-1] == "admin@198.51.100.31"
        assert argv[argv.index("HostKeyAlgorithms=+ssh-rsa") - 1] == "-o"
        assert not any("ssh-dss" in a for a in argv)
        switch = devsvc.ssh_command(s.get(Device, sw), default_registry())
        assert not any(a.startswith("HostKeyAlgorithms") for a in switch)


# -- why a file request does not arrive (D-147) ---------------------------------------------
TWO_SIDED_BFW = ("#config-version=FG101F-7.4.0-FW-build0000:opmode=0:vdom=0:user=admin\n"
                 "config system interface\n"
                 "    edit \"port1\"\n        set ip 192.0.2.1 255.255.255.0\n    next\n"
                 "    edit \"port3\"\n        set ip 198.51.100.1 255.255.255.0\n    next\nend\n"
                 "config firewall service custom\n    edit \"TFTP\"\n"
                 "        set udp-portrange 69\n    next\nend\n")
TFTP_POLICY = ("config firewall policy\n    edit 7\n        set name \"abc-files\"\n"
               "        set srcintf \"port3\"\n        set dstintf \"port1\"\n"
               "        set srcaddr \"all\"\n        set dstaddr \"all\"\n"
               "        set action accept\n        set service \"TFTP\"\n    next\nend\n")
PC_AT_PORT1 = "192.0.2.50"


def test_the_way_of_a_file_request_is_checked_on_this_pc_and_in_the_bfws_files(
        env, monkeypatch):
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_PORT1)
    assert c.post(f"/api/devices/{fw}/configs/import", json={
        "filename": "abc-fw-base.conf", "text": TWO_SIDED_BFW}).status_code == 201
    r = c.post(f"/api/projects/{pid}/troubleshoot/transfer-check", json={"device_id": sw})
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["address"], got["pc_address"]) == (NET_SW, PC_AT_PORT1)
    assert got["pc"]["outcome"] == "simulated"  # this PC is not read for a simulated device
    bfw = got["bfw"]
    assert bfw["outcome"] == "denied" and bfw["device"] == "abc-fw"
    # The newest complete file, with the newest site file (D-148): here make_system's script.
    assert bfw["files"] == ["abc-fw-base.conf", "abc-fw.cfg"]
    assert "In abc-fw's files abc-fw-base.conf, abc-fw.cfg (not loaded by UNDM" in bfw["text"]
    assert "no policy lets port3 → port1 through for UDP 69 (TFTP)" in bfw["text"]
    assert c.post(f"/api/devices/{fw}/configs/import", json={
        "filename": "abc-fw-policy.conf", "text": TWO_SIDED_BFW + TFTP_POLICY}).status_code == 201
    bfw = c.post(f"/api/projects/{pid}/troubleshoot/transfer-check",
                 json={"device_id": sw}).json()["bfw"]
    assert (bfw["outcome"], bfw["policy"]) == ("allowed", "7")
    audited = [a for a in c.get("/api/audit").json()
               if a["action"] == "troubleshoot.transfer_check"]
    assert audited and audited[0]["details"] == {"pc": "simulated", "bfw": "allowed"}
    assert c.post(f"/api/projects/{pid}/troubleshoot/transfer-check",
                  json={"device_id": "nope"}).status_code == 404


def test_a_plan_whose_device_never_asked_for_its_file_says_what_was_checked(env, monkeypatch):
    from undm.domain.operations import DeviceOperation
    from undm.drivers.base import OperationResult
    from undm.drivers.mock.drivers import MockArubaOSSwitchDriver

    c, _ = env
    pid, fw, sw, _ = make_system(c)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_PORT1)
    assert c.post(f"/api/devices/{fw}/configs/import", json={
        "filename": "abc-fw-base.conf", "text": TWO_SIDED_BFW}).status_code == 201

    def never_asked(self, config, mode):
        return OperationResult.failed(
            DeviceOperation.APPLY_CONFIGURATION, "UNDM's file server got no request for the "
            "file from the switch. Nothing was changed.",
            {"device_output": "", "unchanged": True, "fetch_from": PC_AT_PORT1,
             "served_to": NET_SW})

    monkeypatch.setattr(MockArubaOSSwitchDriver, "apply_configuration", never_asked)
    v = c.post(f"/api/devices/{sw}/configs/import", json={
        "filename": "abc-sw-a.pcc", "text": TEAM_FILE}).json()
    plan = c.post(f"/api/projects/{pid}/deployments", json={
        "device_ids": [sw], "apply_mode": "replace", "config_versions": {sw: v["id"]}}).json()
    assert plan["targets"][0]["via"] == "network", plan
    c.post(f"/api/deployments/{plan['id']}/approve", json={})
    done = c.post(f"/api/deployments/{plan['id']}/execute").json()
    messages = [e["message"] for e in done["events"]]
    assert done["state"] == "failed", messages
    assert any("At its network address the device fetches the file through the BFW" in m
               for m in messages)
    assert any(m.startswith("Checked this PC: Simulated device") for m in messages)
    assert any(m.startswith("Checked the BFW's files: In abc-fw's file") and "no policy lets "
               "port3 → port1" in m for m in messages), messages
    # D-149: checked during the run, before its final state (the page still refreshes then).
    checking = next(i for i, m in enumerate(messages) if m.startswith("checking why:"))
    checked = [i for i, m in enumerate(messages) if m.startswith("Checked ")]
    failed = next(i for i, m in enumerate(messages) if m.startswith("failed:")
                  or "the device did not take the file" in m)
    assert checking < min(checked) and max(checked) < failed, messages
    # At the bench address nothing is checked: this PC and the device are on one cable.
    bench = c.post(f"/api/projects/{pid}/deployments", json={
        "device_ids": [sw], "apply_mode": "replace", "config_versions": {sw: v["id"]},
        "via": "bench"}).json()
    c.post(f"/api/deployments/{bench['id']}/approve", json={})
    done = c.post(f"/api/deployments/{bench['id']}/execute").json()
    assert not any(e["message"].startswith("Checked") for e in done["events"])


def test_the_bfws_base_and_site_files_are_read_together_and_nothing_found_is_said(
        env, monkeypatch):
    # D-148: files not loaded by UNDM: the newest complete file and the newest site file. When
    # neither check shows what drops the request, how to see where it stops on the BFW.
    c, _ = env
    pid, fw, sw, _ = make_system(c)
    give_network_addresses(c, fw, sw)
    pc_at(monkeypatch, PC_AT_PORT1)
    assert c.post(f"/api/devices/{fw}/configs/import", json={
        "filename": "abc-fw-base.conf", "text": TWO_SIDED_BFW}).status_code == 201
    site = TFTP_POLICY  # a script: no backup header, the services come from the base file
    imported = c.post(f"/api/devices/{fw}/configs/import", json={
        "filename": "abc-fw-site.txt", "text": site}).json()
    assert imported["inspection"]["apply_mode"] == "merge", imported
    got = c.post(f"/api/projects/{pid}/troubleshoot/transfer-check",
                 json={"device_id": sw}).json()
    bfw = got["bfw"]
    assert (bfw["outcome"], bfw["policy"]) == ("allowed", "7"), bfw
    assert bfw["files"] == ["abc-fw-base.conf", "abc-fw-site.txt"]
    assert "In abc-fw's files abc-fw-base.conf, abc-fw-site.txt (not loaded by UNDM" in bfw["text"]
    summary = got["summary"]
    assert summary.startswith("Neither check shows what drops the request.")
    assert f"diagnose sniffer packet any 'host {NET_SW} and port 69' 4 20 l" in summary
    assert "run this in abc-fw's SSH window" in summary


def test_a_check_that_finds_the_cause_adds_no_summary():
    from undm.services.transfer_check import event_lines

    found = {"address": NET_SW, "summary": None,
             "pc": {"outcome": "blocked", "text": "This PC's firewall drops it.",
                    "command": "New-NetFirewallRule -DisplayName \"x\""},
             "bfw": {"outcome": "allowed", "text": "policy 7 lets it through."}}
    lines = event_lines(found)
    assert [s for s, _ in lines] == ["warning", "ok"]
    assert lines[0][1].endswith("Command to copy (PowerShell as administrator): "
                                "New-NetFirewallRule -DisplayName \"x\"")
    lines = event_lines({**found, "summary": "Neither check shows what drops the request."})
    assert lines[-1] == ("warning", "Checked both: Neither check shows what drops the request.")


def test_an_explanation_that_fails_is_said_and_the_plan_still_fails():
    # D-149: the orchestrator asks the service's check only for a device at its network address
    # that never asked for its file; a check that raises is one warning line.
    from undm.domain.lifecycle import DeploymentState as S
    from undm.domain.operations import DeviceOperation
    from undm.drivers.base import ApplyMode, DeviceTarget, OperationResult
    from undm.drivers.mock.drivers import MockArubaOSSwitchDriver
    from undm.orchestration.deployment import Deployment, DeploymentOrchestrator, DeploymentTarget

    class NeverAsks(MockArubaOSSwitchDriver):
        def apply_configuration(self, config, mode):
            return OperationResult.failed(
                DeviceOperation.APPLY_CONFIGURATION, "no request", {
                    "device_output": "", "unchanged": True, "fetch_from": PC_AT_PORT1})

    asked: list[str] = []

    def explain(t):
        asked.append(t.device_id)
        raise RuntimeError("the firewall could not be read")

    def run(via):
        driver = NeverAsks(DeviceTarget("sw", NET_SW if via == "network" else BENCH_SW, None))
        target = DeploymentTarget("sw", "abc-sw-a", driver, TEAM_FILE, via=via)
        dep = Deployment("d1", [target], created_by="alice", apply_mode=ApplyMode.REPLACE)
        o = DeploymentOrchestrator(explain=explain)
        assert o.prepare(dep), [e.message for e in dep.events]
        o.approve(dep, "bob")
        return o.execute(dep), [e.message for e in dep.events]

    state, messages = run("network")
    assert state is S.FAILED and asked == ["sw"], messages
    assert "UNDM could not check why: RuntimeError: the firewall could not be read" in messages
    asked.clear()
    state, _ = run("bench")
    assert state is S.FAILED and asked == []

