"""The modem in the network over SSH: read (D-127), and its file loaded line by line (D-156).
A fake Netmiko channel replays synthetic SR OS text (fictional name, RFC 5737 addresses); no
device is contacted."""

import pytest

from undm.drivers.base import ApplyMode, Capability, Credentials, DeviceTarget
from undm.drivers.nokia.sar_console import NokiaSarConsole
from undm.drivers.nokia.sar_ssh import NokiaSarSsh
from undm.drivers.registry import default_registry

PROMPT = "\r\nA:abc-modem# "
SYSINFO = "\r\n".join([
    "", "=" * 40, "System Information", "=" * 40,
    "System Name            : abc-modem", "System Type            : 7705 SAR-Hmc",
    "System Version         : B-20.5.R1", "Last Saved Config      : cf3:\\config.cfg",
    "Changes Since Last Save: No", "=" * 40])
CONFIG = ("# TiMOS-B-20.5.R1\r\nexit all\r\nconfigure\r\n    system\r\n"
          "        name \"abc-modem\"\r\n    exit\r\nexit all\r\n")


def modem_file(address="198.51.100.31/24"):
    """A synthetic modem file: the interface UNDM reaches it through gets ``address``."""
    return "\n".join([
        "# TiMOS-B-20.5.R1", "exit all", "configure", "    system",
        '        name "abc-modem"', "    exit", "    router",
        '        interface "system"', "            address 192.0.2.1/32", "        exit",
        '        interface "mgmt"', f"            address {address}", "        exit",
        "    exit", "exit all", "admin save", ""])


class FakeChannel:
    """What Netmiko's generic (terminal server) session gives: a channel, nothing sent."""

    def __init__(self, *, prompt_at_login=True, answers=None,
                 default="MINOR: CLI Command not allowed"):
        self.sent: list[str] = []
        self.out = ("Welcome\r\n" + PROMPT) if prompt_at_login else "Welcome\r\n"
        self.answers = answers or {
            "environment no more": "", "show system information": SYSINFO,
            "admin display-config": CONFIG}
        self.default = default  # the answer to any other line
        self.closed = False

    def write_channel(self, data):
        if not data.strip():  # Enter alone: the prompt again
            self.sent.append("")
            self.out += PROMPT
            return
        for line in data.replace("\r", "\n").split("\n"):
            if not line:
                continue
            self.sent.append(line)
            if line == "logout":
                continue
            self.out += line + "\r\n" + self.answers.get(line, self.default) + PROMPT

    def read_channel(self):
        text, self.out = self.out, ""
        return text

    def disconnect(self):
        self.closed = True


@pytest.fixture
def channel(monkeypatch):
    holder = {}

    def factory(**kwargs):
        holder["kwargs"] = kwargs
        holder["conn"] = holder.get("make", FakeChannel)()
        return holder["conn"]

    monkeypatch.setattr(NokiaSarSsh, "connection_factory", staticmethod(factory))
    monkeypatch.setattr(NokiaSarSsh, "wake_timeout", 0.5)
    monkeypatch.setattr(NokiaSarSsh, "settle_time", 0.0)
    return holder


def driver():
    return NokiaSarSsh(DeviceTarget("m1", "198.51.100.31"),
                       Credentials("admin", "Example-Only-9"))


def test_it_reads_facts_with_the_documented_commands_only(channel):
    d = driver()
    assert d.connect().ok
    assert channel["kwargs"]["device_type"] == "generic"  # Netmiko sends nothing itself
    facts = d.get_device_facts()
    assert facts.ok and facts.data.hostname == "abc-modem"
    assert facts.data.model == "7705 SAR-Hmc" and facts.data.os_version == "B-20.5.R1"
    backup = d.backup_configuration()
    assert backup.ok and "configure" in backup.data.text
    d.disconnect()
    conn = channel["conn"]
    assert conn.sent == ["environment no more", "show system information",
                         "admin display-config", "logout"]
    assert conn.closed
    assert "Example-Only-9" not in repr(conn.sent)


