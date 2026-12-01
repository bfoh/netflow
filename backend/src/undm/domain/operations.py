"""Device operations and their impact classification.

Informed by the TNDM reference workflow (see
docs/reference-analysis/tndm-screenshot-catalog.md, SC-03/SC-04), where
disruptive actions are hidden behind an explicit "enable impacting actions"
switch. UNDM makes impact a property of every operation so that the API, the
orchestrator and the UI apply the same rule.
"""

from enum import StrEnum


class Impact(StrEnum):
    READ_ONLY = "read_only"  # cannot change device state
    IMPACTING = "impacting"  # changes configuration, firmware, credentials or availability


class DeviceOperation(StrEnum):
    GET_FACTS = "get_facts"
    CHECK_REACHABILITY = "check_reachability"
    GET_RUNNING_CONFIGURATION = "get_running_configuration"
    BACKUP_CONFIGURATION = "backup_configuration"
    GET_FIRMWARE_INFORMATION = "get_firmware_information"
    APPLY_CONFIGURATION = "apply_configuration"
    SAVE_CONFIGURATION = "save_configuration"
    ROLLBACK_CONFIGURATION = "rollback_configuration"
    STAGE_FIRMWARE = "stage_firmware"
    # Write the image into the secondary (backup) image slot as well; boot choice unchanged.
    STAGE_FIRMWARE_SECONDARY = "stage_firmware_secondary"
    INSTALL_FIRMWARE = "install_firmware"
    ROLLBACK_FIRMWARE = "rollback_firmware"
    REBOOT = "reboot"
    PROVISION_FACTORY_DEFAULT = "provision_factory_default"
    SET_CREDENTIALS = "set_credentials"
    CREATE_CHECKPOINT = "create_checkpoint"
    # From the device to one address (D-128): read-only, but they take a target, so they
    # have their own endpoint instead of the plain operations one.
    PING = "ping"
    TRACEROUTE = "traceroute"
    # What management services it offers (D-130): read-only; the NETCONF reading needs a
    # login chosen by a person, so both have their own endpoint.
    DISCOVER_SERVICES = "discover_services"
    NETCONF_HELLO = "netconf_hello"


#: What each operation does, in the words people read (D-142): messages never show the
#: internal names above.
OPERATION_WORDS: dict[DeviceOperation, str] = {
    DeviceOperation.GET_FACTS: "read its information",
    DeviceOperation.CHECK_REACHABILITY: "test its connection",
    DeviceOperation.GET_RUNNING_CONFIGURATION: "read its configuration",
    DeviceOperation.BACKUP_CONFIGURATION: "back it up",
    DeviceOperation.GET_FIRMWARE_INFORMATION: "read its firmware version",
    DeviceOperation.APPLY_CONFIGURATION: "load a file",
    DeviceOperation.SAVE_CONFIGURATION: "save its configuration",
    DeviceOperation.ROLLBACK_CONFIGURATION: "put its configuration back",
    DeviceOperation.STAGE_FIRMWARE: "copy a firmware image to it",
    DeviceOperation.STAGE_FIRMWARE_SECONDARY: "copy a firmware image to its backup slot",
    DeviceOperation.INSTALL_FIRMWARE: "install firmware",
    DeviceOperation.ROLLBACK_FIRMWARE: "go back to its earlier firmware",
    DeviceOperation.REBOOT: "restart it",
    DeviceOperation.PROVISION_FACTORY_DEFAULT: "set up a new unit",
    DeviceOperation.SET_CREDENTIALS: "set its password",
    DeviceOperation.CREATE_CHECKPOINT: "save a restore point",
    DeviceOperation.PING: "ping from it",
    DeviceOperation.TRACEROUTE: "run a traceroute from it",
    DeviceOperation.DISCOVER_SERVICES: "find its management services",
    DeviceOperation.NETCONF_HELLO: "read its NETCONF greeting",
}


def operation_words(op: DeviceOperation) -> str:
    return OPERATION_WORDS.get(op, op.value.replace("_", " "))


IMPACT: dict[DeviceOperation, Impact] = {
    DeviceOperation.GET_FACTS: Impact.READ_ONLY,
    DeviceOperation.CHECK_REACHABILITY: Impact.READ_ONLY,
    DeviceOperation.GET_RUNNING_CONFIGURATION: Impact.READ_ONLY,
    DeviceOperation.BACKUP_CONFIGURATION: Impact.READ_ONLY,
    DeviceOperation.GET_FIRMWARE_INFORMATION: Impact.READ_ONLY,
    DeviceOperation.APPLY_CONFIGURATION: Impact.IMPACTING,
    DeviceOperation.SAVE_CONFIGURATION: Impact.IMPACTING,
    DeviceOperation.ROLLBACK_CONFIGURATION: Impact.IMPACTING,
    DeviceOperation.STAGE_FIRMWARE: Impact.IMPACTING,
    DeviceOperation.STAGE_FIRMWARE_SECONDARY: Impact.IMPACTING,
    DeviceOperation.INSTALL_FIRMWARE: Impact.IMPACTING,
    DeviceOperation.ROLLBACK_FIRMWARE: Impact.IMPACTING,
    DeviceOperation.REBOOT: Impact.IMPACTING,
    DeviceOperation.PROVISION_FACTORY_DEFAULT: Impact.IMPACTING,
    DeviceOperation.SET_CREDENTIALS: Impact.IMPACTING,
    DeviceOperation.CREATE_CHECKPOINT: Impact.IMPACTING,
    DeviceOperation.PING: Impact.READ_ONLY,
    DeviceOperation.TRACEROUTE: Impact.READ_ONLY,
    DeviceOperation.DISCOVER_SERVICES: Impact.READ_ONLY,
    DeviceOperation.NETCONF_HELLO: Impact.READ_ONLY,
}


def impact_of(operation: DeviceOperation) -> Impact:
    return IMPACT[operation]


def is_impacting(operation: DeviceOperation) -> bool:
    return IMPACT[operation] is Impact.IMPACTING
