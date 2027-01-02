"""/api/v1: company administration, audit trail, signatures and files."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.download import file_response
from app.services.common import Pending

router = APIRouter(prefix="/api/v1", tags=["administration"])


# ---- people ------------------------------------------------------------------
@router.get("/users")
def list_users(request: Request, search: str | None = None, status: str | None = None,
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
               svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.users.list(db, st.principal, search=search, status=status, limit=limit, offset=offset)


@router.post("/users", status_code=201)
def create_user(body: s.UserCreateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.users.create(db, st.principal, username=body.username, full_name=body.full_name,
                                email=body.email, job_title=body.job_title, department_id=body.department_id,
                                role_ids=body.role_ids)


@router.patch("/users/{user_id}")
def update_user(user_id: uuid.UUID, body: s.UserUpdateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.users.update(db, st.principal, user_id, full_name=body.full_name, email=body.email,
                                job_title=body.job_title, department_id=body.department_id,
                                row_version=body.row_version, reason=body.reason)


@router.post("/users/{user_id}/status")
def set_user_status(user_id: uuid.UUID, body: s.StatusIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.users.set_status(db, st.principal, user_id, status=body.status, row_version=body.row_version,
                                    reason=body.reason)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: uuid.UUID, body: s.ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.users.reset_password(db, st.principal, user_id, reason=body.reason)


@router.post("/users/{user_id}/reset-mfa", status_code=204)
def reset_mfa(user_id: uuid.UUID, body: s.ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.users.reset_mfa(db, st.principal, user_id, reason=body.reason)
    return Response(status_code=204)


@router.post("/users/{user_id}/badge", status_code=204)
def set_badge(user_id: uuid.UUID, body: s.BadgeIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.users.set_badge(db, st.principal, svc.auth, user_id, badge=body.badge, pin=body.pin, reason=body.reason)
    return Response(status_code=204)


@router.post("/users/{user_id}/roles", status_code=201)
def assign_role(user_id: uuid.UUID, body: s.AssignRoleIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return {"id": svc.users.assign_role(db, st.principal, user_id, role_id=body.role_id,
                                            department_id=body.department_id, valid_from=body.valid_from,
                                            valid_to=body.valid_to)}


@router.post("/role-assignments/{assignment_id}/end", status_code=204)
def end_assignment(assignment_id: uuid.UUID, body: s.ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.users.end_assignment(db, st.principal, assignment_id, reason=body.reason)
    return Response(status_code=204)


# ---- roles -------------------------------------------------------------------
@router.get("/permissions")
def permissions(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.roles.permissions(db, st.principal)


@router.get("/roles")
def list_roles(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.roles.list(db, st.principal)


@router.post("/roles", status_code=201)
def create_role(body: s.RoleCreateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.roles.create(db, st.principal, code=body.code, name=body.name, description=body.description,
                                permissions=body.permissions)


class MobileIn(s.Model):
    mobile: str | None = Field(default=None, max_length=20)
    reason: str = Field(min_length=1, max_length=1000)


@router.post("/users/{user_id}/mobile")
def set_mobile(user_id: uuid.UUID, body: MobileIn, request: Request, svc: Services = Depends(services)):
    """The number SMS notifications go to."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.users.set_mobile(db, st.principal, user_id, mobile=body.mobile, reason=body.reason)


class RoleSyncIn(s.Model):
    module: str = Field(min_length=2, max_length=40)
    reason: str = Field(min_length=1, max_length=1000)


