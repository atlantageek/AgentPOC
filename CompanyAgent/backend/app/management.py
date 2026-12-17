"""Tenant-management endpoints protected by the configured global/tenant admin."""

from uuid import UUID
import secrets

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from typing import Literal

from .auth import GLOBAL_ADMIN_ID, TenantAdmin, create_token, hash_password, require_tenant_admin, verify_password
from .config import settings

router = APIRouter(prefix="/management", tags=["temporary tenant management"])


class ManagementLogin(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


@router.post("/auth/login")
def management_login(payload: ManagementLogin):
    if payload.username == settings.tenant_admin_username and secrets.compare_digest(payload.password, settings.auth_secret):
        return {
            "access_token": create_token(GLOBAL_ADMIN_ID),
            "user": {"id": GLOBAL_ADMIN_ID, "display_name": "Tenant administrator", "tenant_id": None},
            "is_global_admin": True,
        }
    with admin_connection() as conn:
        row = conn.execute(
            "select id, display_name, tenant_id, password_hash from users where auth_subject = %s and is_tenant_admin and disabled_at is null",
            (payload.username,),
        ).fetchone()
    if not row or not verify_password(payload.password, row[3]):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return {"access_token": create_token(row[0]), "user": {"id": row[0], "display_name": row[1], "tenant_id": row[2]}, "is_global_admin": False}


class NewTenant(BaseModel):
    name: str
    created_by: UUID | None = None


class NewUser(BaseModel):
    auth_subject: str = Field(min_length=1)
    password: str = Field(min_length=8)
    display_name: str | None = None
    email: str | None = None
    tenant_id: UUID | None = None
    is_tenant_admin: bool = False


class NewPassword(BaseModel):
    password: str = Field(min_length=8)


class UpdateUser(BaseModel):
    display_name: str | None = None
    email: str | None = None


class Membership(BaseModel):
    tenant_id: UUID
    user_id: UUID
    role: Literal["owner", "admin", "member"] = "member"


def admin_connection():
    # This deliberately bypasses application RLS for the temporary admin UI.
    # The database role must be allowed to set row_security=off.
    conn = psycopg.connect(settings.database_url)
    conn.execute("set local row_security = off")
    return conn


@router.get("/tenants")
def list_all_tenants(admin: TenantAdmin = Depends(require_tenant_admin)):
    with admin_connection() as conn:
        if admin.tenant_id:
            return conn.execute("select id, name, created_at, archived_at from tenants where id = %s", (admin.tenant_id,)).fetchall()
        return conn.execute("select id, name, created_at, archived_at from tenants order by name").fetchall()


@router.post("/tenants")
def create_tenant(payload: NewTenant, admin: TenantAdmin = Depends(require_tenant_admin)):
    if admin.tenant_id:
        raise HTTPException(status_code=403, detail="Only the global tenant administrator can create tenants")
    with admin_connection() as conn:
        row = conn.execute(
            "insert into tenants (name, created_by) values (%s, %s) returning id, name",
            (payload.name, payload.created_by),
        ).fetchone()
        conn.execute(
            "update users set tenant_id = %s, tenant_role = 'owner' where id = %s and tenant_id is null",
            (row[0], payload.created_by),
        )
        return {"id": row[0], "name": row[1]}


@router.get("/users")
def list_users(tenant_id: UUID | None = Query(default=None), admin: TenantAdmin = Depends(require_tenant_admin)):
    target_tenant = admin.tenant_id or tenant_id
    if target_tenant is None:
        return []
    if admin.tenant_id and target_tenant != admin.tenant_id:
        raise HTTPException(status_code=403, detail="Users can only be viewed in your tenant")
    with admin_connection() as conn:
        return conn.execute("select id, auth_subject, display_name, email, tenant_id, tenant_role, is_tenant_admin from users where tenant_id = %s order by display_name, auth_subject", (target_tenant,)).fetchall()


@router.post("/users")
def create_user(payload: NewUser, admin: TenantAdmin = Depends(require_tenant_admin)):
    tenant_id = payload.tenant_id if admin.tenant_id is None else admin.tenant_id
    if tenant_id is None:
        raise HTTPException(status_code=400, detail="Select a tenant before adding users")
    if admin.tenant_id is not None and payload.tenant_id not in (None, admin.tenant_id):
        raise HTTPException(status_code=403, detail="Users can only be added to your tenant")
    with admin_connection() as conn:
        row = conn.execute(
            "insert into users (auth_subject, password_hash, display_name, email, tenant_id, is_tenant_admin) values (%s, %s, %s, %s, %s, %s) returning id, auth_subject, display_name, email",
            (payload.auth_subject, hash_password(payload.password), payload.display_name, payload.email, tenant_id, payload.is_tenant_admin if admin.tenant_id is None else False),
        ).fetchone()
        return dict(zip(("id", "auth_subject", "display_name", "email"), row))


@router.patch("/users/{user_id}")
def update_user(user_id: UUID, payload: UpdateUser, admin: TenantAdmin = Depends(require_tenant_admin)):
    with admin_connection() as conn:
        if admin.tenant_id:
            result = conn.execute(
                "update users set display_name = %s, email = %s where id = %s and tenant_id = %s",
                (payload.display_name, payload.email, user_id, admin.tenant_id),
            )
        else:
            result = conn.execute(
                "update users set display_name = %s, email = %s where id = %s",
                (payload.display_name, payload.email, user_id),
            )
        if result.rowcount != 1:
            raise HTTPException(status_code=404, detail="User not found in your tenant")
    return {"status": "ok"}


@router.post("/users/{user_id}/password")
def reset_password(user_id: UUID, payload: NewPassword, admin: TenantAdmin = Depends(require_tenant_admin)):
    with admin_connection() as conn:
        if admin.tenant_id:
            result = conn.execute(
                "update users set password_hash = %s where id = %s and tenant_id = %s",
                (hash_password(payload.password), user_id, admin.tenant_id),
            )
        else:
            result = conn.execute(
                "update users set password_hash = %s where id = %s",
                (hash_password(payload.password), user_id),
            )
        if result.rowcount != 1:
            raise HTTPException(status_code=404, detail="User not found in your tenant")
    return {"status": "ok"}


@router.delete("/users/{user_id}")
def remove_user(user_id: UUID, admin: TenantAdmin = Depends(require_tenant_admin)):
    if user_id == admin.user_id:
        raise HTTPException(status_code=400, detail="You cannot remove yourself")
    with admin_connection() as conn:
        if admin.tenant_id:
            result = conn.execute(
                "update users set tenant_id = null, tenant_role = 'member', is_tenant_admin = false where id = %s and tenant_id = %s",
                (user_id, admin.tenant_id),
            )
        else:
            result = conn.execute(
                "update users set tenant_id = null, tenant_role = 'member', is_tenant_admin = false where id = %s",
                (user_id,),
            )
        if result.rowcount != 1:
            raise HTTPException(status_code=404, detail="User not found in your tenant")
    return {"status": "ok"}


@router.post("/memberships")
def add_membership(payload: Membership, admin: TenantAdmin = Depends(require_tenant_admin)):
    if admin.tenant_id and payload.tenant_id != admin.tenant_id:
        raise HTTPException(status_code=403, detail="Users can only be assigned to your tenant")
    with admin_connection() as conn:
        result = conn.execute(
            "update users set tenant_id = %s, tenant_role = %s where id = %s and tenant_id is null",
            (payload.tenant_id, payload.role, payload.user_id),
        )
        if result.rowcount != 1:
            raise HTTPException(status_code=409, detail="User already belongs to a tenant")
        return {"status": "ok", "role": payload.role}
