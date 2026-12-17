-- Initial CompanyAgent schema.

create table if not exists sql_migrations (
    migration_number integer primary key,
    filename text not null unique,
    checksum text not null,
    applied_at timestamptz not null default now()
);

create extension if not exists pgcrypto;

-- Optional in installations that have pgvector available. The embedding column
-- below is jsonb so the base schema does not require the extension at bootstrap.

create table if not exists users (
    id uuid primary key default gen_random_uuid(),
    auth_subject text not null unique,
    display_name text,
    email text,
    created_at timestamptz not null default now(),
    disabled_at timestamptz
);

create table if not exists tenants (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    archived_at timestamptz
);

create table if not exists tenant_members (
    tenant_id uuid not null references tenants(id) on delete cascade,
    user_id uuid not null references users(id) on delete restrict,
    role text not null check (role in ('owner', 'admin', 'member')),
    status text not null default 'active' check (status in ('invited', 'active', 'suspended', 'removed')),
    invited_by uuid references users(id),
    created_at timestamptz not null default now(),
    primary key (tenant_id, user_id)
);

create table if not exists projects (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null references tenants(id) on delete cascade,
    creator_user_id uuid not null references users(id),
    name text not null,
    description text,
    status text not null default 'active' check (status in ('active', 'archived')),
    created_at timestamptz not null default now(),
    archived_at timestamptz,
    unique (tenant_id, id)
);

create table if not exists project_members (
    project_id uuid not null,
    tenant_id uuid not null,
    user_id uuid not null references users(id),
    role text not null check (role in ('creator', 'administrator', 'contributor', 'watcher')),
    added_by uuid references users(id),
    created_at timestamptz not null default now(),
    primary key (project_id, user_id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id) on delete cascade,
    foreign key (tenant_id, user_id) references tenant_members(tenant_id, user_id)
);

create table if not exists conversations (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid,
    project_id uuid,
    owner_user_id uuid not null references users(id),
    visibility text not null default 'private' check (visibility in ('private', 'project')),
    title text,
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (tenant_id, id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id),
    check ((project_id is null and tenant_id is null and visibility = 'private') or
           (project_id is not null and tenant_id is not null and visibility = 'project'))
);

create table if not exists conversation_members (
    conversation_id uuid not null references conversations(id) on delete cascade,
    user_id uuid not null references users(id) on delete cascade,
    role text not null default 'participant' check (role in ('participant', 'viewer')),
    primary key (conversation_id, user_id)
);

create table if not exists messages (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid,
    conversation_id uuid not null references conversations(id) on delete cascade,
    author_user_id uuid references users(id),
    author_kind text not null check (author_kind in ('user', 'agent', 'system')),
    body text not null,
    body_format text not null default 'markdown',
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    foreign key (tenant_id, conversation_id) references conversations(tenant_id, id)
);

