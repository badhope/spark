"""FastAPI enterprise control plane (/api/v1).

This is a new surface: it does not replace the existing local Web UI. It
provides the tenancy/project/task/artifact/audit API that later office and
business workbenches build on. Local/dev uses SQLite + dev auth; enterprise
uses PostgreSQL + Keycloak by configuration.
"""

from __future__ import annotations

import hashlib
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from spark.config import SparkConfig, load_config
from spark.control.agent_runner import ControlAgentRunner
from spark.control.ai import OfficeAssistant
from spark.control.artifacts import LocalArtifactStore
from spark.control.audio import MAX_AUDIO_BYTES, AudioTranscriber
from spark.control.auth import AuthContext, get_auth
from spark.control.authz import CasbinAuthorizer
from spark.control.branding import brand_from_settings
from spark.control.db import Database
from spark.control.documents import (
    MAX_FILE_BYTES,
    SUPPORTED_SUFFIXES,
    DocumentIngestor,
)
from spark.control.email_imap import ImapConnector
from spark.control.gateway import ModelGateway
from spark.control.models import (
    AgentQuota,
    AgentSession,
    AgentUsage,
    Artifact,
    AuditEvent,
    Organization,
    Project,
    Task,
    Tenant,
)
from spark.control.office import MeetingMinutesService
from spark.control.office_ui import OFFICE_HTML
from spark.control.report import ReportService
from spark.control.schemas import (
    AgentSessionCreate,
    AgentSessionOut,
    ArtifactCreate,
    ArtifactOut,
    AuditOut,
    BrandOut,
    DocumentExtractRequest,
    DocumentOut,
    FetchedEmailOut,
    GatewayStatusOut,
    HealthOut,
    ImapFetchOut,
    ImapFetchRequest,
    LeaseOut,
    LeaseRequest,
    MeetingCreate,
    MeetingListItem,
    MeetingOut,
    MeOut,
    ProjectCreate,
    ProjectOut,
    QuotaOut,
    ReportCreate,
    ReportListItem,
    ReportOut,
    TaskCreate,
    TaskOut,
    TaskRunOut,
    TaskRunRequest,
    TenantCreate,
    TenantOut,
    TranscriptOut,
)
from spark.control.settings import ControlSettings
from spark.store import SessionStore


def _get_session(request: Request):
    db: Database = request.app.state.db
    with db.session() as session:
        yield session


def _require(obj: str, act: str):
    def dependency(
        request: Request,
        auth: Annotated[AuthContext, Depends(get_auth)],
    ) -> AuthContext:
        authorizer: CasbinAuthorizer = request.app.state.authorizer
        if not authorizer.authorize(auth, obj, act):
            raise HTTPException(
                status_code=403,
                detail=f"missing permission: {obj}:{act}",
            )
        return auth

    return dependency


def _audit(
    session: Session,
    auth: AuthContext,
    action: str,
    resource: str,
    *,
    decision: str = "allow",
    **meta: Any,
) -> None:
    session.add(
        AuditEvent(
            tenant_id=auth.tenant_id,
            actor=auth.subject,
            action=action,
            resource=resource,
            decision=decision,
            meta=meta,
        )
    )


def _agent_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _agent_quota(session: Session, tenant_id: str) -> AgentQuota:
    return session.get(AgentQuota, tenant_id) or AgentQuota(
        tenant_id=tenant_id,
        max_active_sessions=50,
        daily_tokens=1_000_000,
        daily_cost_usd=100.0,
        lease_ttl_seconds=30,
    )


def _agent_usage(session: Session, tenant_id: str) -> AgentUsage:
    day = _agent_day()
    return session.get(AgentUsage, (tenant_id, day)) or AgentUsage(
        tenant_id=tenant_id, day=day, tokens=0, cost_usd=0.0
    )


def _check_agent_quota(
    session: Session,
    tenant_id: str,
    *,
    extra_tokens: int = 0,
    extra_cost: float = 0.0,
    new_session: bool = False,
) -> AgentQuota:
    quota = _agent_quota(session, tenant_id)
    usage = _agent_usage(session, tenant_id)
    active = int(
        session.scalar(
            select(func.count()).select_from(AgentSession).where(
                AgentSession.tenant_id == tenant_id,
                AgentSession.status == "active",
            )
        )
        or 0
    )
    too_many = new_session and active >= quota.max_active_sessions
    too_many_tokens = usage.tokens + extra_tokens > quota.daily_tokens
    too_many_cost = usage.cost_usd + extra_cost > quota.daily_cost_usd
    if too_many or too_many_tokens or too_many_cost:
        now = datetime.now(timezone.utc)
        retry = int(
            (
                now.replace(hour=0, minute=0, second=0, microsecond=0)
                + timedelta(days=1)
                - now
            ).total_seconds()
        )
        reason = (
            "concurrent sessions"
            if too_many
            else "daily tokens"
            if too_many_tokens
            else "daily cost"
        )
        raise HTTPException(
            status_code=429,
            detail=f"agent quota exceeded: {reason}",
            headers={"Retry-After": str(max(retry, 1))},
        )
    return quota


def _ensure_default_tenant(db: Database) -> None:
    """Create the tenant whose *id* matches what dev/oidc auth puts on requests.

    Auth resolves the tenant as a slug (``default``) and every table FKs
    ``tenants.id``. Letting ``id`` default to a random value made every write
    fail the FK on PostgreSQL; SQLite does not enforce FKs by default, which is
    why the bug only appeared against a real database.
    """
    with db.session() as session:
        existing = session.get(Tenant, "default")
        if existing is None:
            session.add(Tenant(id="default", slug="default", name="Default"))
            session.commit()


