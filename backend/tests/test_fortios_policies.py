"""What a FortiGate's files say about a device starting TFTP towards this PC (D-147).

SYNTHETIC FortiOS files: fictional names, RFC 5737 addresses. This PC is on port1
(192.0.2.0/24), the device on port2 (198.51.100.0/24); port3 leads to 203.0.113.0/24 by a
static route."""

from undm.drivers.fortinet.policies import path_verdict

PC, DEVICE, ROUTED = "192.0.2.50", "198.51.100.21", "203.0.113.9"

BASE = """#config-version=FG101F-7.4.0-FW-build0000:opmode=0:vdom=0:user=admin
config system interface
    edit "port1"
        set ip 192.0.2.1 255.255.255.0
    next
    edit "port2"
        set ip 198.51.100.1 255.255.255.0
    next
    edit "port3"
        set ip 192.0.2.129 255.255.255.252
    next
end
config firewall address
    edit "all"
    next
    edit "abc-devices"
        set subnet 198.51.100.0 255.255.255.0
    next
    edit "abc-pc-range"
        set type iprange
        set start-ip 192.0.2.40
        set end-ip 192.0.2.60
    next
    edit "abc-elsewhere"
        set subnet 203.0.113.0 255.255.255.0
    next
end
config firewall service custom
    edit "ALL"
        set protocol IP
    next
    edit "TFTP"
        set udp-portrange 69
    next
    edit "SSH"
        set tcp-portrange 22
    next
end
config router static
    edit 1
        set dst 203.0.113.0 255.255.255.0
        set device "port3"
    next
end
"""


OBJECTS = "config firewall address" + BASE.split("config firewall address", 1)[1]  # per VDOM


def policy(pid, src, dst, service="TFTP", *, action="accept", srcaddr="all", dstaddr="all",
           extra=""):
    return (f'config firewall policy\n    edit {pid}\n        set name "abc-{pid}"\n'
            f'        set srcintf "{src}"\n        set dstintf "{dst}"\n'
            f'        set srcaddr "{srcaddr}"\n        set dstaddr "{dstaddr}"\n'
            f'        set action {action}\n        set schedule "always"\n'
            f'        set service "{service}"\n{extra}    next\nend\n')


def test_no_policy_in_the_devices_direction_is_denied():
    # The policy that lets this PC reach the device (SSH) does not let the device start TFTP.
    v = path_verdict([BASE + policy(1, "port1", "port2", "SSH")], DEVICE, PC)
    assert v.outcome == "denied" and v.policy is None
    assert "no policy lets port2 → port1 through for UDP 69 (TFTP)" in v.text
    assert "a policy is needed in this direction" in v.text


def test_a_policy_with_the_tftp_service_lets_it_through():
    v = path_verdict([BASE + policy(7, "port2", "port1")], DEVICE, PC)
    assert (v.outcome, v.policy, v.translated) == ("allowed", "7", False)
    assert 'policy 7 "abc-7" lets port2 → port1 through for UDP 69 (TFTP)' in v.text
    assert any("first matching policy" in n for n in v.notes)


def test_all_is_read_as_every_protocol_and_said_so():
    v = path_verdict([BASE + policy(3, "port2", "port1", "ALL")], DEVICE, PC)
    assert v.outcome == "allowed"
    assert any("protocol IP number 0, read as every protocol" in n for n in v.notes)


def test_a_custom_range_and_a_service_group_count():
    ranged = BASE + ('config firewall service custom\n    edit "abc-low-udp"\n'
                     '        set udp-portrange 60-70:1024-65535\n    next\nend\n')
    assert path_verdict([ranged + policy(4, "port2", "port1", "abc-low-udp")],
                        DEVICE, PC).outcome == "allowed"
    grouped = BASE + ('config firewall service group\n    edit "abc-files"\n'
                      '        set member "SSH" "TFTP"\n    next\nend\n')
    assert path_verdict([grouped + policy(5, "port2", "port1", "abc-files")],
                        DEVICE, PC).outcome == "allowed"
    assert path_verdict([BASE + policy(6, "port2", "port1", "SSH")], DEVICE, PC).outcome \
        == "denied"


def test_the_first_matching_policy_decides_and_a_disabled_one_is_skipped():
    deny_first = BASE + policy(9, "port2", "port1", action="deny") \
        + policy(10, "port2", "port1")
    v = path_verdict([deny_first], DEVICE, PC)
    assert (v.outcome, v.policy) == ("denied", "9")
    off = "        set status disable\n"
    disabled = BASE + policy(9, "port2", "port1", action="deny", extra=off) \
        + policy(10, "port2", "port1")
    assert path_verdict([disabled], DEVICE, PC).policy == "10"


def test_source_nat_is_named_as_the_reason_undm_refuses_it():
    v = path_verdict([BASE + policy(11, "port2", "port1", extra="        set nat enable\n")],
                     DEVICE, PC)
    assert v.outcome == "allowed" and v.translated
    assert "translates the source address (nat enable)" in v.text


def test_addresses_ranges_zones_and_static_routes():
    objects = BASE + policy(12, "port2", "port1", srcaddr="abc-devices", dstaddr="abc-pc-range")
    assert path_verdict([objects], DEVICE, PC).outcome == "allowed"
    assert path_verdict([objects], DEVICE, "192.0.2.70").outcome == "denied"  # out of range
    zoned = BASE + ('config system zone\n    edit "abc-inside"\n'
                    '        set interface "port2" "port3"\n    next\nend\n') \
        + policy(13, "abc-inside", "port1")
    assert path_verdict([zoned], DEVICE, PC).policy == "13"
    routed = BASE + policy(14, "port3", "port1", srcaddr="abc-elsewhere")
    v = path_verdict([routed], ROUTED, PC)
    assert (v.outcome, v.policy) == ("allowed", "14")


def test_what_undm_does_not_evaluate_is_said_not_guessed():
    vip = BASE + policy(15, "port2", "port1", dstaddr="abc-vip")
    v = path_verdict([vip], DEVICE, PC)
    assert v.outcome == "unknown" and "abc-vip" in v.text and "may match first" in v.text
    no_services = BASE.split("config firewall service custom")[0] + policy(16, "port2", "port1")
    v = path_verdict([no_services], DEVICE, PC)
    assert v.outcome == "unknown" and "predefined service" in v.text
    assert path_verdict([BASE], "198.18.0.1", PC).outcome == "unknown"  # no way to it
    assert path_verdict([BASE], "not-an-address", PC).outcome == "unknown"


def test_a_site_file_adds_its_policy_to_the_base_and_vdoms_are_read():
    site = ('config firewall policy\n    edit 20\n        set srcintf "port2"\n'
            '        set dstintf "port1"\n        set srcaddr "all"\n        set dstaddr "all"\n'
            '        set action accept\n        set service "TFTP"\n    next\nend\n')
    assert path_verdict([BASE, site], DEVICE, PC).policy == "20"
    multi = ('config global\nconfig system interface\n    edit "port1"\n        set vdom "root"\n'
             '        set ip 192.0.2.1 255.255.255.0\n    next\n    edit "port2"\n'
             '        set vdom "root"\n        set ip 198.51.100.1 255.255.255.0\n    next\nend\n'
             'end\nconfig vdom\nedit root\n' + OBJECTS + policy(21, "port2", "port1")
             + 'next\nend\n')
    v = path_verdict([multi], DEVICE, PC)
    assert (v.outcome, v.policy) == ("allowed", "21"), v.text