create table if not exists agents (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null,
    project_id uuid not null,
    name text not null,
    configuration jsonb not null default '{}'::jsonb,
    created_by uuid not null references users(id),
    archived_at timestamptz,
    unique (tenant_id, id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

create table if not exists agent_runs (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null,
    project_id uuid not null,
    conversation_id uuid references conversations(id),
    agent_id uuid references agents(id),
    requested_by_user_id uuid references users(id),
    status text not null default 'queued' check (status in ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    model text,
    started_at timestamptz,
    completed_at timestamptz,
    usage jsonb not null default '{}'::jsonb,
    unique (tenant_id, id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

create table if not exists tools (
    tool_key text primary key,
    display_name text not null,
    risk_level text not null default 'normal' check (risk_level in ('low', 'normal', 'high', 'critical')),
    manifest jsonb not null default '{}'::jsonb
);

create table if not exists project_tool_policies (
    project_id uuid not null,
    tenant_id uuid not null,
    tool_key text not null references tools(tool_key),
    enabled boolean not null default false,
    allowed_roles text[] not null default '{}',
    allowed_agents uuid[] not null default '{}',
    config jsonb not null default '{}'::jsonb,
    updated_by uuid not null references users(id),
    updated_at timestamptz not null default now(),
    primary key (project_id, tool_key),
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

create table if not exists integrations (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid,
    project_id uuid,
    owner_user_id uuid not null references users(id),
    provider text not null,
    credential_ref text not null,
    status text not null default 'active' check (status in ('active', 'disabled', 'error')),
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (tenant_id, id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id),
    check ((project_id is null and tenant_id is null) or project_id is not null)
);

create table if not exists tool_calls (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null,
    project_id uuid not null,
    agent_run_id uuid references agent_runs(id),
    requested_by_user_id uuid references users(id),
    tool_key text not null references tools(tool_key),
    arguments jsonb not null default '{}'::jsonb,
    result jsonb,
    status text not null default 'requested' check (status in ('requested', 'running', 'succeeded', 'failed', 'denied')),
    integration_id uuid references integrations(id),
    started_at timestamptz,
    completed_at timestamptz,
    unique (tenant_id, id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

create table if not exists files (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid,
    project_id uuid,
    owner_user_id uuid not null references users(id),
    object_key text not null unique,
    name text not null,
    mime_type text,
    size_bytes bigint not null default 0 check (size_bytes >= 0),
    checksum text,
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    deleted_at timestamptz,
    unique (tenant_id, id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id),
    check ((project_id is null and tenant_id is null) or project_id is not null)
);

create table if not exists tasks (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null,
    project_id uuid not null,
    created_by uuid not null references users(id),
    assignee_user_id uuid references users(id),
    title text not null,
    description text,
    status text not null default 'open' check (status in ('open', 'in_progress', 'blocked', 'done', 'cancelled')),
    due_at timestamptz,
    created_at timestamptz not null default now(),
    completed_at timestamptz,
    unique (tenant_id, id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

create table if not exists memories (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid,
    project_id uuid,
    owner_user_id uuid not null references users(id),
    content text not null,
    embedding jsonb,
    source_type text,
    source_id uuid,
    visibility text not null default 'private' check (visibility in ('private', 'project', 'tenant')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (tenant_id, id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id),
    check ((visibility = 'private' and project_id is null) or visibility <> 'private')
);

create table if not exists skills (
    id uuid primary key default gen_random_uuid(),
    owner_user_id uuid not null references users(id),
    tenant_id uuid,
    visibility text not null default 'private' check (visibility in ('private', 'tenant', 'project')),
    name text not null,
    description text,
    created_at timestamptz not null default now(),
    unique (tenant_id, id)
);

create table if not exists skill_versions (
    id uuid primary key default gen_random_uuid(),
    skill_id uuid not null references skills(id) on delete cascade,
    version integer not null check (version > 0),
    instructions text not null,
    manifest jsonb not null default '{}'::jsonb,
    checksum text not null,
    created_at timestamptz not null default now(),
    unique (skill_id, version)
);

create table if not exists project_skills (
    project_id uuid not null,
    tenant_id uuid not null,
    skill_id uuid not null references skills(id),
    skill_version_id uuid not null references skill_versions(id),
    enabled_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    primary key (project_id, skill_id),
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

create table if not exists audit_events (
    id bigint generated always as identity primary key,
    tenant_id uuid,
    project_id uuid,
    actor_user_id uuid references users(id),
    action text not null,
    resource_type text not null,
    resource_id uuid,
    request_id text,
    details jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

create table if not exists notifications (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null,
    user_id uuid not null references users(id),
    project_id uuid,
    kind text not null,
    payload jsonb not null default '{}'::jsonb,
    read_at timestamptz,
    created_at timestamptz not null default now(),
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

create table if not exists jobs (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null,
    project_id uuid,
    requested_by_user_id uuid references users(id),
    kind text not null,
    payload jsonb not null default '{}'::jsonb,
    status text not null default 'queued' check (status in ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    run_after timestamptz not null default now(),
    locked_at timestamptz,
    completed_at timestamptz,
    foreign key (tenant_id, project_id) references projects(tenant_id, id)
);

-- RLS context helpers. The API must set app.user_id inside each transaction.
create schema if not exists app;

create or replace function app.user_id() returns uuid
language sql stable as $$
    select nullif(current_setting('app.user_id', true), '')::uuid
$$;

create or replace function app.tenant_member(p_tenant_id uuid) returns boolean
language sql stable security definer set search_path = public, app, pg_temp as $$
    select exists (
        select 1 from tenant_members m
        where m.tenant_id = p_tenant_id
          and m.user_id = app.user_id()
          and m.status = 'active'
    )
$$;

create or replace function app.project_role(p_project_id uuid) returns text
language sql stable security definer set search_path = public, app, pg_temp as $$
    select pm.role from project_members pm
    where pm.project_id = p_project_id
      and pm.user_id = app.user_id()
$$;

create or replace function app.can_read_project(p_project_id uuid) returns boolean
language sql stable security definer set search_path = public, app, pg_temp as $$
    select app.project_role(p_project_id) is not null
$$;

create or replace function app.can_write_project(p_project_id uuid) returns boolean
language sql stable security definer set search_path = public, app, pg_temp as $$
    select app.project_role(p_project_id) in ('creator', 'administrator', 'contributor')
$$;

create policy tenant_member_read on tenant_members for select using (app.tenant_member(tenant_id));
create policy tenant_member_insert on tenant_members for insert with check (
    (user_id = app.user_id() and exists (select 1 from tenants t where t.id = tenant_id and t.created_by = app.user_id())) or
    app.tenant_member(tenant_id)
);
create policy tenant_member_update on tenant_members for update using (app.tenant_member(tenant_id));
create policy tenant_member_delete on tenant_members for delete using (app.tenant_member(tenant_id));

-- Prevent accidental tenant crossover in application writes.
create or replace function app.check_tenant_membership() returns trigger
language plpgsql security definer set search_path = public, app, pg_temp as $$
begin
    if not app.tenant_member(new.tenant_id) and new.tenant_id is not null then
        raise exception 'user is not an active member of tenant %', new.tenant_id using errcode = '42501';
    end if;
    return new;
end;
$$;

-- RLS: tenant/project content. The policies intentionally separate read and write.
do $$
declare
    t text;
begin
    foreach t in array array[
        'tenants', 'tenant_members', 'projects', 'project_members',
        'conversations', 'conversation_members', 'messages', 'agents',
        'agent_runs', 'project_tool_policies', 'integrations', 'tool_calls',
        'files', 'tasks', 'memories', 'skills', 'skill_versions',
        'project_skills', 'audit_events', 'notifications', 'jobs'
    ] loop
        execute format('alter table %I enable row level security', t);
        execute format('alter table %I force row level security', t);
    end loop;
end $$;

create policy tenant_read on tenants for select using (app.tenant_member(id));
create policy tenant_insert on tenants for insert with check (created_by = app.user_id());
create policy project_read on projects for select using (app.tenant_member(tenant_id));
create policy project_member_read on project_members for select using (app.can_read_project(project_id));
create policy project_content_read on conversations for select using (
    (project_id is null and owner_user_id = app.user_id()) or
    (project_id is not null and app.can_read_project(project_id))
);
create policy conversation_member_read on conversation_members for select using (
    exists (select 1 from conversations c where c.id = conversation_id and
        ((c.project_id is null and c.owner_user_id = app.user_id()) or app.can_read_project(c.project_id)))
);
create policy message_read on messages for select using (
    exists (select 1 from conversations c where c.id = conversation_id and
        ((c.project_id is null and c.owner_user_id = app.user_id()) or app.can_read_project(c.project_id)))
);
create policy tenant_project_read on agents for select using (app.can_read_project(project_id));
create policy tenant_project_read on agent_runs for select using (app.can_read_project(project_id));
create policy tenant_project_read on project_tool_policies for select using (app.can_read_project(project_id));
create policy tenant_project_read on tool_calls for select using (app.can_read_project(project_id));
create policy tenant_project_read on files for select using ((project_id is null and owner_user_id = app.user_id()) or app.can_read_project(project_id));
create policy tenant_project_read on tasks for select using (app.can_read_project(project_id));
create policy tenant_project_read on memories for select using ((project_id is null and owner_user_id = app.user_id()) or app.can_read_project(project_id));
create policy skill_read on skills for select using ((owner_user_id = app.user_id()) or (tenant_id is not null and app.tenant_member(tenant_id)));
create policy skill_version_read on skill_versions for select using (exists (select 1 from skills s where s.id = skill_id and (s.owner_user_id = app.user_id() or app.tenant_member(s.tenant_id))));
create policy tenant_project_read on project_skills for select using (app.can_read_project(project_id));
create policy audit_read on audit_events for select using (tenant_id is not null and app.tenant_member(tenant_id));
create policy notification_read on notifications for select using (user_id = app.user_id());
create policy job_read on jobs for select using (app.tenant_member(tenant_id));

create policy project_write on projects for insert with check (creator_user_id = app.user_id() and app.tenant_member(tenant_id));
create policy project_update on projects for update using (app.project_role(id) in ('creator', 'administrator')) with check (app.tenant_member(tenant_id));
create policy project_member_write on project_members for insert with check (app.project_role(project_id) in ('creator', 'administrator'));
create policy project_member_update on project_members for update using (app.project_role(project_id) in ('creator', 'administrator'));
create policy project_member_delete on project_members for delete using (app.project_role(project_id) in ('creator', 'administrator'));
create policy conversation_write on conversations for insert with check (
    (project_id is null and owner_user_id = app.user_id()) or
    (project_id is not null and app.can_write_project(project_id))
);
create policy message_write on messages for insert with check (
    author_user_id = app.user_id() and
    exists (select 1 from conversations c where c.id = conversation_id and
        ((c.project_id is null and c.owner_user_id = app.user_id()) or app.can_write_project(c.project_id)))
);
create policy generic_project_insert on agents for insert with check (app.can_write_project(project_id));
create policy generic_project_insert on agent_runs for insert with check (app.can_write_project(project_id));
create policy generic_project_insert on tool_calls for insert with check (app.can_write_project(project_id));
create policy generic_project_insert on files for insert with check ((project_id is null and owner_user_id = app.user_id()) or app.can_write_project(project_id));
create policy generic_project_insert on tasks for insert with check (app.can_write_project(project_id));
create policy task_update on tasks for update using (app.can_write_project(project_id)) with check (app.can_write_project(project_id));
create policy generic_project_insert on memories for insert with check ((project_id is null and owner_user_id = app.user_id()) or app.can_write_project(project_id));
create policy memory_update on memories for update using ((project_id is null and owner_user_id = app.user_id()) or app.can_write_project(project_id));
create policy skill_write on skills for insert with check (owner_user_id = app.user_id() and (tenant_id is null or app.tenant_member(tenant_id)));
create policy skill_version_write on skill_versions for insert with check (exists (select 1 from skills s where s.id = skill_id and s.owner_user_id = app.user_id()));
create policy project_skill_write on project_skills for insert with check (app.project_role(project_id) in ('creator', 'administrator'));
create policy project_policy_write on project_tool_policies for insert with check (app.project_role(project_id) in ('creator', 'administrator'));
create policy project_policy_update on project_tool_policies for update using (app.project_role(project_id) in ('creator', 'administrator'));

-- Tools are a global catalog, readable by every application session.
alter table tools enable row level security;
create policy tools_read on tools for select using (true);

create unique index if not exists projects_tenant_name_idx on projects(tenant_id, lower(name));
create index if not exists projects_tenant_idx on projects(tenant_id);
create index if not exists project_members_user_idx on project_members(user_id);
create index if not exists messages_conversation_created_idx on messages(conversation_id, created_at, id);
create index if not exists files_project_idx on files(tenant_id, project_id);
create index if not exists tasks_project_status_idx on tasks(project_id, status);
create index if not exists tool_calls_project_started_idx on tool_calls(project_id, started_at);
create index if not exists audit_events_tenant_created_idx on audit_events(tenant_id, created_at);
create index if not exists jobs_queue_idx on jobs(status, run_after) where status = 'queued';

-- Do not allow a normal user to mutate audit history.
revoke update, delete on audit_events from public;
