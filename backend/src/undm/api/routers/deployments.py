import logging
import threading
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from undm.api.deps import ActorDep, RegistryDep, SessionDep, SettingsDep
from undm.api.routers.projects import get_project
from undm.api.schemas import (
    ApproveIn,
    CheckedIn,
    DeploymentIn,
    DeploymentOut,
    DeploymentSummary,
    DeviceStagingIn,
    FinishStagingIn,
    FirmwareDeploymentIn,
    FirstLoginIn,
    ProjectOut,
    StagingApproveIn,
    StagingIndexOut,
    StagingPlanIn,
    StagingPlanOut,
)
from undm.db.models import DeploymentRecord, Device
from undm.drivers.base import ApplyMode
from undm.services.deployments import DeploymentService, StagingStep
from undm.services.errors import ConflictError, NotFoundError
from undm.services.jobs import DeploymentJobs
from undm.services.policy import Policy
from undm.services.safety_settings import effective


class LicensePlanIn(BaseModel):
    version_id: str
    via: Literal["network", "bench"] | None = None  # where it runs (D-146)


router = APIRouter(tags=["deployments"])
log = logging.getLogger("undm")


def build_service(session: Session, state: Any) -> DeploymentService:
    settings = effective(state.settings)  # switches as they are now, also for queued runs
    return DeploymentService(
        session, state.registry, Policy.from_settings(settings),
        firmware_reboot_wait=(settings.firmware_reboot_wait_attempts,
                              settings.firmware_reboot_wait_seconds),
        firmware_separate_approver=settings.firmware_require_separate_approver,
        transfer_hub=state.transfer_hub,
    )


def _svc(session: SessionDep, registry: RegistryDep, settings: SettingsDep,
         request: Request) -> DeploymentService:
    return build_service(session, request.app.state)


ServiceDep = Annotated[DeploymentService, Depends(_svc)]


def _attention(flags: dict[str, str | None], rec: DeploymentRecord) -> dict[str, Any]:
    if rec.id not in flags:
        return {}
    return {"needs_attention": flags[rec.id] is None, "attention_cleared": flags[rec.id]}


def _summaries(svc: DeploymentService, recs: list[DeploymentRecord]) -> list[DeploymentSummary]:
    flags = svc.attention(recs)
    return [DeploymentSummary.model_validate(r).model_copy(update=_attention(flags, r))
            for r in recs]


def _full(svc: DeploymentService, rec: DeploymentRecord) -> DeploymentOut:
    return DeploymentOut.model_validate(rec).model_copy(
        update=_attention(svc.attention([rec]), rec))


@router.get("/api/deployments", response_model=list[DeploymentSummary])
def list_all_deployments(session: SessionDep, svc: ServiceDep,
                         limit: int = Query(50, ge=1, le=500),
                         state: str | None = None) -> list[DeploymentSummary]:
    q = select(DeploymentRecord).order_by(DeploymentRecord.created_at.desc()).limit(limit)
    if state:
        q = q.where(DeploymentRecord.state == state)
    return _summaries(svc, list(session.scalars(q)))


@router.get("/api/projects/{project_id}/deployments", response_model=list[DeploymentSummary])
def list_deployments(project_id: str, session: SessionDep,
                     svc: ServiceDep) -> list[DeploymentSummary]:
    get_project(session, project_id)
    return _summaries(svc, list(session.scalars(
        select(DeploymentRecord).where(DeploymentRecord.project_id == project_id)
        .order_by(DeploymentRecord.created_at.desc()))))


@router.post("/api/projects/{project_id}/deployments", response_model=DeploymentOut,
             status_code=status.HTTP_201_CREATED)
def create_deployment(project_id: str, body: DeploymentIn, session: SessionDep,
                      svc: ServiceDep, actor: ActorDep) -> DeploymentRecord:
    get_project(session, project_id)
    return svc.create(
        project_id, body.device_ids, actor, dry_run=body.dry_run, apply_mode=body.apply_mode,
        config_versions=body.config_versions, secrets=body.secrets,
        credentials_after=body.credentials_after, via=body.via)


@router.post("/api/devices/{device_id}/web-certificate/forget")
def forget_web_certificate(device_id: str, svc: ServiceDep, actor: ActorDep) -> dict[str, str]:
    """Forget the device's web certificate as first seen (D-150), e.g. after the unit was
    replaced: the next upload through its web page keeps the one it shows then. Audited."""
    device = svc.forget_web_pin(device_id, actor)
    return {"device_id": device.id, "status": "forgotten"}


