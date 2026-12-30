"""All tables. Anything a firm owns extends Owned and carries tenant_id."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, Money, Owned, Row
from .services.crypto import EncryptedString

U = Uuid(as_uuid=False)


def fk(table: str, null: bool = True, **kw):
    return mapped_column(U, ForeignKey(f"{table}.id"), nullable=null, index=True, **kw)


def s(n: int = 200, default: str | None = "", **kw):
    return mapped_column(String(n), default=default, **kw)


def txt():
    return mapped_column(Text, default="")


def cash(null: bool = False):
    return mapped_column(Money, default=0, nullable=null)


# ---------------------------------------------------------------- platform
class Plan(Row, Base):
    __tablename__ = "subscription_plans"
    code: Mapped[str] = s(40, unique=True)
    name: Mapped[str] = s(80)
    max_clients: Mapped[int] = mapped_column(Integer)
    max_users: Mapped[int] = mapped_column(Integer)
    storage_mb: Mapped[int] = mapped_column(Integer)
    ai_runs_month: Mapped[int] = mapped_column(Integer)
    features: Mapped[list] = mapped_column(JSON, default=list)


class Tenant(Row, Base):
    __tablename__ = "tenants"
    name: Mapped[str] = s()
    plan_id: Mapped[str] = fk("subscription_plans", False)
    status: Mapped[str] = s(20, "active")
    email: Mapped[str] = s()
    phone: Mapped[str] = s(40)
    address: Mapped[str] = txt()
    gstin: Mapped[str] = s(20)
    frn: Mapped[str] = s(40)
    invoice_prefix: Mapped[str] = s(12, "INV")
    invoice_tax_rate: Mapped[Decimal] = mapped_column(Money, default=0)
    brand_color: Mapped[str] = s(9, "#0f2744")
    ai_external: Mapped[bool] = mapped_column(Boolean, default=False)
    log_head: Mapped[str] = s(64)
    log_seq: Mapped[int] = mapped_column(Integer, default=0)


class User(Row, Base):
    __tablename__ = "users"
    email: Mapped[str] = s(200, unique=True)
    name: Mapped[str] = s(120)
    password_hash: Mapped[str] = s(300)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_secret: Mapped[str] = s(64)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_last_step: Mapped[int] = mapped_column(Integer, default=0)


class UserSession(Row, Base):
    __tablename__ = "user_sessions"
    user_id: Mapped[str] = fk("users", False)
    tenant_id: Mapped[str | None] = fk("tenants")
    token_hash: Mapped[str] = s(64, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    ip: Mapped[str] = s(60)
    agent: Mapped[str] = s(300)


class LoginAttempt(Row, Base):
    __tablename__ = "login_attempts"
    email: Mapped[str] = s(200, index=True)
    ip: Mapped[str] = s(60, index=True)
    ok: Mapped[bool] = mapped_column(Boolean)


class Membership(Owned, Base):
    __tablename__ = "tenant_memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)
    user_id: Mapped[str] = fk("users", False)
    role: Mapped[str] = s(30)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    client_id: Mapped[str | None] = fk("clients")
    designation: Mapped[str] = s(80)
    department: Mapped[str] = s(80)
    skills: Mapped[str] = s(300)
    weekly_hours: Mapped[int] = mapped_column(Integer, default=40)


class RolePermission(Owned, Base):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("tenant_id", "role"),)
    role: Mapped[str] = s(30)
    permissions: Mapped[list] = mapped_column(JSON, default=list)


class Invitation(Owned, Base):
    __tablename__ = "invitations"
    email: Mapped[str] = s()
    name: Mapped[str] = s(120)
    role: Mapped[str] = s(30)
    client_id: Mapped[str | None] = fk("clients")
    token_hash: Mapped[str] = s(64, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)


class ActivityLog(Owned, Base):
    __tablename__ = "activity_logs"
    __table_args__ = (UniqueConstraint("tenant_id", "seq"),)
    seq: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = s(80, index=True)
    entity: Mapped[str] = s(60)
    entity_id: Mapped[str] = s(40, index=True)
    client_id: Mapped[str | None] = fk("clients")
    detail: Mapped[str] = s(600)
    prev_hash: Mapped[str] = s(64)
    hash: Mapped[str] = s(64)


class Notification(Owned, Base):
    __tablename__ = "notifications"
    user_id: Mapped[str] = fk("users", False)
    title: Mapped[str] = s(300)
    link: Mapped[str] = s(300)
    dedupe: Mapped[str] = s(200, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)


# ---------------------------------------------------------------- clients
class Client(Owned, Base):
    __tablename__ = "clients"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    code: Mapped[str] = s(30)
    name: Mapped[str] = s(200, index=True)
    trade_name: Mapped[str] = s()
    entity_type: Mapped[str] = s(60)
    pan: Mapped[str] = mapped_column(EncryptedString(), default="")
    tan: Mapped[str] = mapped_column(EncryptedString(), default="")
    cin: Mapped[str] = s(30)
    email: Mapped[str] = s()
    phone: Mapped[str] = s(40)
    address: Mapped[str] = txt()
    industry: Mapped[str] = s(120)
    incorporated_on: Mapped[date | None] = mapped_column(Date)
    onboarded_on: Mapped[date | None] = mapped_column(Date)
    partner_id: Mapped[str | None] = fk("users")
    manager_id: Mapped[str | None] = fk("users")
    status: Mapped[str] = s(20, "Prospect")
    services: Mapped[list] = mapped_column(JSON, default=list)
    checklist: Mapped[dict] = mapped_column(JSON, default=dict)
    risk_level: Mapped[str] = s(20, "Not assessed")
    risk_reason: Mapped[str] = txt()
    risk_by: Mapped[str | None] = fk("users")
    notes: Mapped[str] = txt()


class ClientContact(Owned, Base):
    __tablename__ = "client_contacts"
    client_id: Mapped[str] = fk("clients", False)
    kind: Mapped[str] = s(40, "Contact")  # Contact, Director, Partner, Signatory, Related party
    name: Mapped[str] = s()
    designation: Mapped[str] = s(100)
    email: Mapped[str] = s()
    phone: Mapped[str] = s(40)


class ClientRegistration(Owned, Base):
    __tablename__ = "client_registrations"
    __table_args__ = (UniqueConstraint("tenant_id", "client_id", "value"),)
    client_id: Mapped[str] = fk("clients", False)
    kind: Mapped[str] = s(20, "GSTIN")
    value: Mapped[str] = s(40)
    state: Mapped[str] = s(60)


class ClientTeam(Owned, Base):
    """Gives a staff member access to one client."""

    __tablename__ = "client_team"
    __table_args__ = (UniqueConstraint("client_id", "user_id"),)
    client_id: Mapped[str] = fk("clients", False)
    user_id: Mapped[str] = fk("users", False)


class Message(Owned, Base):
    __tablename__ = "client_messages"
    client_id: Mapped[str] = fk("clients", False)
    body: Mapped[str] = txt()
    from_client: Mapped[bool] = mapped_column(Boolean, default=False)


class Lead(Owned, Base):
    __tablename__ = "leads"
    name: Mapped[str] = s()
    contact: Mapped[str] = s()
    email: Mapped[str] = s()
    phone: Mapped[str] = s(40)
    source: Mapped[str] = s(80)
    service: Mapped[str] = s(120)
    entity_type: Mapped[str] = s(60)
    stage: Mapped[str] = s(30, "New")
    fee_quote: Mapped[Decimal] = cash()
    follow_up_on: Mapped[date | None] = mapped_column(Date)
    owner_id: Mapped[str | None] = fk("users")
    lost_reason: Mapped[str] = s(300)
    notes: Mapped[str] = txt()
    client_id: Mapped[str | None] = fk("clients")


class Engagement(Owned, Base):
    __tablename__ = "engagements"
    __table_args__ = (UniqueConstraint("tenant_id", "ref"),)
    client_id: Mapped[str] = fk("clients", False)
    ref: Mapped[str] = s(40)
    title: Mapped[str] = s()
    category: Mapped[str] = s(60)
    scope: Mapped[str] = txt()
    financial_year: Mapped[str] = s(9)
    partner_id: Mapped[str | None] = fk("users")
    manager_id: Mapped[str | None] = fk("users")
    fee: Mapped[Decimal] = cash()
    start_on: Mapped[date | None] = mapped_column(Date)
    target_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = s(20, "Draft", index=True)
    status_reason: Mapped[str] = s(400)
    letter_doc_id: Mapped[str | None] = fk("documents")
    client_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    client_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    client_confirmed_by: Mapped[str] = s(120)


# ---------------------------------------------------------------- audit studio
class Audit(Owned, Base):
    __tablename__ = "audit_engagements"
    engagement_id: Mapped[str] = fk("engagements", False, unique=True)
    client_id: Mapped[str] = fk("clients", False)
    audit_type: Mapped[str] = s(60)
    framework: Mapped[str] = s(300)
    period_from: Mapped[date] = mapped_column(Date)
    period_to: Mapped[date] = mapped_column(Date)
    checks: Mapped[dict] = mapped_column(JSON, default=dict)  # acceptance and independence
    plan: Mapped[str] = txt()
    benchmark: Mapped[str] = s(80)
    benchmark_amount: Mapped[Decimal] = cash()
    materiality_pct: Mapped[Decimal] = mapped_column(Money, default=0)
    performance_pct: Mapped[Decimal] = mapped_column(Money, default=0)
    materiality_reason: Mapped[str] = txt()
    status: Mapped[str] = s(20, "Planning")


class AuditRisk(Owned, Base):
    __tablename__ = "audit_risk_assessments"
    audit_id: Mapped[str] = fk("audit_engagements", False)
    area: Mapped[str] = s(80)
    description: Mapped[str] = txt()
    assertion: Mapped[str] = s(80)
    level: Mapped[str] = s(20, "Medium")
    response: Mapped[str] = txt()


class AuditProcedure(Owned, Base):
    __tablename__ = "audit_procedures"
    audit_id: Mapped[str] = fk("audit_engagements", False)
    area: Mapped[str] = s(80)
    title: Mapped[str] = s(400)
    assertion: Mapped[str] = s(80)
    assignee_id: Mapped[str | None] = fk("users")
    status: Mapped[str] = s(20, "Not started")
    result: Mapped[str] = txt()


class ImportBatch(Owned, Base):
    __tablename__ = "import_batches"
    client_id: Mapped[str] = fk("clients", False)
    audit_id: Mapped[str | None] = fk("audit_engagements")
    kind: Mapped[str] = s(20)  # tb, gl, purchase, gstr2b
    filename: Mapped[str] = s(300)
    sha256: Mapped[str] = s(64)
    storage_key: Mapped[str] = s(200)
    period: Mapped[str] = s(12)
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    rows_ok: Mapped[int] = mapped_column(Integer, default=0)
    rows_bad: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    totals: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class TBLine(Owned, Base):
    __tablename__ = "trial_balances"
    batch_id: Mapped[str] = fk("import_batches", False)
    client_id: Mapped[str] = fk("clients", False)
    row_no: Mapped[int] = mapped_column(Integer)
    account: Mapped[str] = s()
    group: Mapped[str] = mapped_column("account_group", String(120), default="")
    debit: Mapped[Decimal] = cash()
    credit: Mapped[Decimal] = cash()


class GLEntry(Owned, Base):
    __tablename__ = "journal_entry_lines"
    batch_id: Mapped[str] = fk("import_batches", False)
    client_id: Mapped[str] = fk("clients", False)
    row_no: Mapped[int] = mapped_column(Integer)
    date: Mapped[date] = mapped_column(Date)
    voucher_no: Mapped[str] = s(80)
    voucher_type: Mapped[str] = s(60)
    account: Mapped[str] = s()
    party: Mapped[str] = s()
    narration: Mapped[str] = txt()
    debit: Mapped[Decimal] = cash()
    credit: Mapped[Decimal] = cash()


class AuditException(Owned, Base):
    __tablename__ = "audit_exceptions"
    __table_args__ = (UniqueConstraint("audit_id", "fingerprint"),)
    audit_id: Mapped[str] = fk("audit_engagements", False)
    rule: Mapped[str] = s(40)
    title: Mapped[str] = s(300)
    explanation: Mapped[str] = txt()
    severity: Mapped[str] = s(10)
    amount: Mapped[Decimal] = cash()
    source_ids: Mapped[list] = mapped_column(JSON, default=list)
    source: Mapped[str] = s(10, "gl")
    fingerprint: Mapped[str] = s(64)
    status: Mapped[str] = s(20, "Open")
    note: Mapped[str] = txt()
    reviewed_by: Mapped[str | None] = fk("users")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class AuditSample(Owned, Base):
    __tablename__ = "audit_samples"
    audit_id: Mapped[str] = fk("audit_engagements", False)
    name: Mapped[str] = s()
    method: Mapped[str] = s(20)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    population: Mapped[str] = s(400)
    population_count: Mapped[int] = mapped_column(Integer, default=0)
    population_value: Mapped[Decimal] = cash()
    items: Mapped[list] = mapped_column(JSON, default=list)
    results: Mapped[dict] = mapped_column(JSON, default=dict)
    exclusions: Mapped[str] = txt()
    approved_by: Mapped[str | None] = fk("users")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)


class Workpaper(Owned, Base):
    __tablename__ = "audit_workpapers"
    __table_args__ = (UniqueConstraint("audit_id", "ref"),)
    audit_id: Mapped[str] = fk("audit_engagements", False)
    ref: Mapped[str] = s(20)
    area: Mapped[str] = s(80)
    title: Mapped[str] = s(300)
    procedure_id: Mapped[str | None] = fk("audit_procedures")
    sample_id: Mapped[str | None] = fk("audit_samples")
    objective: Mapped[str] = txt()
    assertion: Mapped[str] = s(80)
    source_refs: Mapped[str] = txt()
    work_done: Mapped[str] = txt()
    exceptions: Mapped[str] = txt()
    conclusion: Mapped[str] = txt()
    status: Mapped[str] = s(20, "Draft")
    version: Mapped[int] = mapped_column(Integer, default=1)
    preparer_id: Mapped[str | None] = fk("users")
    prepared_at: Mapped[datetime | None] = mapped_column(DateTime)
    reviewer_id: Mapped[str | None] = fk("users")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    approver_id: Mapped[str | None] = fk("users")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)


class WorkpaperEvent(Owned, Base):
    """Append-only history. Holds a full copy of the workpaper at each step."""

    __tablename__ = "audit_workpaper_versions"
    workpaper_id: Mapped[str] = fk("audit_workpapers", False)
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = s(40)
    comment: Mapped[str] = txt()
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)


class ReviewNote(Owned, Base):
    __tablename__ = "audit_review_notes"
    audit_id: Mapped[str] = fk("audit_engagements", False)
    workpaper_id: Mapped[str] = fk("audit_workpapers", False)
    text: Mapped[str] = txt()
    response: Mapped[str] = txt()
    status: Mapped[str] = s(20, "Open")
    resolved_by: Mapped[str | None] = fk("users")


class Observation(Owned, Base):
    __tablename__ = "audit_observations"
    audit_id: Mapped[str] = fk("audit_engagements", False)
    area: Mapped[str] = s(80)
    title: Mapped[str] = s(300)
    detail: Mapped[str] = txt()
    recommendation: Mapped[str] = txt()
    management_response: Mapped[str] = txt()
    severity: Mapped[str] = s(20, "Medium")
    status: Mapped[str] = s(20, "Open")


class AuditReport(Owned, Base):
    __tablename__ = "audit_report_records"
    audit_id: Mapped[str] = fk("audit_engagements", False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = s(300)
    body: Mapped[str] = txt()
    status: Mapped[str] = s(20, "Draft")
    signed_by: Mapped[str | None] = fk("users")
    signed_at: Mapped[datetime | None] = mapped_column(DateTime)
    membership_no: Mapped[str] = s(40)
    udin: Mapped[str] = s(40)


# ---------------------------------------------------------------- documents
class Document(Owned, Base):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_doc_group", "group_id", "version"),)
    client_id: Mapped[str] = fk("clients", False)
    engagement_id: Mapped[str | None] = fk("engagements")
    workpaper_id: Mapped[str | None] = fk("audit_workpapers")
    group_id: Mapped[str] = mapped_column(U, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    latest: Mapped[bool] = mapped_column(Boolean, default=True)
    name: Mapped[str] = s(300)
    category: Mapped[str] = s(60)
    tags: Mapped[str] = s(300)
    mime: Mapped[str] = s(120)
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = s(64, index=True)
    storage_key: Mapped[str] = s(200)
    text: Mapped[str] = txt()
    text_status: Mapped[str] = s(60)
    scan_status: Mapped[str] = s(60, "Not scanned (no scanner configured)")
    expires_on: Mapped[date | None] = mapped_column(Date)
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class DocumentRequest(Owned, Base):
    __tablename__ = "document_requests"
    client_id: Mapped[str] = fk("clients", False)
    engagement_id: Mapped[str | None] = fk("engagements")
    title: Mapped[str] = s(300)
    details: Mapped[str] = txt()
    due_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = s(20, "Requested")
    document_id: Mapped[str | None] = fk("documents")


# ---------------------------------------------------------------- work
class Task(Owned, Base):
    __tablename__ = "tasks"
    title: Mapped[str] = s(300)
    description: Mapped[str] = txt()
    client_id: Mapped[str | None] = fk("clients")
    engagement_id: Mapped[str | None] = fk("engagements")
    obligation_id: Mapped[str | None] = fk("compliance_obligations")
    assignee_id: Mapped[str | None] = fk("users")
    reviewer_id: Mapped[str | None] = fk("users")
    priority: Mapped[str] = s(20, "Medium")
    start_on: Mapped[date | None] = mapped_column(Date)
    due_on: Mapped[date | None] = mapped_column(Date, index=True)
    status: Mapped[str] = s(30, "Open", index=True)
    checklist: Mapped[list] = mapped_column(JSON, default=list)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class TaskComment(Owned, Base):
    __tablename__ = "task_comments"
    task_id: Mapped[str] = fk("tasks", False)
    body: Mapped[str] = txt()


class TimeEntry(Owned, Base):
    __tablename__ = "timesheets"
    user_id: Mapped[str] = fk("users", False)
    client_id: Mapped[str | None] = fk("clients")
    engagement_id: Mapped[str | None] = fk("engagements")
    work_date: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    billable: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str] = s(400)


# ---------------------------------------------------------------- compliance and tax
class ComplianceRule(Owned, Base):
    __tablename__ = "compliance_rules"
    __table_args__ = (UniqueConstraint("tenant_id", "code", "version"),)
    code: Mapped[str] = s(40)
    version: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = s()
    category: Mapped[str] = s(30)
    authority: Mapped[str] = s(120)
    jurisdiction: Mapped[str] = s(60, "India")
    entity_types: Mapped[list] = mapped_column(JSON, default=list)  # empty = all
    needs: Mapped[str] = s(20)  # "", GSTIN, TAN, CIN
    schedule: Mapped[dict] = mapped_column(JSON, default=dict)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = s(500)
    notes: Mapped[str] = txt()
    status: Mapped[str] = s(20, "Draft")
    approved_by: Mapped[str | None] = fk("users")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)


class Obligation(Owned, Base):
    __tablename__ = "compliance_obligations"
    __table_args__ = (UniqueConstraint("tenant_id", "client_id", "rule_code", "period", "registration"),)
    client_id: Mapped[str] = fk("clients", False)
    rule_id: Mapped[str | None] = fk("compliance_rules")
    rule_code: Mapped[str] = s(40)
    name: Mapped[str] = s()
    category: Mapped[str] = s(30, index=True)
    registration: Mapped[str] = s(40)
    financial_year: Mapped[str] = s(9)
    period: Mapped[str] = s(20)
    due_on: Mapped[date] = mapped_column(Date, index=True)
    internal_due_on: Mapped[date | None] = mapped_column(Date)
    assignee_id: Mapped[str | None] = fk("users")
    reviewer_id: Mapped[str | None] = fk("users")
    status: Mapped[str] = s(30, "Not Started", index=True)
    filing_ref: Mapped[str] = s(80)
    filed_on: Mapped[date | None] = mapped_column(Date)
    amount: Mapped[Decimal] = cash()
    notes: Mapped[str] = txt()
    submitted_by: Mapped[str | None] = fk("users")
    approved_by: Mapped[str | None] = fk("users")


class GstInvoice(Owned, Base):
    __tablename__ = "gst_transactions"
    batch_id: Mapped[str] = fk("import_batches", False)
    client_id: Mapped[str] = fk("clients", False)
    row_no: Mapped[int] = mapped_column(Integer)
    supplier_gstin: Mapped[str] = s(20)
    supplier: Mapped[str] = s()
    invoice_no: Mapped[str] = s(80)
    invoice_date: Mapped[date] = mapped_column(Date)
    taxable: Mapped[Decimal] = cash()
    igst: Mapped[Decimal] = cash()
    cgst: Mapped[Decimal] = cash()
    sgst: Mapped[Decimal] = cash()


class GstRecon(Owned, Base):
    __tablename__ = "gst_reconciliations"
    client_id: Mapped[str] = fk("clients", False)
    gstin: Mapped[str] = s(20)
    period: Mapped[str] = s(7)  # YYYY-MM
    purchase_batch_id: Mapped[str] = fk("import_batches", False)
    portal_batch_id: Mapped[str] = fk("import_batches", False)
    tolerance: Mapped[Decimal] = cash()
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = s(20, "In review")
    approved_by: Mapped[str | None] = fk("users")


class GstReconItem(Owned, Base):
    __tablename__ = "gst_reconciliation_items"
    recon_id: Mapped[str] = fk("gst_reconciliations", False)
    bucket: Mapped[str] = s(40)
    purchase_id: Mapped[str | None] = fk("gst_transactions")
    portal_id: Mapped[str | None] = fk("gst_transactions")
    supplier_gstin: Mapped[str] = s(20)
    supplier: Mapped[str] = s()
    invoice_no: Mapped[str] = s(80)
    taxable_diff: Mapped[Decimal] = cash()
    tax_diff: Mapped[Decimal] = cash()
    books_tax: Mapped[Decimal] = cash()
    portal_tax: Mapped[Decimal] = cash()
    explanation: Mapped[str] = s(400)
    decision: Mapped[str] = s(30)
    note: Mapped[str] = txt()


class Notice(Owned, Base):
    __tablename__ = "notices"
    client_id: Mapped[str] = fk("clients", False)
    category: Mapped[str] = s(40)
    authority: Mapped[str] = s()
    reference: Mapped[str] = s(120)
    notice_date: Mapped[date | None] = mapped_column(Date)
    due_on: Mapped[date | None] = mapped_column(Date)
    hearing_on: Mapped[date | None] = mapped_column(Date)
    issue: Mapped[str] = txt()
    assignee_id: Mapped[str | None] = fk("users")
    document_id: Mapped[str | None] = fk("documents")
    draft_response: Mapped[str] = txt()
    status: Mapped[str] = s(30, "Registered")
    drafted_by: Mapped[str | None] = fk("users")
    approved_by: Mapped[str | None] = fk("users")
    submission_ref: Mapped[str] = s(120)
    submitted_on: Mapped[date | None] = mapped_column(Date)


# ---------------------------------------------------------------- billing
class Invoice(Owned, Base):
    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)
    client_id: Mapped[str] = fk("clients", False)
    engagement_id: Mapped[str | None] = fk("engagements")
    number: Mapped[str | None] = s(40, None, nullable=True)
    service: Mapped[str] = s(80)
    issue_date: Mapped[date | None] = mapped_column(Date, index=True)
    due_on: Mapped[date | None] = mapped_column(Date)
    items: Mapped[list] = mapped_column(JSON, default=list)
    subtotal: Mapped[Decimal] = cash()
    tax_rate: Mapped[Decimal] = mapped_column(Money, default=0)
    tax: Mapped[Decimal] = cash()
    total: Mapped[Decimal] = cash()
    paid: Mapped[Decimal] = cash()
    status: Mapped[str] = s(20, "Draft")
    cancel_reason: Mapped[str] = s(300)


class Payment(Owned, Base):
    __tablename__ = "payments"
    client_id: Mapped[str] = fk("clients", False)
    invoice_id: Mapped[str] = fk("invoices", False)
    amount: Mapped[Decimal] = cash()
    received_on: Mapped[date] = mapped_column(Date, index=True)
    mode: Mapped[str] = s(40)
    reference: Mapped[str] = s(120)


# ---------------------------------------------------------------- AI
class AIExecution(Owned, Base):
    __tablename__ = "ai_executions"
    client_id: Mapped[str | None] = fk("clients")
    audit_id: Mapped[str | None] = fk("audit_engagements")
    agent: Mapped[str] = s(30, index=True)
    prompt_version: Mapped[str] = s(20)
    question: Mapped[str] = txt()
    provider: Mapped[str] = s(30)
    model: Mapped[str] = s(80)
    facts: Mapped[list] = mapped_column(JSON, default=list)
    actions: Mapped[list] = mapped_column(JSON, default=list)
    output: Mapped[str] = txt()
    status: Mapped[str] = s(20, "Draft")  # Draft, Approved, Edited, Rejected, Failed
    error: Mapped[str] = s(400)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    reviewed_by: Mapped[str | None] = fk("users")
    feedback: Mapped[str] = txt()