def _tenant_project(session: Session, tenant_id: str, project_id: str) -> Project:
    project = session.get(Project, project_id)
    if project is None or project.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="project not found")
    return project


def _tenant_task(session: Session, tenant_id: str, task_id: str) -> Task:
    task = session.get(Task, task_id)
    if task is None or task.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="task not found")
    return task


def _meeting_task(session: Session, tenant_id: str, task_id: str) -> Task:
    task = _tenant_task(session, tenant_id, task_id)
    if (task.payload or {}).get("kind") != "meeting_minutes":
        raise HTTPException(status_code=404, detail="meeting not found")
    return task


def _meeting_artifacts(session: Session, tenant_id: str, task_id: str) -> list[Artifact]:
    stmt = (
        select(Artifact)
        .where(Artifact.tenant_id == tenant_id, Artifact.task_id == task_id)
        .order_by(Artifact.created_at)
    )
    return list(session.scalars(stmt).all())


def _meeting_out(task: Task, artifacts: list[Artifact]) -> MeetingOut:
    minutes = dict((task.payload or {}).get("minutes") or {})
    return MeetingOut(
        task_id=task.id,
        title=task.title,
        status=task.status,
        minutes=minutes,
        artifacts=[ArtifactOut.model_validate(item) for item in artifacts],
    )


def _report_task(session: Session, tenant_id: str, task_id: str) -> Task:
    task = _tenant_task(session, tenant_id, task_id)
    if (task.payload or {}).get("kind") != "report":
        raise HTTPException(status_code=404, detail="report not found")
    return task


def _report_out(task: Task, artifacts: list[Artifact]) -> ReportOut:
    report = dict((task.payload or {}).get("report") or {})
    return ReportOut(
        task_id=task.id,
        title=task.title,
        status=task.status,
        report=report,
        artifacts=[ArtifactOut.model_validate(item) for item in artifacts],
    )


def _document_path(settings: ControlSettings, filename: str) -> Path:
    root = Path(settings.document_root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    candidate = (root / filename).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="document path escapes root") from exc
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="document not found")
    return candidate


