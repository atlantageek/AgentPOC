-- Allow a newly-created project's creator to bootstrap its membership row.
drop policy if exists project_member_write on project_members;
create policy project_member_write on project_members for insert with check (
    app.project_role(project_id) in ('creator', 'administrator')
    or exists (
        select 1 from projects p
        where p.id = project_members.project_id
          and p.tenant_id = project_members.tenant_id
          and p.creator_user_id = app.user_id()
    )
);
