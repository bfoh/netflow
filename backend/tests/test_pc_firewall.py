"""This PC's Windows firewall for a device's file request, read only (D-147).

PowerShell is never started: the tests give canned answers in the shape the script prints.
RFC 5737 addresses; fictional rule names."""

import json

import pytest

from undm.services import pc_firewall

PC, DEVICE = "192.0.2.50", "198.51.100.21"
PYTHON = r"C:\Python313\python.exe"


def answer(**over):
    data = {"adapter": "Ethernet 2", "category": "Public", "profile": "Public", "enabled": "True",
            "default_inbound": "NotConfigured", "allow_inbound_rules": "NotConfigured",
            "program": PYTHON, "rules": []}
    data.update(over)
    return data


def rule(name, action="Allow", profile="Any", program=PYTHON, protocol="UDP", ports=("Any",),
         local=("Any",), remote=("Any",)):
    return {"name": name, "action": action, "profile": profile, "program": program,
            "protocol": protocol, "local_port": list(ports), "local_address": list(local),
            "remote_address": list(remote)}


def run(monkeypatch, data):
    seen = {}

    def fake(argv, timeout):
        seen["argv"] = argv
        return "WARNING: something\n" + json.dumps(data)

    monkeypatch.setattr(pc_firewall, "runner", fake)
    return pc_firewall.check(PC, DEVICE), seen


def test_no_rule_on_the_adapters_profile_is_blocked_with_a_command_to_copy(monkeypatch):
    # Python allowed on Private only, the adapter towards the BFW is Public.
    r, seen = run(monkeypatch, answer(rules=[rule("python", profile="Private")]))
    assert r.outcome == "blocked" and r.profile == "Public" and r.adapter == "Ethernet 2"
    assert "no inbound rule lets UDP 69 reach UNDM" in r.text and "Public profile" in r.text
    assert r.command == ('New-NetFirewallRule -DisplayName "UNDM file server (TFTP)" -Direction '
                         f'Inbound -Action Allow -Protocol UDP -LocalPort 69 -Program "{PYTHON}" '
                         f"-Profile Public -LocalAddress {PC} -RemoteAddress {DEVICE}")
    argv = seen["argv"]
    assert argv[0].lower().endswith(r"system32\windowspowershell\v1.0\powershell.exe")
    assert argv[1:4] == ["-NoProfile", "-NonInteractive", "-Command"]
    assert f"-IPAddress '{PC}'" in argv[4] and "-PolicyStore ActiveStore" in argv[4]


def test_a_block_rule_wins_over_an_allow_rule(monkeypatch):
    r, _ = run(monkeypatch, answer(rules=[rule("python", profile="Public"),
                                          rule("python", action="Block", profile="Public")]))
    assert r.outcome == "blocked" and r.rules == ("python",) and r.command is None
    assert "a block rule wins over allow rules" in r.text


def test_an_allow_rule_by_program_or_by_port_lets_it_in(monkeypatch):
    r, _ = run(monkeypatch, answer(rules=[rule("python", profile="Private, Public")]))
    assert r.outcome == "allowed" and r.rules == ("python",)
    r, _ = run(monkeypatch, answer(rules=[rule("abc-tftp", program="Any", ports=("69",),
                                               remote=("198.51.100.0/24",))]))
    assert r.outcome == "allowed"
    r, _ = run(monkeypatch, answer(rules=[rule("abc-other", program="Any", ports=("161-162",))]))
    assert r.outcome == "blocked"  # another port
    r, _ = run(monkeypatch, answer(rules=[rule("abc-far", remote=("203.0.113.0/24",))]))
    assert r.outcome == "blocked"  # another remote network


def test_off_and_shields_up_and_default_allow(monkeypatch):
    assert run(monkeypatch, answer(enabled="False"))[0].outcome == "off"
    r, _ = run(monkeypatch, answer(allow_inbound_rules="False", rules=[rule("python")]))
    assert r.outcome == "blocked" and "ignores all inbound rules" in r.text
    assert run(monkeypatch, answer(default_inbound="Allow"))[0].outcome == "allowed"


def test_a_keyword_undm_does_not_evaluate_is_said(monkeypatch):
    r, _ = run(monkeypatch, answer(rules=[rule("python", remote=("LocalSubnet",))]))
    assert r.outcome == "unknown" and r.rules == ("python",) and "LocalSubnet" in r.text


def test_powershell_errors_and_odd_answers_are_reported(monkeypatch):
    r, _ = run(monkeypatch, {"error": "No matching MSFT_NetIPAddress objects found"})
    assert r.outcome == "unknown" and "No matching" in r.text
    monkeypatch.setattr(pc_firewall, "runner", lambda argv, timeout: "nothing useful")
    assert pc_firewall.check(PC, DEVICE).outcome == "unknown"


def test_only_checked_values_go_into_the_script(monkeypatch):
    assert pc_firewall.check("192.0.2.50'; Remove-Item C:\\", DEVICE).outcome == "unknown"
    assert pc_firewall.check(PC, "not-an-address").outcome == "unknown"
    with pytest.raises(ValueError):
        pc_firewall.script("x", DEVICE, 1)


def test_elsewhere_than_windows_nothing_is_started(monkeypatch):
    monkeypatch.setattr(pc_firewall, "runner", pc_firewall._run)
    monkeypatch.setattr(pc_firewall.os, "name", "posix")
    r = pc_firewall.check(PC, DEVICE)
    assert r.outcome == "not_here" and "Windows" in r.text
