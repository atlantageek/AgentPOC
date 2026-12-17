# Initial PostgreSQL database design

This design uses **tenant** as the top-level isolation boundary. Each user belongs to zero or one tenant; tenant ownership is stored directly on `users`. A user may still own private, personal data before they are assigned to a tenant.

## RLS design rules

1. Every tenant-owned table has a non-null `tenant_id`.
2. Every project-owned table has both `tenant_id` and `project_id`.
3. Personal rows have `owner_user_id` and a nullable `tenant_id` (normally `NULL`).
4. Do not rely on a request-supplied tenant ID for security. The API authenticates the user and sets transaction-local claims:

```sql
select set_config('app.user_id', :user_id, true);
select set_config('app.request_id', :request_id, true);
```

The API connects with a role that cannot bypass RLS. Migrations use a separate owner role. `FORCE ROW LEVEL SECURITY` should be enabled on application tables.

5. Use `SECURITY DEFINER` helper functions owned by a locked-down role to check membership. They must set a safe `search_path` and must not accept a tenant ID as authority.
6. RLS is the database backstop, not the only authorization layer. The service must also check role, tool, agent, and integration permissions before actions.

## Core entities

### Identity and tenant membership

- `users(id, auth_subject, password_hash, display_name, email, tenant_id, created_at)`
- `tenants(id, name, created_by, created_at, archived_at)`

`users.tenant_id` is nullable for unassigned users and has a foreign key to `tenants(id)`. `users.tenant_role` stores `owner`, `admin`, or `member`. Enforce one tenant per user with the direct foreign key; there is no membership join table. Project roles remain in `project_members`. Do not delete users; anonymize or deactivate them.

### Projects

- `projects(id, tenant_id, creator_user_id, name, description, status, created_at, archived_at)`
- `project_members(project_id, tenant_id, user_id, role, added_by, created_at)`

Roles are `creator`, `administrator`, `contributor`, and `watcher`. Keep the creator column separate from membership as required by the README. A deferred constraint trigger can ensure the creator is an active project member with role `creator`.

Use composite foreign keys to prevent accidental cross-tenant references:

```sql
unique (tenant_id, id) on projects
foreign key (tenant_id, project_id)
  references projects (tenant_id, id)
```

### Conversations and agent work

- `conversations(id, tenant_id, project_id, owner_user_id, visibility, title, created_by, created_at)`
- `conversation_members(conversation_id, user_id, role)` (only needed for explicitly private conversations)
- `messages(id, tenant_id, conversation_id, author_user_id, author_kind, body, body_format, metadata jsonb, created_at)`
- `agents(id, tenant_id, project_id, name, configuration jsonb, created_by, archived_at)`
- `agent_runs(id, tenant_id, project_id, conversation_id, agent_id, requested_by_user_id, status, model, started_at, completed_at, usage jsonb)`
- `tool_calls(id, tenant_id, project_id, agent_run_id, requested_by_user_id, tool_key, arguments jsonb, result jsonb, status, integration_id, started_at, completed_at)`

A conversation is either personal (`project_id is null`, owner set) or project-scoped. If a project is present, `tenant_id` must match it.

### Files, tasks, and memory

- `files(id, tenant_id, project_id, owner_user_id, object_key, name, mime_type, size_bytes, checksum, created_by, created_at, deleted_at)`
- `tasks(id, tenant_id, project_id, created_by, assignee_user_id, title, description, status, due_at, created_at, completed_at)`
- `memories(id, tenant_id, project_id, owner_user_id, content, embedding vector, source_type, source_id, visibility, created_at, updated_at)`

Object storage keys should contain an unguessable ID, not user-controlled paths. The database decides whether an object key may be returned or deleted.

### Skills, tools, and integrations