def test_without_a_prompt_at_login_it_presses_enter_once(channel):
    channel["make"] = lambda: FakeChannel(prompt_at_login=False)
    d = driver()
    assert d.connect().ok
    assert channel["conn"].sent[:2] == ["", "environment no more"]


def loading(refuse=None):
    """A modem that accepts every line (but ``refuse``) and saves with 'admin save'."""
    answers = {"environment no more": "", "show system information": SYSINFO,
               "admin display-config": CONFIG, "admin save": "Writing file...\r\nCompleted."}
    if refuse:
        answers[refuse] = "MINOR: CLI Invalid address."
    return lambda: FakeChannel(answers=answers, default="")


def test_its_file_is_loaded_over_ssh_line_by_line_then_saved_and_checked(channel):
    channel["make"] = loading()
    d = driver()
    text = modem_file()
    assert d.check_before_apply(text, ApplyMode.MERGE) is None
    assert d.connect().ok
    applied = d.apply_configuration(text, ApplyMode.MERGE)
    assert applied.ok, applied.message
    assert "sent over SSH, each accepted" in applied.data["notes"][0]
    first = channel["conn"]
    assert first.sent[0] == "environment no more"
    assert [ln.strip() for ln in first.sent[1:]] == [
        ln.strip() for ln in text.splitlines()
        if ln.strip() and not ln.startswith("#") and ln != "admin save"]
    assert d.save_configuration().ok
    assert first.sent[-1] == "admin save"
    verified = d.verify_configuration(text, ApplyMode.MERGE)
    assert verified is not None and verified.ok, verified
    assert first.closed and channel["conn"] is not first  # logged in again
    d.disconnect()


def test_over_ssh_a_refused_line_stops_the_load_unsaved(channel):
    channel["make"] = loading(refuse="            address 198.51.100.31/24")
    d = driver()
    assert d.connect().ok
    r = d.apply_configuration(modem_file(), ApplyMode.MERGE)
    assert not r.ok and "File line 12" in r.message and "MINOR: CLI Invalid address." in r.message
    assert "admin save" not in channel["conn"].sent
    d.disconnect()


@pytest.mark.parametrize("address", ["198.51.100.40/24", "198.51.100.0/24", "198.51.100.1/16"])
def test_over_ssh_a_file_that_moves_the_address_it_is_reached_at_is_refused(channel, address):
    d = driver()
    r = d.check_before_apply(modem_file(address), ApplyMode.MERGE)
    assert r is not None and not r.ok
    assert "File line 12" in r.message and "198.51.100.31" in r.message
    assert "end the session halfway" in r.message and "console cable" in r.message
    assert "conn" not in channel  # checked before anything is sent


@pytest.mark.parametrize("address", ["198.51.100.31/24", "203.0.113.31/24"])
def test_over_ssh_a_file_that_keeps_that_address_is_accepted(channel, address):
    assert driver().check_before_apply(modem_file(address), ApplyMode.MERGE) is None


def test_over_ssh_the_login_rules_of_the_console_load_stay(channel):
    d = NokiaSarSsh(DeviceTarget("m1", "198.51.100.31"), Credentials("operator", "Example-1"))
    r = d.check_before_apply(modem_file().replace('"abc-modem"', '"abc-modem"\n'
                                                  '        password "Other-Only-1"'),
                             ApplyMode.MERGE)
    assert r is not None and not r.ok and "password" in r.message
    assert not driver().check_before_apply(CONFIG, ApplyMode.REPLACE).ok


def test_a_refused_login_says_so(monkeypatch):
    from netmiko.exceptions import NetmikoAuthenticationException

    def refuse(**kwargs):
        raise NetmikoAuthenticationException("Authentication failed.")

    monkeypatch.setattr(NokiaSarSsh, "connection_factory", staticmethod(refuse))
    r = driver().connect()
    assert not r.ok and r.diagnostics.get("login_refused") and "refused the login" in r.message