@router.post("/api/devices/{device_id}/restart-plan", response_model=DeploymentOut,
             status_code=status.HTTP_201_CREATED)
def create_restart_plan(device_id: str, session: SessionDep, svc: ServiceDep,
                        actor: ActorDep) -> DeploymentOut:
    """A plan that restarts one device (D-099): previewed now, then approved and run."""
    device = session.get(Device, device_id)
    if device is None:
        raise NotFoundError("Device not found")
    return _full(svc, svc.create_restart(device.project_id, device_id, actor))


@router.post("/api/devices/{device_id}/license", status_code=status.HTTP_201_CREATED)
def upload_license(device_id: str, file: Annotated[UploadFile, File()], session: SessionDep,
                   svc: ServiceDep, actor: ActorDep) -> dict[str, str]:
    """Keep the team's license file for this device (D-100); its content is never returned."""
    device = session.get(Device, device_id)
    if device is None:
        raise NotFoundError("Device not found")
    v = svc.store_license(device, file.filename or "license.lic", file.file.read(1_000_001),
                          actor)
    return {"id": v.id, "filename": v.reference, "sha256": v.sha256}


@router.post("/api/devices/{device_id}/license-plan", response_model=DeploymentOut,
             status_code=status.HTTP_201_CREATED)
def create_license_plan(device_id: str, body: LicensePlanIn, session: SessionDep,
                        svc: ServiceDep, actor: ActorDep) -> DeploymentOut:
    """A plan that loads a stored license file on the device (D-100)."""
    device = session.get(Device, device_id)
    if device is None:
        raise NotFoundError("Device not found")
    return _full(svc, svc.create_license(device.project_id, device_id, body.version_id, actor,
                                         via=body.via))


@router.get("/api/deployments/{deployment_id}", response_model=DeploymentOut)
def read_deployment(deployment_id: str, svc: ServiceDep) -> DeploymentOut:
    return _full(svc, svc.get(deployment_id))


@router.delete("/api/deployments/{deployment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_deployment(deployment_id: str, svc: ServiceDep, actor: ActorDep,
                      request: Request) -> None:
    """Delete a plan that is not running (a staging step deletes its whole staging plan)."""
    svc.delete(deployment_id, actor, request.app.state.deployment_jobs)


@router.post("/api/deployments/{deployment_id}/checked", response_model=DeploymentOut)
def mark_checked(deployment_id: str, body: CheckedIn, svc: ServiceDep,
                 actor: ActorDep) -> DeploymentOut:
    """Record that a person checked the device(s) of a plan that needs attention (D-088).
    The plan's state stays; it no longer waits on the Home page."""
    rec = svc.mark_checked(deployment_id, actor, body.note)
    svc.s.flush()
    return _full(svc, rec)


@router.post("/api/deployments/{deployment_id}/approve", response_model=DeploymentOut)
def approve(deployment_id: str, svc: ServiceDep, actor: ActorDep,
            body: ApproveIn | None = None) -> DeploymentRecord:
    body = body or ApproveIn()
    return svc.approve(
        deployment_id, actor, body.window_start, body.window_end)


@router.post("/api/projects/{project_id}/firmware-upgrades", response_model=DeploymentOut,
             status_code=status.HTTP_201_CREATED, tags=["firmware"])
def create_firmware_deployment(project_id: str, body: FirmwareDeploymentIn,
                               session: SessionDep, svc: ServiceDep,
                               actor: ActorDep) -> DeploymentRecord:
    get_project(session, project_id)
    return svc.create_firmware(
        project_id, body.device_ids, body.image_id, actor, dry_run=body.dry_run,
        allow_downgrade=body.allow_downgrade, also_secondary=body.also_secondary, via=body.via)


def _run_in_background(state: Any, deployment_id: str, actor: str, signal: Any) -> None:
    jobs: DeploymentJobs = state.deployment_jobs
    try:
        with state.session_factory() as session:
            svc = build_service(session, state)
            try:
                svc.execute(deployment_id, actor, stop=signal)
            except Exception as e:  # noqa: BLE001 - recorded on the plan, not lost in a thread
                log.exception("background deployment run failed",
                              extra={"ctx": {"deployment": deployment_id}})
                session.rollback()
                svc.record_run_error(deployment_id, actor, str(e) or type(e).__name__)
    finally:
        jobs.release(deployment_id)