- `skills(id, owner_user_id, tenant_id, visibility, name, description, created_at)`
- `skill_versions(id, skill_id, version, instructions, manifest jsonb, checksum, created_at)`
- `project_skills(project_id, tenant_id, skill_id, skill_version_id, enabled_by, created_at)`
- `tools(tool_key, display_name, risk_level, manifest jsonb)` (global catalog; no tenant data)
- `project_tool_policies(project_id, tenant_id, tool_key, enabled, allowed_roles text[], allowed_agents uuid[], config jsonb, updated_by, updated_at)`
- `integrations(id, tenant_id, project_id, owner_user_id, provider, credential_ref, status, created_by, created_at)`

Credentials must never be stored in PostgreSQL plaintext. `credential_ref` points to a secret manager. Personal skills/integrations use `owner_user_id`; project or tenant sharing is explicit. A project should pin an exact `skill_version_id`.

### Operational and audit data

- `audit_events(id, tenant_id, project_id, actor_user_id, action, resource_type, resource_id, request_id, details jsonb, created_at)`
- `notifications(id, tenant_id, user_id, project_id, kind, payload jsonb, read_at, created_at)`
- `jobs(id, tenant_id, project_id, requested_by_user_id, kind, payload jsonb, status, run_after, locked_at, completed_at)`

Audit events should be append-only. For high-volume model/tool logs, partition by month after usage is understood.

## Helper functions and policy shape

Use stable functions such as:

```sql
create function app_user_id() returns uuid
language sql stable as $$
  select nullif(current_setting('app.user_id', true), '')::uuid
$$;

create function is_tenant_member(p_tenant_id uuid) returns boolean
language sql stable security definer
set search_path = public, pg_temp as $$
  select exists (
    select 1 from users u
    where u.tenant_id = p_tenant_id
      and u.id = app_user_id()
      and u.disabled_at is null
  )
$$;

create function project_role(p_project_id uuid) returns text
language sql stable security definer
set search_path = public, pg_temp as $$
  select pm.role from project_members pm
  where pm.project_id = p_project_id
    and pm.user_id = app_user_id()
$$;
```

For a project table, enable RLS and separate read/write policies:

```sql
alter table messages enable row level security;
alter table messages force row level security;

create policy messages_read on messages for select using (
  project_id is not null and project_role(project_id) is not null
  or project_id is null and owner_user_id = app_user_id()
);

create policy messages_insert on messages for insert with check (
  author_user_id = app_user_id()
  and (project_id is null and owner_user_id = app_user_id()
       or project_id is not null and project_role(project_id) in
          ('creator', 'administrator', 'contributor'))
);
```

In production, prefer dedicated functions such as `can_read_project(project_id)` and `can_write_project(project_id)` so policy logic is not duplicated. Add explicit policies for `update` and `delete`; absence of a policy must mean deny.

For project settings, members, policies, integrations, and agents, allow writes only to `creator` and `administrator`. Watchers get read-only access. The creator-only project deletion rule should be enforced by a database function/endpoint, not a client-side check.

## Indexes and constraints to add immediately

- Index every `(tenant_id, ...)` and `(project_id, ...)` foreign key.
- `project_members(project_id, user_id)` primary key.
- Partial unique names as appropriate, e.g. `projects(tenant_id, lower(name))` for active projects.
- `messages(conversation_id, created_at, id)`.
- `audit_events(tenant_id, created_at)` and `tool_calls(project_id, started_at)`.
- `memories ... using ivfflat/hnsw (embedding vector_cosine_ops)` only after measuring vector dimensions and workload.
- Check constraints for enum-like values, UUID IDs, nonnegative file sizes, and valid status transitions where practical.

## Recommended implementation order

1. Users, tenants, user tenant assignment, projects, project members, and RLS tests.
2. Conversations/messages, files, and tasks.
3. Skills/versions, agents, tool catalog, project tool policies.
4. Integrations, jobs, runs/tool calls, audit events, and memory embeddings.

The first automated tests should connect as the application role and prove that a user cannot select, insert, update, or delete another user's personal row or another tenant's/project's row. Test both direct SQL and API transactions, including a user who belongs to multiple tenants.
