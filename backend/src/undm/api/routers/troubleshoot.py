"""Ping and traceroute for troubleshooting after staging (D-128)."""

from typing import Any

from fastapi import APIRouter

from undm.api.deps import ActorDep, RegistryDep, SessionDep, SettingsDep
from undm.api.routers.projects import get_project
from undm.api.schemas import CheckAllIn, TransferCheckIn, TroubleshootIn
from undm.db.models import Device
from undm.services import audit, transfer_check
from undm.services import troubleshoot as svc
from undm.services.errors import NotFoundError
from undm.services.policy import Policy

router = APIRouter(prefix="/api/projects/{project_id}/troubleshoot", tags=["troubleshoot"])


@router.post("/ping")
def ping(project_id: str, body: TroubleshootIn, session: SessionDep, registry: RegistryDep,
         settings: SettingsDep, actor: ActorDep) -> dict[str, Any]:
    """Ping one address from this PC or a device of the system. Audited."""
    return svc.ping(session, get_project(session, project_id), registry, actor,
                    source=body.source, target=body.target, count=body.count,
                    policy=Policy.from_settings(settings))


@router.post("/traceroute")
def traceroute(project_id: str, body: TroubleshootIn, session: SessionDep,
               registry: RegistryDep, settings: SettingsDep, actor: ActorDep) -> dict[str, Any]:
    """The hops to one address from this PC or a device of the system. Audited."""
    return svc.traceroute(session, get_project(session, project_id), registry, actor,
                          source=body.source, target=body.target,
                          policy=Policy.from_settings(settings))


@router.post("/check-all")
def check_all(project_id: str, body: CheckAllIn, session: SessionDep, registry: RegistryDep,
              settings: SettingsDep, actor: ActorDep) -> list[dict[str, Any]]:
    """Every device of the system at the address UNDM uses: two echoes and its management
    port. Only the system's own addresses. Audited."""
    return svc.check_all(session, get_project(session, project_id), registry, actor,
                         source=body.source, policy=Policy.from_settings(settings))


@router.post("/transfer-check")
def check_transfer(project_id: str, body: TransferCheckIn, session: SessionDep,
                   registry: RegistryDep, actor: ActorDep) -> dict[str, Any]:
    """Why the device's request for a file may not reach UNDM at its network address: this
    PC's firewall and the policies in the BFW's files (D-147). Read only. Audited."""
    project = get_project(session, project_id)
    device = session.get(Device, body.device_id)
    if device is None or device.project_id != project.id:
        raise NotFoundError("Device not found in this system")
    result = transfer_check.check(session, device, registry)
    audit.record(session, actor, "troubleshoot.transfer_check", "device", device.id, details={
        "pc": result["pc"]["outcome"], "bfw": result["bfw"]["outcome"]})
    return result
