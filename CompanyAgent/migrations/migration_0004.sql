-- Tenant administrators can manage users and destructive project actions.
alter table users add column if not exists is_tenant_admin boolean not null default false;

-- Permit an authorized tenant administrator to delete projects in their tenant.
create policy project_delete on projects for delete using (
    exists (
        select 1 from users u
        where u.id = app.user_id()
          and u.is_tenant_admin
          and u.tenant_id = projects.tenant_id
          and u.disabled_at is null
    )
);