def test_network_drivers_match_their_bench_driver():
    """Every declared network driver exists, is for the same platform, is just as
    simulated or real, reaches the device (SSH or a person's portal) and changes nothing its
    bench driver does not change (D-156: the modem's file over SSH as over its console)."""
    registry = default_registry()
    declared = [(d.driver_id, registry.get(d.driver_id).network_driver_id)
                for d in registry.list() if registry.get(d.driver_id).network_driver_id]
    assert ("console.nokia.sar", "ssh.nokia.sar") in declared
    for bench, network in declared:
        b, n = registry.get(bench).info, registry.get(str(network)).info
        assert n.platform == b.platform and n.simulated == b.simulated
        assert Capability.SSH in n.capabilities or Capability.GUIDED_STAGING in n.capabilities
        changes = {Capability.CONFIGURATION_APPLY, Capability.FIRMWARE_UPGRADE,
                   Capability.RESTART, Capability.LICENSE_FILE}
        assert n.capabilities & changes <= b.capabilities
        assert registry.get(str(network)).network_driver_id is None


def test_in_the_network_the_modem_gets_its_ssh_driver(tmp_path, monkeypatch):
    import keyring
    from api_helpers import make_client
    from memory_keyring import MemoryKeyring

    from undm.db.models import Device
    from undm.services import devices as devsvc
    from undm.services import reach

    previous = keyring.get_keyring()
    keyring.set_keyring(MemoryKeyring())
    try:
        c, factory = make_client(data_dir=str(tmp_path))
        with c:
            pid = c.post("/api/projects", json={"name": "Practice B007"}).json()["id"]
            ref = c.post(f"/api/projects/{pid}/credential-refs", json={"name": "modem"}).json()
            c.put(f"/api/credential-refs/{ref['id']}/secret",
                  json={"username": "admin", "password": "Example-Only-9"})
            fw = c.post(f"/api/projects/{pid}/devices", json={
                "name": "abc-fw", "manufacturer": "Fortinet", "category": "firewall",
                "driver_id": "mock.fortinet.fortios", "management_address": "192.168.1.99"
            }).json()["id"]
            modem = c.post(f"/api/projects/{pid}/devices", json={
                "name": "abc-modem", "manufacturer": "Nokia", "category": "router",
                "driver_id": "console.nokia.sar", "environment": "lab", "console_port": "COM7",
                "credential_ref_id": ref["id"]}).json()["id"]
            with factory() as s:
                bench = devsvc.build_driver(s.get(Device, modem), default_registry())
            assert isinstance(bench, NokiaSarConsole) and not isinstance(bench, NokiaSarSsh)
            c.post(f"/api/devices/{fw}/configs/import", json={
                "filename": "abc-fw.cfg", "text": "#config-version=FG101F-7.6.5\n"
                "config system interface\n    edit \"port3\"\n"
                "        set ip 198.51.100.1 255.255.255.0\n    next\nend\n"})
            c.put(f"/api/devices/{fw}/network-address", json={"address": "198.51.100.1"})
            c.put(f"/api/devices/{modem}/network-address", json={"address": "198.51.100.31"})
            # This PC on a port of the BFW, the modem answering at its network address.
            monkeypatch.setattr(reach, "pc_address_towards", lambda target: "198.51.100.50")
            monkeypatch.setattr(reach, "answers", lambda address, port: True)
            out = c.get(f"/api/devices/{modem}").json()
            assert out["connection"]["driver_id"] == "ssh.nokia.sar"
            assert "supports_ssh" in out["connection"]["capabilities"]
            with factory() as s:
                net = devsvc.build_driver(s.get(Device, modem), default_registry())
            assert isinstance(net, NokiaSarSsh)
            assert net.target.management_address == "198.51.100.31"
            # Its file can be loaded there (D-156): the network way first, then the cable.
            with factory() as s:
                ways = reach.paths(s.get(Device, modem), default_registry(),
                                   need=Capability.CONFIGURATION_APPLY)
            assert [(w.via, w.driver_id, w.console) for w in ways] == [
                ("network", "ssh.nokia.sar", False), ("bench", "console.nokia.sar", True)]
            paths = {p["via"]: p for p in out["connection"]["paths"]}
            assert "supports_configuration_apply" in paths["network"]["capabilities"]
    finally:
        keyring.set_keyring(previous)