@router.get("/roles/sync")
def role_sync_preview(request: Request, svc: Services = Depends(services)):
    """What a role sync would add for each module switched on."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.roles.sync_preview(db, st.principal)


@router.post("/roles/sync")
def role_sync(body: RoleSyncIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.roles.sync(db, st.principal, module=body.module, reason=body.reason)


@router.patch("/roles/{role_id}")
def update_role(role_id: uuid.UUID, body: s.RoleUpdateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.roles.update(db, st.principal, role_id, name=body.name, description=body.description,
                                permissions=body.permissions, active=body.active, row_version=body.row_version,
                                reason=body.reason)


# ---- sites and departments ---------------------------------------------------
@router.get("/sites")
def list_sites(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.org.sites(db, st.principal)


@router.post("/sites", status_code=201)
def create_site(body: s.SiteIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.org.create_site(db, st.principal, code=body.code, name=body.name, address=body.address)


@router.get("/departments")
def list_departments(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.org.departments(db, st.principal)


@router.post("/departments", status_code=201)
def create_department(body: s.DepartmentIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.org.create_department(db, st.principal, code=body.code, name=body.name, site_id=body.site_id)


@router.patch("/departments/{department_id}")
def update_department(department_id: uuid.UUID, body: s.DepartmentUpdateIn, request: Request,
                      svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.org.update_department(db, st.principal, department_id, name=body.name, site_id=body.site_id,
                                         active=body.active, row_version=body.row_version, reason=body.reason)


# ---- settings, modules, numbering, support -------------------------------------
@router.get("/settings")
def get_settings(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.company_settings.get(db, st.principal)


@router.patch("/settings")
def update_settings(body: s.SettingsUpdateIn, request: Request, svc: Services = Depends(services)):
    values = body.model_dump(exclude={"row_version", "reason"}, exclude_none=True)
    with svc.auth.request(token(request)) as (db, st):
        return svc.company_settings.update(db, st.principal, values=values, row_version=body.row_version,
                                           reason=body.reason)


@router.get("/branding")
def get_branding(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.branding.get(db, st.principal)


@router.put("/branding")
def save_branding(body: s.BrandingIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.branding.save(db, st.principal, values=body.model_dump(exclude={"row_version", "reason"}),
                                 row_version=body.row_version, reason=body.reason)


@router.get("/modules")
def list_modules(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.modules.list(db, st.principal)


@router.put("/modules/{code}")
def set_module(code: str, body: s.ModuleSetIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        result = svc.modules.set(db, st, code, enabled=body.enabled, row_version=body.row_version,
                                 reason=body.reason, password=body.signature.password,
                                 totp_code=body.signature.code, pending=pending)
    pending.raise_if_any()
    return result


@router.get("/numbering")
def list_numbering(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.numbering.list(db, st.principal)


@router.get("/numbering/preview")
def preview_numbering(pattern: str, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)):
        return {"example": svc.numbering.preview(pattern)}


@router.post("/numbering", status_code=201)
def create_numbering(body: s.NumberingIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.numbering.create(db, st.principal, key=body.key, pattern=body.pattern,
                                    reset_yearly=body.reset_yearly, counter_scope=body.counter_scope)


@router.patch("/numbering/{key}")
def update_numbering(key: str, body: s.NumberingUpdateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.numbering.update(db, st.principal, key, pattern=body.pattern, reset_yearly=body.reset_yearly, counter_scope=body.counter_scope,
                                    row_version=body.row_version, reason=body.reason)


@router.get("/support-grants")
def list_support_grants(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.support.list(db, st.principal)


@router.post("/support-grants", status_code=201)
def create_support_grant(body: s.SupportGrantIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return {"id": svc.support.grant(db, st.principal, clause_ref=body.clause_ref, purpose=body.purpose,
                                        days=body.days)}


@router.post("/support-grants/{grant_id}/revoke", status_code=204)
def revoke_support_grant(grant_id: uuid.UUID, body: s.ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.support.revoke(db, st.principal, grant_id, reason=body.reason)
    return Response(status_code=204)


# ---- audit trail and signatures -------------------------------------------------
@router.get("/audit")
def search_audit(request: Request, table_name: str | None = None, record_id: str | None = None,
                 user_id: uuid.UUID | None = None, action: str | None = None, date_from: dt.datetime | None = None,
                 date_to: dt.datetime | None = None, before_id: int | None = None,
                 limit: int = Query(100, ge=1, le=500), svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.audit.search(db, st.principal, table_name=table_name, record_id=record_id, user_id=user_id,
                                action=action, date_from=date_from, date_to=date_to, before_id=before_id,
                                limit=limit)


@router.post("/audit/verify")
def verify_audit(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.audit.verify(db, st.principal)


def spreadsheet_safe(value: object) -> object:
    """Text that a spreadsheet would run as a formula gets a leading apostrophe. The JSON export stays exact."""
    return f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


@router.get("/audit/export")
def export_audit(request: Request, format: str = Query("json", pattern="^(json|csv)$"),
                 date_from: dt.datetime | None = None, date_to: dt.datetime | None = None,
                 svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        rows = svc.audit.export(db, st.principal, date_from=date_from, date_to=date_to)
        tenant_code = db.must("current_tenant")["code"]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if format == "json":
        body = json.dumps(rows, default=str, ensure_ascii=False)
        return Response(body, media_type="application/json", headers={
            "Content-Disposition": f'attachment; filename="audit-{tenant_code}-{stamp}.json"'})
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    columns = ["id", "occurred_at", "actor", "action", "table_name", "record_id", "changes_text", "reason",
               "signature_id", "prev_hash", "hash"]
    writer.writerow(columns)
    for row in rows:
        writer.writerow([spreadsheet_safe(row.get(c)) for c in columns])  # nosemgrep: csv-writer-injection
    return StreamingResponse(iter([buffer.getvalue()]), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="audit-{tenant_code}-{stamp}.csv"'})


@router.get("/signatures")
def signatures_for_record(record_table: str, record_id: str, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.signatures.for_record(db, st.principal, record_table, record_id)


# ---- files -----------------------------------------------------------------------
@router.post("/files", status_code=201)
async def upload_file(request: Request, file: UploadFile = File(...), retention_class: str = Form("gmp_record"),
                      svc: Services = Depends(services)):
    data = await file.read(svc.settings.max_upload_bytes + 1)
    with svc.auth.request(token(request)) as (db, st):
        return svc.files.upload(db, st, data=data, name=file.filename or "file",
                                content_type=file.content_type or "application/octet-stream",
                                retention_class=retention_class)


@router.get("/files/{file_id}")
def download_file(file_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        meta, data = svc.files.download(db, st, file_id, pending)
    pending.raise_if_any()
    return file_response(meta["original_name"], data or b"", meta["content_type"], headers={"X-Content-SHA256": meta["sha256"]})
