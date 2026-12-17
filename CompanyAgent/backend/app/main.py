from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .auth import create_token, current_user_id, hash_password, require_tenant_admin, verify_password
from .auth import TenantAdmin
from .config import settings
from .db import admin_connection, connection
from .management import router as management_router
from .migrations import run_migrations


@asynccontextmanager
async def lifespan(_app: FastAPI):
    run_migrations(settings.database_url, Path(__file__).resolve().parents[2] / "migrations")
    yield


app = FastAPI(title="CompanyAgent API", version="0.1.0", lifespan=lifespan)
cors_origins = [origin.strip() for origin in settings.cors_origins.split(",")]
allow_any_origin = settings.cors_origins.strip() == "*"
app.include_router(management_router)
app.add_middleware(
    CORSMiddleware,
    # Reflect any requesting origin in development instead of returning a
    # wildcard. This also works when browsers send Authorization credentials.
    allow_origins=[] if allow_any_origin else cors_origins,
    allow_origin_regex=r".*" if allow_any_origin else None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class Tenant(BaseModel):
    id: UUID
    name: str


class NewProject(BaseModel):
    name: str = Field(min_length=1)
    description: str | None = None


class UpdateProject(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    description: str | None = None


class AddProjectMember(BaseModel):
    user_id: UUID
    role: Literal["administrator", "contributor", "watcher"] = "contributor"


class UserSummary(BaseModel):
    id: UUID
    display_name: str | None = None
    username: str
    email: str | None = None
    is_tenant_admin: bool = False


class ProjectMember(BaseModel):
    id: UUID
    display_name: str | None = None
    username: str
    role: str


class Project(BaseModel):
    id: UUID
    tenant_id: UUID
    creator_user_id: UUID
    name: str
    description: str | None = None
    status: str


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class LoginResponse(BaseModel):
    access_token: str
    user: "CurrentUser"


class CurrentUser(BaseModel):
    id: UUID
    display_name: str | None = None
    tenant_id: UUID | None = None
    tenant_name: str | None = None
    is_tenant_admin: bool = False


@app.post("/api/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest):
    with admin_connection() as conn:
        row = conn.execute(
            """select u.id, u.display_name, t.id, t.name, u.password_hash, u.is_tenant_admin
               from users u left join tenants t on t.id = u.tenant_id and t.archived_at is null
               where u.auth_subject = %s and u.auth_subject <> 'admin' and u.disabled_at is null limit 1""", 
            (payload.username,),
        ).fetchone()
    if not row or not verify_password(payload.password, row[4]):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    user = CurrentUser(id=row[0], display_name=row[1], tenant_id=row[2], tenant_name=row[3], is_tenant_admin=row[5])
    return LoginResponse(access_token=create_token(user.id), user=user)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/me", response_model=CurrentUser)
def current_user(user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute("""select u.id, u.display_name, t.id, t.name, u.is_tenant_admin
            from users u left join tenants t on t.id = u.tenant_id and t.archived_at is null
            where u.id = %s limit 1""", (user_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        return CurrentUser(id=row[0], display_name=row[1], tenant_id=row[2], tenant_name=row[3], is_tenant_admin=row[4])


@app.get("/api/tenants", response_model=list[Tenant])
def list_tenants(user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute("select id, name from tenants where archived_at is null order by name")
        return [Tenant(id=row[0], name=row[1]) for row in cur.fetchall()]


@app.post("/api/tenants/{tenant_id}/projects", response_model=Project, status_code=201)
def create_project(tenant_id: UUID, payload: NewProject, user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute(
            """insert into projects (tenant_id, creator_user_id, name, description)
               values (%s, %s, %s, %s) returning id, tenant_id, creator_user_id, name, description, status""",
            (tenant_id, user_id, payload.name, payload.description),
        )
        row = cur.fetchone()
        cur.execute(
            "insert into project_members (project_id, tenant_id, user_id, role, added_by) values (%s, %s, %s, 'creator', %s)",
            (row[0], tenant_id, user_id, user_id),
        )
        return Project(id=row[0], tenant_id=row[1], creator_user_id=row[2], name=row[3], description=row[4], status=row[5])


@app.get("/api/tenants/{tenant_id}/users", response_model=list[UserSummary])
def list_tenant_users(tenant_id: UUID, user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute("select tenant_id from users where id = %s", (user_id,))
        if (row := cur.fetchone()) is None or row[0] != tenant_id:
            raise HTTPException(status_code=403, detail="You can only view users in your tenant")
        cur.execute("select id, display_name, auth_subject, email, is_tenant_admin from users where tenant_id = %s and disabled_at is null order by display_name, auth_subject", (tenant_id,))
        return [UserSummary(id=row[0], display_name=row[1], username=row[2], email=row[3], is_tenant_admin=row[4]) for row in cur.fetchall()]


@app.get("/api/projects/{project_id}/members", response_model=list[ProjectMember])
def list_project_members(project_id: UUID, user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute("""select u.id, u.display_name, u.auth_subject, pm.role
                       from project_members pm join users u on u.id = pm.user_id
                       where pm.project_id = %s order by u.display_name, u.auth_subject""", (project_id,))
        return [ProjectMember(id=row[0], display_name=row[1], username=row[2], role=row[3]) for row in cur.fetchall()]


@app.post("/api/projects/{project_id}/members", status_code=201)
def add_project_member(project_id: UUID, payload: AddProjectMember, user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute("select tenant_id from projects where id = %s", (project_id,))
        project = cur.fetchone()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        cur.execute("insert into project_members (project_id, tenant_id, user_id, role, added_by) values (%s, %s, %s, %s, %s) on conflict (project_id, user_id) do update set role = excluded.role", (project_id, project[0], payload.user_id, payload.role, user_id))
    return {"status": "ok", "project_id": project_id, "user_id": payload.user_id, "role": payload.role}


@app.patch("/api/projects/{project_id}/members/{member_user_id}")
def update_project_member(project_id: UUID, member_user_id: UUID, payload: AddProjectMember, user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute("update project_members set role = %s where project_id = %s and user_id = %s returning user_id", (payload.role, project_id, member_user_id))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Project member not found")
    return {"status": "ok"}


@app.delete("/api/projects/{project_id}/members/{member_user_id}")
def remove_project_member(project_id: UUID, member_user_id: UUID, user_id: UUID = Depends(current_user_id)):
    if member_user_id == user_id:
        raise HTTPException(status_code=400, detail="Project creators cannot remove themselves")
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute("delete from project_members where project_id = %s and user_id = %s returning user_id", (project_id, member_user_id))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Project member not found")
    return {"status": "ok"}


@app.get("/api/tenants/{tenant_id}/projects", response_model=list[Project])
def list_projects(tenant_id: UUID, user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute(
            """select id, tenant_id, creator_user_id, name, description, status
               from projects
               where tenant_id = %s and archived_at is null
               order by name""",
            (tenant_id,),
        )
        rows = cur.fetchall()
        # RLS makes unauthorized tenants indistinguishable from empty tenants.
        return [Project(id=row[0], tenant_id=row[1], creator_user_id=row[2], name=row[3], description=row[4], status=row[5]) for row in rows]


@app.patch("/api/projects/{project_id}", response_model=Project)
def update_project(project_id: UUID, payload: UpdateProject, user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute(
            """update projects set name = coalesce(%s, name), description = %s
               where id = %s returning id, tenant_id, creator_user_id, name, description, status""",
            (payload.name, payload.description, project_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found or not editable")
    return Project(id=row[0], tenant_id=row[1], creator_user_id=row[2], name=row[3], description=row[4], status=row[5])


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: UUID, admin: TenantAdmin = Depends(require_tenant_admin)):
    if admin.tenant_id is None:
        with admin_connection() as conn:
            row = conn.execute("delete from projects where id = %s returning id", (project_id,)).fetchone()
    else:
        with connection(admin.user_id) as conn, conn.cursor() as cur:
            cur.execute(
                "delete from projects where id = %s and tenant_id = %s returning id",
                (project_id, admin.tenant_id),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found in your tenant")
    return {"status": "deleted", "project_id": project_id}


@app.get("/api/tenants/{tenant_id}", response_model=Tenant)
def get_tenant(tenant_id: UUID, user_id: UUID = Depends(current_user_id)):
    with connection(user_id) as conn, conn.cursor() as cur:
        cur.execute("select id, name from tenants where id = %s and archived_at is null", (tenant_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Tenant not found")
        return Tenant(id=row[0], name=row[1])