def _build_router() -> Any:
    from fastapi import APIRouter

    router = APIRouter(prefix="/api/v1")

    @router.get("/health", response_model=HealthOut)
    def health(request: Request) -> HealthOut:
        settings: ControlSettings = request.app.state.settings
        gateway: ModelGateway = request.app.state.gateway
        database = "ok"
        try:
            with request.app.state.db.session() as session:
                session.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001 - health reports, never raises
            database = "degraded"
        return HealthOut(
            status="ok" if database == "ok" else "degraded",
            database=database,
            auth_mode=settings.auth_mode,
            gateway_configured=gateway.configured,
        )

    @router.get("/me", response_model=MeOut)
    def me(auth: Annotated[AuthContext, Depends(get_auth)]) -> MeOut:
        return MeOut(
            subject=auth.subject,
            email=auth.email,
            roles=list(auth.roles),
            tenant_id=auth.tenant_id,
            auth_mode=auth.mode,
        )

    @router.get("/models", response_model=GatewayStatusOut)
    def models(
        request: Request,
        _auth: Annotated[AuthContext, Depends(_require("models", "read"))],
    ) -> GatewayStatusOut:
        return GatewayStatusOut(**request.app.state.gateway.status())

    @router.get("/tenants", response_model=list[TenantOut])
    def list_tenants(
        session: Annotated[Session, Depends(_get_session)],
        _auth: Annotated[AuthContext, Depends(_require("tenants", "read"))],
    ) -> list[Tenant]:
        return list(session.scalars(select(Tenant).order_by(Tenant.created_at)).all())

    @router.post("/tenants", response_model=TenantOut, status_code=201)
    def create_tenant(
        payload: TenantCreate,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tenants", "write"))],
    ) -> Tenant:
        tenant = Tenant(name=payload.name.strip(), slug=payload.slug.strip().lower())
        session.add(tenant)
        _audit(session, auth, "tenant.create", tenant.slug)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(status_code=409, detail="tenant slug already exists") from exc
        return tenant

    @router.get("/projects", response_model=list[ProjectOut])
    def list_projects(
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("projects", "read"))],
    ) -> list[Project]:
        stmt = (
            select(Project)
            .where(Project.tenant_id == auth.tenant_id)
            .order_by(Project.created_at.desc())
        )
        return list(session.scalars(stmt).all())

    @router.post("/projects", response_model=ProjectOut, status_code=201)
    def create_project(
        payload: ProjectCreate,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("projects", "write"))],
    ) -> Project:
        if payload.org_id:
            org = session.get(Organization, payload.org_id)
            if org is None or org.tenant_id != auth.tenant_id:
                raise HTTPException(status_code=404, detail="organization not found")
        project = Project(
            tenant_id=auth.tenant_id,
            org_id=payload.org_id,
            name=payload.name.strip(),
            description=payload.description,
        )
        session.add(project)
        _audit(session, auth, "project.create", project.name)
        session.commit()
        return project

    @router.get("/tasks", response_model=list[TaskOut])
    def list_tasks(
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "read"))],
        project_id: str | None = Query(default=None),
    ) -> list[Task]:
        stmt = select(Task).where(Task.tenant_id == auth.tenant_id)
        if project_id:
            stmt = stmt.where(Task.project_id == project_id)
        stmt = stmt.order_by(Task.created_at.desc())
        return list(session.scalars(stmt).all())

    @router.post("/tasks", response_model=TaskOut, status_code=201)
    def create_task(
        payload: TaskCreate,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "write"))],
    ) -> Task:
        _tenant_project(session, auth.tenant_id, payload.project_id)
        task = Task(
            tenant_id=auth.tenant_id,
            project_id=payload.project_id,
            title=payload.title.strip(),
            payload=payload.payload,
            created_by=auth.subject,
            session_id=payload.session_id,
        )
        session.add(task)
        _audit(session, auth, "task.create", task.title)
        session.commit()
        return task

    @router.post("/tasks/{task_id}/run", response_model=TaskRunOut)
    def run_task(
        task_id: str,
        payload: TaskRunRequest,
        request: Request,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "write"))],
    ) -> TaskRunOut:
        """Execute a control task through the same AgentLoop as CLI/Web.

        This is the double-kernel closure: control tasks no longer stop at the
        one-shot model gateway. They get tools, approvals, the workspace sandbox
        and turn checkpoints, and the resulting session id is stored on both the
        task and every artifact.
        """
        task = _tenant_task(session, auth.tenant_id, task_id)
        _check_agent_quota(
            session,
            auth.tenant_id,
            new_session=not bool(payload.session_id or task.session_id),
        )
        prompt = (
            payload.prompt
            or str((task.payload or {}).get("prompt") or "")
            or task.title
        ).strip()
        if not prompt:
            raise HTTPException(status_code=422, detail="prompt is empty")

        settings: ControlSettings = request.app.state.settings
        runner: ControlAgentRunner = request.app.state.agent_runner
        root = Path(settings.agent_workdir).expanduser().resolve()
        task_root = (root / auth.tenant_id / task.id).resolve()
        try:
            task_root.relative_to(root)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="tenant path escapes agent root") from exc
        try:
            result = runner.run(
                prompt,
                title=task.title,
                session_id=payload.session_id or task.session_id,
                workdir=task_root,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - surface a controlled failure
            task.status = "failed"
            task.payload = {
                **(task.payload or {}),
                "agent_run": {"error": str(exc)[:500]},
            }
            _audit(
                session,
                auth,
                "task.agent.run",
                task.title,
                task_id=task.id,
                status="failed",
                error=str(exc)[:200],
            )
            session.commit()
            raise HTTPException(status_code=502, detail=f"agent run failed: {exc}") from exc

        task.session_id = result.session_id
        task.status = result.status
        agent_row = session.get(AgentSession, result.session_id)
        if agent_row is None:
            agent_row = AgentSession(
                id=result.session_id,
                tenant_id=auth.tenant_id,
                owner_id=auth.subject,
                input_tokens=0,
                output_tokens=0,
                cost_usd=0.0,
                lease_owner="",
                status="active",
            )
            session.add(agent_row)
        agent_row.workdir = str(task_root)
        agent_row.model = request.app.state.cfg.provider.model
        agent_row.title = task.title[:300]
        agent_row.status = "active" if result.status == "completed" else "failed"
        agent_row.last_seen_at = datetime.now(timezone.utc)
        output_tokens = max(len(result.text) // 4, result.event_count)
        agent_row.output_tokens += output_tokens
        usage = _agent_usage(session, auth.tenant_id)
        usage.tokens += output_tokens
        session.add(usage)
        task.payload = {
            **(task.payload or {}),
            "agent_run": {
                "session_id": result.session_id,
                "event_count": result.event_count,
                "error": result.error,
                "text_preview": result.text[:500],
            },
        }

        body = result.text or result.error or "agent produced no text"
        data = body.encode("utf-8")
        key = f"{auth.tenant_id}/{task.id}/agent-output.md"
        artifact_store: LocalArtifactStore = request.app.state.artifacts
        artifact_store.put(key, data)
        digest = hashlib.sha256(data).hexdigest()
        artifact = session.scalars(
            select(Artifact)
            .where(Artifact.task_id == task.id, Artifact.kind == "agent_output")
            .order_by(Artifact.created_at.desc())
        ).first()
        if artifact is None:
            artifact = Artifact(
                tenant_id=auth.tenant_id,
                task_id=task.id,
                name="agent-output.md",
                kind="agent_output",
                uri=key,
                sha256=digest,
                size=len(data),
                session_id=result.session_id,
            )
            session.add(artifact)
        else:
            artifact.name = "agent-output.md"
            artifact.uri = key
            artifact.sha256 = digest
            artifact.size = len(data)
            artifact.session_id = result.session_id
        _audit(
            session,
            auth,
            "task.agent.run",
            task.title,
            task_id=task.id,
            session_id=result.session_id,
            status=result.status,
            events=result.event_count,
        )
        session.commit()
        return TaskRunOut(
            task_id=task.id,
            session_id=result.session_id,
            status=result.status,
            text=result.text,
            event_count=result.event_count,
            error=result.error,
            artifacts=[ArtifactOut.model_validate(artifact)],
        )

    @router.get("/tasks/{task_id}", response_model=TaskOut)
    def get_task(
        task_id: str,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "read"))],
    ) -> Task:
        return _tenant_task(session, auth.tenant_id, task_id)

    @router.post("/tasks/{task_id}/artifacts", response_model=ArtifactOut, status_code=201)
    def create_artifact(
        task_id: str,
        payload: ArtifactCreate,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("artifacts", "write"))],
    ) -> Artifact:
        task = _tenant_task(session, auth.tenant_id, task_id)
        artifact = Artifact(
            tenant_id=auth.tenant_id,
            task_id=task_id,
            name=payload.name.strip(),
            kind=payload.kind,
            uri=payload.uri,
            sha256=payload.sha256,
            size=payload.size,
            session_id=payload.session_id or task.session_id,
        )
        session.add(artifact)
        _audit(session, auth, "artifact.create", artifact.name, task_id=task_id)
        session.commit()
        return artifact

    @router.get("/tasks/{task_id}/artifacts", response_model=list[ArtifactOut])
    def list_artifacts(
        task_id: str,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("artifacts", "read"))],
    ) -> list[Artifact]:
        _tenant_task(session, auth.tenant_id, task_id)
        stmt = (
            select(Artifact)
            .where(Artifact.tenant_id == auth.tenant_id, Artifact.task_id == task_id)
            .order_by(Artifact.created_at.desc())
        )
        return list(session.scalars(stmt).all())

    @router.get("/audit", response_model=list[AuditOut])
    def list_audit(
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("audit", "read"))],
        limit: int = Query(default=100, ge=1, le=500),
    ) -> list[AuditEvent]:
        stmt = (
            select(AuditEvent)
            .where(AuditEvent.tenant_id == auth.tenant_id)
            .order_by(AuditEvent.id.desc())
            .limit(limit)
        )
        return list(session.scalars(stmt).all())

    @router.get("/office/brand", response_model=BrandOut)
    def get_brand(
        request: Request,
        auth: Annotated[AuthContext, Depends(_require("office", "read"))],
    ) -> BrandOut:
        """The branding applied to generated documents.

        Read-only: branding is deployment configuration (``SPARK_CONTROL_BRAND_*``),
        not per-request input, so a compromised client cannot restyle the
        documents an auditor relies on.
        """
        return BrandOut(**request.app.state.brand.to_dict())

    @router.get("/office/meetings", response_model=list[MeetingListItem])
    def list_meetings(
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "read"))],
    ) -> list[MeetingListItem]:
        stmt = (
            select(Task)
            .where(Task.tenant_id == auth.tenant_id)
            .order_by(Task.created_at.desc())
            .limit(100)
        )
        out: list[MeetingListItem] = []
        for task in session.scalars(stmt).all():
            payload = task.payload or {}
            if payload.get("kind") != "meeting_minutes":
                continue
            minutes = payload.get("minutes") or {}
            out.append(
                MeetingListItem(
                    task_id=task.id,
                    title=task.title,
                    status=task.status,
                    created_at=task.created_at,
                    action_count=len(minutes.get("actions") or []),
                    decision_count=len(minutes.get("decisions") or []),
                )
            )
            if len(out) >= 50:
                break
        return out

    @router.post("/office/meetings", response_model=MeetingOut, status_code=201)
    def create_meeting(
        payload: MeetingCreate,
        request: Request,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "write"))],
    ) -> MeetingOut:
        project: Project | None = None
        if payload.project_id:
            project = _tenant_project(session, auth.tenant_id, payload.project_id)
        else:
            project = session.scalar(
                select(Project)
                .where(Project.tenant_id == auth.tenant_id)
                .order_by(Project.created_at)
                .limit(1)
            )
            if project is None:
                project = Project(
                    tenant_id=auth.tenant_id,
                    name="Office",
                    description="Auto-created for meeting minutes",
                )
                session.add(project)
                session.flush()

        transcript = payload.transcript.strip()
        if payload.document_filename:
            path = _document_path(request.app.state.settings, payload.document_filename)
            try:
                document = request.app.state.documents.extract(path)
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            except RuntimeError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            transcript = (
                f"{transcript}\n\n{document.text}".strip() if transcript else document.text
            )
        if not transcript.strip():
            raise HTTPException(status_code=422, detail="transcript or document is required")

        service: MeetingMinutesService = request.app.state.meetings
        minutes = service.build(payload.title, transcript)
        minutes.brand = request.app.state.brand
        assistant: OfficeAssistant = request.app.state.assistant
        ai_summary = assistant.minutes_summary(minutes, transcript)
        if ai_summary:
            # 模型只追加摘要层；结构化决议/行动项仍来自确定性解析与来源行号。
            minutes.ai_summary = ai_summary
        minutes_data = minutes.to_dict()
        task = Task(
            tenant_id=auth.tenant_id,
            project_id=project.id,
            title=payload.title.strip(),
            status="draft",
            payload={"kind": "meeting_minutes", "minutes": minutes_data},
            created_by=auth.subject,
        )
        session.add(task)
        session.flush()

        store: LocalArtifactStore = request.app.state.artifacts
        artifacts: list[Artifact] = []

        markdown = minutes.markdown().encode("utf-8")
        md_key = f"{auth.tenant_id}/{task.id}/minutes.md"
        store.put(md_key, markdown)
        md_artifact = Artifact(
            tenant_id=auth.tenant_id,
            task_id=task.id,
            name="minutes.md",
            kind="meeting_minutes_md",
            uri=md_key,
            sha256=hashlib.sha256(markdown).hexdigest(),
            size=len(markdown),
        )
        session.add(md_artifact)
        artifacts.append(md_artifact)

        if payload.include_docx:
            try:
                docx = minutes.docx_bytes()
                docx_key = f"{auth.tenant_id}/{task.id}/minutes.docx"
                store.put(docx_key, docx)
                docx_artifact = Artifact(
                    tenant_id=auth.tenant_id,
                    task_id=task.id,
                    name="minutes.docx",
                    kind="meeting_minutes_docx",
                    uri=docx_key,
                    sha256=hashlib.sha256(docx).hexdigest(),
                    size=len(docx),
                )
                session.add(docx_artifact)
                artifacts.append(docx_artifact)
            except Exception:  # noqa: BLE001 - markdown remains usable
                # python-docx missing or generation failed; the meeting is still
                # created and the markdown artifact is always available.
                pass
            try:
                pptx = minutes.pptx_bytes()
                pptx_key = f"{auth.tenant_id}/{task.id}/minutes.pptx"
                store.put(pptx_key, pptx)
                pptx_artifact = Artifact(
                    tenant_id=auth.tenant_id,
                    task_id=task.id,
                    name="minutes.pptx",
                    kind="meeting_minutes_pptx",
                    uri=pptx_key,
                    sha256=hashlib.sha256(pptx).hexdigest(),
                    size=len(pptx),
                )
                session.add(pptx_artifact)
                artifacts.append(pptx_artifact)
            except Exception:  # noqa: BLE001 - markdown/docx remain usable
                pass
            try:
                pdf = minutes.pdf_bytes()
                pdf_key = f"{auth.tenant_id}/{task.id}/minutes.pdf"
                store.put(pdf_key, pdf)
                pdf_artifact = Artifact(
                    tenant_id=auth.tenant_id,
                    task_id=task.id,
                    name="minutes.pdf",
                    kind="meeting_minutes_pdf",
                    uri=pdf_key,
                    sha256=hashlib.sha256(pdf).hexdigest(),
                    size=len(pdf),
                )
                session.add(pdf_artifact)
                artifacts.append(pdf_artifact)
            except Exception:  # noqa: BLE001 - markdown/docx/pptx remain usable
                pass

        _audit(
            session,
            auth,
            "meeting.minutes.create",
            task.title,
            task_id=task.id,
            actions=len(minutes.actions),
            decisions=len(minutes.decisions),
            ai_summary=bool(ai_summary),
        )
        session.commit()
        return _meeting_out(task, artifacts)

    @router.get("/office/meetings/{task_id}", response_model=MeetingOut)
    def get_meeting(
        task_id: str,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "read"))],
    ) -> MeetingOut:
        task = _meeting_task(session, auth.tenant_id, task_id)
        return _meeting_out(task, _meeting_artifacts(session, auth.tenant_id, task_id))

    @router.post("/office/meetings/{task_id}/approve", response_model=MeetingOut)
    def approve_meeting(
        task_id: str,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "write"))],
    ) -> MeetingOut:
        task = _meeting_task(session, auth.tenant_id, task_id)
        task.status = "approved"
        _audit(session, auth, "meeting.minutes.approve", task.title, task_id=task.id)
        session.commit()
        return _meeting_out(task, _meeting_artifacts(session, auth.tenant_id, task_id))

    @router.get("/office/meetings/{task_id}/download")
    def download_meeting(
        task_id: str,
        request: Request,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "read"))],
        format: Literal["md", "docx", "pptx", "pdf"] = "md",
    ) -> Response:
        _meeting_task(session, auth.tenant_id, task_id)
        kind = f"meeting_minutes_{format}"
        artifact = session.scalar(
            select(Artifact).where(
                Artifact.tenant_id == auth.tenant_id,
                Artifact.task_id == task_id,
                Artifact.kind == kind,
            )
        )
        if artifact is None:
            raise HTTPException(status_code=404, detail=f"{format} artifact not found")
        store: LocalArtifactStore = request.app.state.artifacts
        try:
            data = store.get(artifact.uri)
        except Exception as exc:  # noqa: BLE001 - missing artifact file
            raise HTTPException(status_code=404, detail="artifact file missing") from exc
        media = {
            "md": "text/markdown; charset=utf-8",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "pdf": "application/pdf",
        }[format]
        return Response(
            content=data,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="minutes.{format}"'},
        )

    @router.get("/office/reports", response_model=list[ReportListItem])
    def list_reports(
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "read"))],
    ) -> list[ReportListItem]:
        stmt = (
            select(Task)
            .where(Task.tenant_id == auth.tenant_id)
            .order_by(Task.created_at.desc())
            .limit(100)
        )
        out: list[ReportListItem] = []
        for task in session.scalars(stmt).all():
            payload = task.payload or {}
            if payload.get("kind") != "report":
                continue
            report = payload.get("report") or {}
            out.append(
                ReportListItem(
                    task_id=task.id,
                    title=task.title,
                    status=task.status,
                    created_at=task.created_at,
                    metric_count=len(report.get("metrics") or []),
                )
            )
            if len(out) >= 50:
                break
        return out

    @router.post("/office/reports", response_model=ReportOut, status_code=201)
    def create_report(
        payload: ReportCreate,
        request: Request,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "write"))],
    ) -> ReportOut:
        project: Project | None = None
        if payload.project_id:
            project = _tenant_project(session, auth.tenant_id, payload.project_id)
        else:
            project = session.scalar(
                select(Project)
                .where(Project.tenant_id == auth.tenant_id)
                .order_by(Project.created_at)
                .limit(1)
            )
            if project is None:
                project = Project(
                    tenant_id=auth.tenant_id,
                    name="Office",
                    description="Auto-created for office reports",
                )
                session.add(project)
                session.flush()

        service: ReportService = request.app.state.reports
        try:
            report = service.build(
                payload.title, payload.summary, payload.metrics, payload.sections
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        report.brand = request.app.state.brand
        assistant: OfficeAssistant = request.app.state.assistant
        ai_sections = assistant.report_sections(report)
        if ai_sections:
            # 模型章节追加在人工章节之后；指标与达成率仍由确定性计算给出。
            report.sections.extend(ai_sections)
        task = Task(
            tenant_id=auth.tenant_id,
            project_id=project.id,
            title=payload.title.strip(),
            status="draft",
            payload={"kind": "report", "report": report.to_dict()},
            created_by=auth.subject,
        )
        session.add(task)
        session.flush()

        store: LocalArtifactStore = request.app.state.artifacts
        artifacts: list[Artifact] = []
        outputs = {
            "report_md": ("report.md", report.markdown().encode("utf-8")),
            "report_xlsx": ("report.xlsx", report.xlsx_bytes()),
            "report_docx": ("report.docx", report.docx_bytes()),
            "report_pptx": ("report.pptx", report.pptx_bytes()),
            "report_pdf": ("report.pdf", report.pdf_bytes()),
        }
        for kind, (name, data) in outputs.items():
            key = f"{auth.tenant_id}/{task.id}/{name}"
            store.put(key, data)
            artifact = Artifact(
                tenant_id=auth.tenant_id,
                task_id=task.id,
                name=name,
                kind=kind,
                uri=key,
                sha256=hashlib.sha256(data).hexdigest(),
                size=len(data),
            )
            session.add(artifact)
            artifacts.append(artifact)

        _audit(
            session,
            auth,
            "report.create",
            task.title,
            task_id=task.id,
            metrics=len(report.metrics),
            ai_sections=len(ai_sections),
        )
        session.commit()
        return _report_out(task, artifacts)

    @router.get("/office/reports/{task_id}", response_model=ReportOut)
    def get_report(
        task_id: str,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "read"))],
    ) -> ReportOut:
        task = _report_task(session, auth.tenant_id, task_id)
        return _report_out(task, _meeting_artifacts(session, auth.tenant_id, task_id))

    @router.post("/office/reports/{task_id}/approve", response_model=ReportOut)
    def approve_report(
        task_id: str,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "write"))],
    ) -> ReportOut:
        task = _report_task(session, auth.tenant_id, task_id)
        task.status = "approved"
        _audit(session, auth, "report.approve", task.title, task_id=task.id)
        session.commit()
        return _report_out(task, _meeting_artifacts(session, auth.tenant_id, task_id))

    @router.get("/office/reports/{task_id}/download")
    def download_report(
        task_id: str,
        request: Request,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "read"))],
        format: Literal["md", "xlsx", "docx", "pptx", "pdf"] = "md",
    ) -> Response:
        _report_task(session, auth.tenant_id, task_id)
        kind = f"report_{format}"
        artifact = session.scalar(
            select(Artifact).where(
                Artifact.tenant_id == auth.tenant_id,
                Artifact.task_id == task_id,
                Artifact.kind == kind,
            )
        )
        if artifact is None:
            raise HTTPException(status_code=404, detail=f"{format} artifact not found")
        store: LocalArtifactStore = request.app.state.artifacts
        try:
            data = store.get(artifact.uri)
        except Exception as exc:  # noqa: BLE001 - missing artifact file
            raise HTTPException(status_code=404, detail="artifact file missing") from exc
        media = {
            "md": "text/markdown; charset=utf-8",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "pdf": "application/pdf",
        }[format]
        return Response(
            content=data,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="report.{format}"'},
        )

    @router.post("/office/documents/upload", response_model=DocumentOut, status_code=201)
    def upload_document(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "write"))],
    ) -> DocumentOut:
        settings: ControlSettings = request.app.state.settings
        original = Path(file.filename or "").name
        suffix = Path(original).suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            raise HTTPException(
                status_code=422, detail=f"unsupported document type: {suffix or 'unknown'}"
            )
        data = file.file.read(MAX_FILE_BYTES + 1)
        if not data:
            raise HTTPException(status_code=422, detail="uploaded file is empty")
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"document is too large (limit {MAX_FILE_BYTES} bytes)",
            )

        stem = re.sub(
            r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", Path(original).stem
        ).strip("._-")
        safe_name = f"{uuid4().hex[:8]}-{(stem or 'document')[:60]}{suffix}"
        upload_root = Path(settings.document_root).expanduser().resolve() / "uploads"
        upload_root.mkdir(parents=True, exist_ok=True)
        path = upload_root / safe_name
        path.write_bytes(data)

        try:
            document = request.app.state.documents.extract(path)
        except Exception as exc:
            path.unlink(missing_ok=True)
            if isinstance(exc, ValueError):
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if isinstance(exc, RuntimeError):
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            raise

        relative = f"uploads/{safe_name}"
        _audit(
            session,
            auth,
            "document.upload",
            relative,
            chars=len(document.text),
            parts=document.parts,
            bytes=len(data),
        )
        session.commit()
        payload = document.to_dict()
        payload["filename"] = relative
        return DocumentOut(**payload)

    @router.post("/office/audio/transcribe", response_model=TranscriptOut, status_code=201)
    def transcribe_audio(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "write"))],
        language: Annotated[str | None, Query()] = None,
    ) -> TranscriptOut:
        """Turn a meeting recording into timestamped text.

        The audio is written under the document root (so the same path-escape
        rules apply), transcribed locally, and never leaves the machine. The
        transcript is returned as timestamped lines the minutes parser accepts.
        """
        settings: ControlSettings = request.app.state.settings
        original = Path(file.filename or "").name
        suffix = Path(original).suffix.lower()
        transcriber: AudioTranscriber = request.app.state.audio
        if not transcriber.available:
            raise HTTPException(
                status_code=503,
                detail="audio transcription is not installed (install spark-agent[office])",
            )
        data = file.file.read(MAX_AUDIO_BYTES + 1)
        if not data:
            raise HTTPException(status_code=422, detail="uploaded audio is empty")
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"audio is too large (limit {MAX_AUDIO_BYTES} bytes)",
            )

        stem = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", Path(original).stem).strip("._-")
        safe_name = f"{uuid4().hex[:8]}-{(stem or 'audio')[:60]}{suffix}"
        upload_root = Path(settings.document_root).expanduser().resolve() / "audio"
        upload_root.mkdir(parents=True, exist_ok=True)
        path = upload_root / safe_name
        path.write_bytes(data)

        try:
            transcript = transcriber.transcribe(path, language=language or None)
        except ValueError as exc:
            path.unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except RuntimeError as exc:
            path.unlink(missing_ok=True)
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        relative = f"audio/{safe_name}"
        _audit(
            session,
            auth,
            "audio.transcribe",
            relative,
            seconds=round(transcript.duration, 1),
            segments=len(transcript.segments),
            model=transcript.model,
        )
        session.commit()
        payload = transcript.to_dict()
        payload["filename"] = relative
        payload["transcript"] = transcript.as_speaker_lines()
        return TranscriptOut(**payload)

    @router.post("/office/documents/imap", response_model=ImapFetchOut)
    def fetch_imap(
        payload: ImapFetchRequest,
        request: Request,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "write"))],
    ) -> ImapFetchOut:
        connector: ImapConnector = request.app.state.imap
        if not connector.configured:
            raise HTTPException(
                status_code=503,
                detail=(
                    "IMAP is not configured: set SPARK_CONTROL_IMAP_HOST, "
                    "SPARK_CONTROL_IMAP_USER and SPARK_CONTROL_IMAP_PASSWORD"
                ),
            )
        try:
            fetched = connector.fetch_latest(
                limit=payload.limit,
                mailbox=payload.mailbox,
                search=payload.search,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - network/mailbox errors
            raise HTTPException(status_code=502, detail=f"IMAP fetch failed: {exc}") from exc
        _audit(
            session,
            auth,
            "document.imap",
            payload.mailbox or request.app.state.settings.imap_mailbox,
            fetched=len(fetched),
            limit=payload.limit,
            search=payload.search,
        )
        session.commit()
        return ImapFetchOut(
            fetched=len(fetched),
            documents=[
                FetchedEmailOut(
                    filename=item.filename,
                    subject=item.subject,
                    kind=item.document.kind,
                    text=item.document.text,
                    chars=len(item.document.text),
                    warnings=list(item.document.warnings),
                )
                for item in fetched
            ],
        )

    @router.post("/office/documents/extract", response_model=DocumentOut)
    def extract_document(
        payload: DocumentExtractRequest,
        request: Request,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("office", "read"))],
    ) -> DocumentOut:
        path = _document_path(request.app.state.settings, payload.filename)
        try:
            document = request.app.state.documents.extract(path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        _audit(
            session,
            auth,
            "document.extract",
            payload.filename,
            chars=len(document.text),
            parts=document.parts,
        )
        session.commit()
        return DocumentOut(**document.to_dict())


    # ---- agent sessions: ownership, leases and quota -----------------
    @router.post("/agent/sessions", response_model=AgentSessionOut, status_code=201)
    def register_agent_session(
        payload: AgentSessionCreate,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "write"))],
    ) -> AgentSession:
        _check_agent_quota(session, auth.tenant_id, new_session=True)
        row = session.get(AgentSession, payload.id)
        if row is not None and row.tenant_id != auth.tenant_id:
            raise HTTPException(status_code=404, detail="agent session not found")
        if row is None:
            row = AgentSession(id=payload.id, tenant_id=auth.tenant_id)
            session.add(row)
        row.owner_id = payload.owner_id or auth.subject
        row.workdir = payload.workdir
        row.model = payload.model
        row.title = payload.title
        row.status = "active"
        row.last_seen_at = datetime.now(timezone.utc)
        _audit(session, auth, "agent.session.register", payload.id, model=payload.model)
        session.commit()
        return row

    @router.get("/agent/sessions", response_model=list[AgentSessionOut])
    def list_agent_sessions(
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "read"))],
        status: str = Query(default="", max_length=20),
    ) -> list[AgentSession]:
        stmt = select(AgentSession).where(AgentSession.tenant_id == auth.tenant_id)
        if status:
            stmt = stmt.where(AgentSession.status == status)
        return list(session.scalars(stmt.order_by(AgentSession.updated_at.desc())).all())

    @router.get("/agent/sessions/{session_id}", response_model=AgentSessionOut)
    def get_agent_session(
        session_id: str,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "read"))],
    ) -> AgentSession:
        row = session.get(AgentSession, session_id)
        if row is None or row.tenant_id != auth.tenant_id:
            raise HTTPException(status_code=404, detail="agent session not found")
        return row

    @router.post("/agent/sessions/{session_id}/lease", response_model=LeaseOut)
    def acquire_agent_lease(
        session_id: str,
        payload: LeaseRequest,
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "write"))],
    ) -> LeaseOut:
        row = session.get(AgentSession, session_id)
        if row is None or row.tenant_id != auth.tenant_id:
            raise HTTPException(status_code=404, detail="agent session not found")
        _check_agent_quota(
            session,
            auth.tenant_id,
            extra_tokens=payload.tokens,
            extra_cost=payload.cost_usd,
        )
        now = datetime.now(timezone.utc)
        lease_until = row.lease_until
        if lease_until is not None and lease_until.tzinfo is None:
            lease_until = lease_until.replace(tzinfo=timezone.utc)
        if row.lease_owner and lease_until and lease_until > now:
            if row.lease_owner != payload.worker_id:
                raise HTTPException(
                    status_code=409,
                    detail=f"session leased by {row.lease_owner}",
                )
        row.lease_owner = payload.worker_id
        row.lease_until = now + timedelta(seconds=payload.ttl_seconds)
        row.last_seen_at = now
        usage = _agent_usage(session, auth.tenant_id)
        usage.tokens += payload.tokens
        usage.cost_usd += payload.cost_usd
        row.input_tokens += payload.tokens
        row.cost_usd += payload.cost_usd
        session.add(usage)
        _audit(session, auth, "agent.lease.acquire", session_id, worker=payload.worker_id)
        session.commit()
        return LeaseOut(
            session_id=session_id,
            worker_id=payload.worker_id,
            lease_until=row.lease_until,
            renewed=True,
        )

    @router.delete("/agent/sessions/{session_id}/lease", status_code=204)
    def release_agent_lease(
        session_id: str,
        worker_id: str = Query(min_length=1, max_length=320),
        session: Session = Depends(_get_session),
        auth: AuthContext = Depends(_require("tasks", "write")),
    ) -> Response:
        row = session.get(AgentSession, session_id)
        if row is None or row.tenant_id != auth.tenant_id:
            raise HTTPException(status_code=404, detail="agent session not found")
        if row.lease_owner and row.lease_owner != worker_id:
            raise HTTPException(status_code=409, detail="lease owner mismatch")
        row.lease_owner = ""
        row.lease_until = None
        _audit(session, auth, "agent.lease.release", session_id, worker=worker_id)
        session.commit()
        return Response(status_code=204)

    @router.get("/agent/quota", response_model=QuotaOut)
    def get_agent_quota(
        session: Annotated[Session, Depends(_get_session)],
        auth: Annotated[AuthContext, Depends(_require("tasks", "read"))],
    ) -> QuotaOut:
        quota = _agent_quota(session, auth.tenant_id)
        usage = _agent_usage(session, auth.tenant_id)
        active = int(
            session.scalar(
                select(func.count()).select_from(AgentSession).where(
                    AgentSession.tenant_id == auth.tenant_id,
                    AgentSession.status == "active",
                )
            )
            or 0
        )
        return QuotaOut(
            tenant_id=auth.tenant_id,
            max_active_sessions=quota.max_active_sessions,
            active_sessions=active,
            daily_tokens=quota.daily_tokens,
            daily_cost_usd=quota.daily_cost_usd,
            used_tokens=usage.tokens,
            used_cost_usd=round(usage.cost_usd, 6),
        )

    return router