@router.post("/api/deployments/{deployment_id}/execute", response_model=DeploymentOut)
def execute(deployment_id: str, svc: ServiceDep, actor: ActorDep, request: Request,
            background: Annotated[bool, Query()] = False) -> DeploymentRecord:
    """Run an approved plan. ``background=true`` returns at once and the run continues on
    the server (the page follows its events); otherwise the call returns when it ends."""
    jobs: DeploymentJobs = request.app.state.deployment_jobs
    signal = jobs.claim(deployment_id)
    if signal is None:
        raise ConflictError("This plan is already running")
    if not background:
        try:
            return svc.execute(deployment_id, actor, stop=signal)
        finally:
            jobs.release(deployment_id)
    try:
        rec = svc.check_can_execute(deployment_id)
    except Exception:
        jobs.release(deployment_id)
        raise
    threading.Thread(target=_run_in_background, name=f"deployment-{deployment_id[:8]}",
                     args=(request.app.state, deployment_id, actor, signal),
                     daemon=True).start()
    return rec


@router.post("/api/deployments/{deployment_id}/stop", response_model=DeploymentOut)
def stop(deployment_id: str, svc: ServiceDep, actor: ActorDep,
         request: Request) -> DeploymentRecord:
    """Stop a running deployment at its next safe point (see StopSignal)."""
    return svc.request_stop(deployment_id, actor, request.app.state.deployment_jobs)


@router.post("/api/deployments/{deployment_id}/cancel", response_model=DeploymentOut)
def cancel(deployment_id: str, svc: ServiceDep, actor: ActorDep) -> DeploymentRecord:
    return svc.cancel(deployment_id, actor)


# -- staging plans (D-071): base file, then site file, as one plan --------------------------
def _staging(staging_id: str, steps: list[DeploymentRecord]) -> dict[str, Any]:
    return {"staging_id": staging_id, "steps": steps}


@router.post("/api/projects/{project_id}/staging-plans", response_model=StagingPlanOut,
             status_code=status.HTTP_201_CREATED)
def create_staging_plan(project_id: str, body: StagingPlanIn, session: SessionDep,
                        svc: ServiceDep, actor: ActorDep) -> dict[str, Any]:
    get_project(session, project_id)
    steps = svc.create_staging(
        project_id, body.device_id, actor, base_version_id=body.base_version_id,
        site_version_id=body.site_version_id,
        credential_after_ref_id=body.credential_after_ref_id, secrets=body.secrets,
        first_login=body.first_login, reopen=body.reopen_system, via=body.via)
    return _staging(str(steps[0].staging_id), steps)


@router.post("/api/projects/{project_id}/first-login", response_model=DeploymentOut,
             status_code=status.HTTP_201_CREATED)
def create_first_login(project_id: str, body: FirstLoginIn, session: SessionDep,
                       svc: ServiceDep, actor: ActorDep) -> DeploymentRecord:
    """Plan the first login on a new unit: set the device's login (D-073)."""
    get_project(session, project_id)
    return svc.create_first_login(project_id, body.device_id, actor)


@router.post("/api/projects/{project_id}/device-staging", response_model=StagingPlanOut,
             status_code=status.HTTP_201_CREATED)
def create_device_staging(project_id: str, body: DeviceStagingIn, session: SessionDep,
                          svc: ServiceDep, actor: ActorDep) -> dict[str, Any]:
    """Any sequence of first login, firmware and file steps for one device (D-085)."""
    get_project(session, project_id)
    steps = [StagingStep(
        kind=s.kind, image_id=s.image_id, allow_downgrade=s.allow_downgrade,
        also_secondary=s.also_secondary, version_id=s.version_id,
        apply_mode=ApplyMode(s.apply_mode) if s.apply_mode else None,
        credential_after_ref_id=s.credential_after_ref_id, secrets=s.secrets or None,
        other_device_id=s.other_device_id, address=s.address)
        for s in body.steps]
    made = svc.create_device_staging(project_id, body.device_id, actor, steps)
    return _staging(str(made[0].staging_id), made)


@router.post("/api/projects/{project_id}/finish", response_model=ProjectOut)
def finish_staging(project_id: str, body: FinishStagingIn, svc: ServiceDep,
                   actor: ActorDep) -> Any:
    """Staging of the system is finished (D-108): checked, recorded and audited."""
    return svc.finish_system(project_id, body.device_ids, actor)


