"""Pydantic request/response models for /api/v1."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=80)


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    slug: str
    name: str
    status: str
    created_at: datetime


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    org_id: str | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    tenant_id: str
    org_id: str | None
    name: str
    description: str
    status: str
    created_at: datetime
    updated_at: datetime


class TaskCreate(BaseModel):
    project_id: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=300)
    payload: dict[str, Any] = Field(default_factory=dict)
    session_id: str = Field(default="", max_length=64)


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    tenant_id: str
    project_id: str
    title: str
    status: str
    payload: dict[str, Any]
    created_by: str
    session_id: str = ""
    created_at: datetime
    updated_at: datetime


class ArtifactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    kind: str = "file"
    uri: str = ""
    sha256: str = ""
    size: int = 0
    session_id: str = Field(default="", max_length=64)


class ArtifactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    tenant_id: str
    task_id: str
    name: str
    kind: str
    uri: str
    sha256: str
    size: int
    session_id: str = ""
    created_at: datetime


class TaskRunRequest(BaseModel):
    prompt: str = ""
    session_id: str = Field(default="", max_length=64)


class TaskRunOut(BaseModel):
    task_id: str
    session_id: str
    status: str
    text: str
    event_count: int
    error: str = ""
    artifacts: list[ArtifactOut] = Field(default_factory=list)


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tenant_id: str
    actor: str
    action: str
    resource: str
    decision: str
    meta: dict[str, Any]
    created_at: datetime


class MeetingCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    transcript: str = ""
    project_id: str | None = None
    include_docx: bool = True
    #: Optional filename under SPARK_CONTROL_DOCUMENT_ROOT; its text is appended
    #: to the transcript before parsing.
    document_filename: str | None = None


class DocumentExtractRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=300)


class TranscriptSegmentOut(BaseModel):
    start: float
    end: float
    text: str


class TranscriptOut(BaseModel):
    filename: str
    text: str
    transcript: str
    segments: list[TranscriptSegmentOut] = Field(default_factory=list)
    language: str = ""
    duration: float = 0
    model: str = ""
    warnings: list[str] = Field(default_factory=list)


class BrandOut(BaseModel):
    name: str
    primary: str
    accent: str
    footer: str
    logo: str = ""


class ImapFetchRequest(BaseModel):
    limit: int = Field(default=5, ge=1, le=20)
    mailbox: str = Field(default="", max_length=200)
    search: str = Field(default="ALL", max_length=100)


class DocumentOut(BaseModel):
    filename: str
    kind: str
    text: str
    parts: int
    chars: int
    warnings: list[str] = Field(default_factory=list)


class FetchedEmailOut(BaseModel):
    filename: str
    subject: str
    kind: str
    text: str
    chars: int
    warnings: list[str] = Field(default_factory=list)


class ImapFetchOut(BaseModel):
    fetched: int
    documents: list[FetchedEmailOut]


class MeetingListItem(BaseModel):
    task_id: str
    title: str
    status: str
    created_at: datetime
    action_count: int = 0
    decision_count: int = 0


class MeetingOut(BaseModel):
    task_id: str
    title: str
    status: str
    minutes: dict[str, Any]
    artifacts: list[ArtifactOut] = Field(default_factory=list)


class ReportCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = ""
    metrics: str = Field(min_length=1, description="one metric per line: name,value[,target[,unit]]")
    sections: str = ""
    project_id: str | None = None


class ReportListItem(BaseModel):
    task_id: str
    title: str
    status: str
    created_at: datetime
    metric_count: int = 0


class ReportOut(BaseModel):
    task_id: str
    title: str
    status: str
    report: dict[str, Any]
    artifacts: list[ArtifactOut] = Field(default_factory=list)


class MeOut(BaseModel):
    subject: str
    email: str | None
    roles: list[str]
    tenant_id: str
    auth_mode: str


class HealthOut(BaseModel):
    status: str
    database: str
    auth_mode: str
    gateway_configured: bool


class GatewayStatusOut(BaseModel):
    configured: bool
    provider: str
    model: str
    base_url: str
    fallbacks: list[str]


class AgentSessionCreate(BaseModel):
    id: str = Field(min_length=8, max_length=64)
    owner_id: str = Field(default="", max_length=320)
    workdir: str = Field(default="", max_length=2000)
    model: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=300)


class AgentSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    tenant_id: str
    owner_id: str
    workdir: str
    model: str
    title: str
    status: str
    lease_owner: str
    lease_until: datetime | None
    last_seen_at: datetime | None
    input_tokens: int
    output_tokens: int
    cost_usd: float
    created_at: datetime
    updated_at: datetime


class LeaseRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=320)
    ttl_seconds: int = Field(default=30, ge=1, le=600)
    tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)


class LeaseOut(BaseModel):
    session_id: str
    worker_id: str
    lease_until: datetime
    renewed: bool


class QuotaOut(BaseModel):
    tenant_id: str
    max_active_sessions: int
    active_sessions: int
    daily_tokens: int
    daily_cost_usd: float
    used_tokens: int
    used_cost_usd: float
    retry_after_seconds: int = 0