def create_app(
    settings: ControlSettings | None = None,
    cfg: SparkConfig | None = None,
    gateway: ModelGateway | None = None,
) -> FastAPI:
    settings = settings or ControlSettings()
    # load_config applies SPARK_BASE_URL / SPARK_MODEL and the user's saved
    # provider profile; SparkConfig() alone would silently keep the defaults.
    cfg = cfg or load_config(workdir=Path.cwd())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.validate_runtime()
        db = Database(settings.database_url)
        app.state.db = db
        # Must be called: it is a method, and a bare truthiness check on the
        # bound method is always True. That bug made every deployment run
        # create_all() — including PostgreSQL, where Alembic owns the schema and
        # auto-creation silently fights the migrations.
        if settings.should_create_tables():
            db.create_all()
        # The default tenant must exist even when tables came from Alembic:
        # with it missing every write fails the tenant_id foreign key on
        # PostgreSQL (SQLite never enforced it, so the gap went unnoticed).
        _ensure_default_tenant(db)
        app.state.authorizer = CasbinAuthorizer(settings)
        app.state.gateway = gateway or ModelGateway(cfg)
        app.state.assistant = OfficeAssistant(app.state.gateway, settings)
        app.state.artifacts = LocalArtifactStore(settings.artifact_root)
        app.state.meetings = MeetingMinutesService()
        app.state.reports = ReportService()
        app.state.documents = DocumentIngestor()
        app.state.agent_store = SessionStore(settings.agent_session_db)
        app.state.agent_runner = ControlAgentRunner(
            cfg,
            app.state.agent_store,
            workdir=Path(settings.agent_workdir),
        )
        app.state.imap = ImapConnector(settings, app.state.documents)
        app.state.audio = AudioTranscriber(
            Path(settings.resolved_model_root).expanduser() / "asr",
            settings.asr_model,
        )
        app.state.brand = brand_from_settings(settings)
        try:
            yield
        finally:
            app.state.agent_store.close()
            db.close()

    app = FastAPI(
        title="Spark Enterprise Control Plane",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.cfg = cfg
    app.include_router(_build_router())

    @app.get("/office", response_class=HTMLResponse, include_in_schema=False)
    def office_page() -> HTMLResponse:
        return HTMLResponse(OFFICE_HTML)

    return app


app = create_app()