@router.post("/api/projects/{project_id}/reopen", response_model=ProjectOut)
def reopen_staging(project_id: str, svc: ServiceDep, actor: ActorDep) -> Any:
    return svc.reopen_system(project_id, actor)


@router.get("/api/projects/{project_id}/staging-plans", response_model=list[StagingIndexOut])
def list_staging_plans(project_id: str, session: SessionDep,
                       svc: ServiceDep) -> list[StagingIndexOut]:
    """Every staging plan of a system, newest first, with its device and step states."""
    get_project(session, project_id)
    return [StagingIndexOut(staging_id=sid, device_id=device, created_at=steps[0].created_at,
                            kinds=[r.kind for r in steps], states=[r.state for r in steps])
            for sid, device, steps in svc.project_stagings(project_id)]


@router.get("/api/staging-plans/{staging_id}", response_model=StagingPlanOut)
def read_staging_plan(staging_id: str, svc: ServiceDep) -> dict[str, Any]:
    return _staging(staging_id, svc.staging_steps(staging_id))


@router.post("/api/staging-plans/{staging_id}/approve", response_model=StagingPlanOut)
def approve_staging_plan(staging_id: str, svc: ServiceDep, actor: ActorDep,
                         body: StagingApproveIn | None = None) -> dict[str, Any]:
    window = body or StagingApproveIn()
    return _staging(staging_id, svc.approve_staging(staging_id, actor, window.window_start,
                                                    window.window_end))


def _run_staging(state: Any, staging_id: str, actor: str, signal: Any) -> None:
    """Each step that has not succeeded yet, in order; a step that does not succeed ends
    the plan and the later steps are cancelled with the reason."""
    jobs: DeploymentJobs = state.deployment_jobs
    with state.session_factory() as session:
        svc = build_service(session, state)
        for rec in svc.staging_steps(staging_id):
            if rec.state == "succeeded":
                continue
            step, dep_id = rec.staging_step or 0, rec.id
            if signal.is_set():
                svc.cancel_rest_of_staging(staging_id, step - 1, actor,
                                           f"stopped by {signal.by} before step {step}")
                return
            if jobs.claim(dep_id, signal) is None:
                return
            try:
                svc.execute(dep_id, actor, stop=signal)
            except Exception as e:  # noqa: BLE001 - recorded on the plan, not lost in a thread
                log.exception("staging step failed", extra={"ctx": {"deployment": dep_id}})
                session.rollback()
                svc.record_run_error(dep_id, actor, str(e) or type(e).__name__)
            finally:
                jobs.release(dep_id)
            session.expire_all()
            done = svc.get(dep_id)
            if done.state != "succeeded":
                svc.cancel_rest_of_staging(
                    staging_id, step, actor,
                    f"step {step} ended {done.state.replace('_', ' ')}")
                return


@router.post("/api/staging-plans/{staging_id}/execute", response_model=StagingPlanOut)
def execute_staging_plan(staging_id: str, svc: ServiceDep, actor: ActorDep,
                         request: Request,
                         background: Annotated[bool, Query()] = True) -> dict[str, Any]:
    """Run the approved steps in order (in the background by default; the page follows)."""
    state = request.app.state
    jobs: DeploymentJobs = state.deployment_jobs
    steps = svc.check_staging_can_start(staging_id)
    if any(jobs.is_running(r.id) for r in steps):
        raise ConflictError("This staging plan is already running")
    from undm.orchestration.deployment import StopSignal
    signal = StopSignal()
    if not background:
        _run_staging(state, staging_id, actor, signal)
        svc.s.expire_all()
        return _staging(staging_id, svc.staging_steps(staging_id))
    threading.Thread(target=_run_staging, name=f"staging-{staging_id[:8]}",
                     args=(state, staging_id, actor, signal), daemon=True).start()
    return _staging(staging_id, steps)


@router.post("/api/staging-plans/{staging_id}/stop", response_model=StagingPlanOut)
def stop_staging_plan(staging_id: str, svc: ServiceDep, actor: ActorDep,
                      request: Request) -> dict[str, Any]:
    """Stop the step that is running; the later steps then do not run."""
    jobs: DeploymentJobs = request.app.state.deployment_jobs
    running = [r for r in svc.staging_steps(staging_id) if jobs.is_running(r.id)]
    if not running:
        raise ConflictError("No step of this staging plan is running")
    for rec in running:
        svc.request_stop(rec.id, actor, jobs)
    return _staging(staging_id, svc.staging_steps(staging_id))
