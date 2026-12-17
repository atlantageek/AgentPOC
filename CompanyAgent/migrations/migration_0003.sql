-- A user owns at most one tenant. Move the relationship onto users and remove tenant_members.
do $$
declare
    duplicate_users text;
begin
    select string_agg(user_id::text, ', ' order by user_id)
      into duplicate_users
      from tenant_members
     group by user_id
    having count(*) > 1;
    if duplicate_users is not null then
        raise exception 'Cannot migrate: users belong to multiple tenants (%)', duplicate_users;
    end if;
end $$;

alter table users add column if not exists tenant_id uuid;
alter table users add column if not exists tenant_role text not null default 'member';
alter table users add constraint users_tenant_role_check check (tenant_role in ('owner', 'admin', 'member'));
update users u
   set tenant_id = tm.tenant_id
  from tenant_members tm
 where tm.user_id = u.id;
update users u
   set tenant_role = tm.role
  from tenant_members tm
 where tm.user_id = u.id;

alter table users
    add constraint users_tenant_fk foreign key (tenant_id) references tenants(id);
alter table users add constraint users_tenant_id_unique unique (tenant_id, id);

alter table project_members drop constraint if exists project_members_tenant_id_user_id_fkey;
alter table project_members
    add constraint project_members_user_fk foreign key (tenant_id, user_id)
    references users(tenant_id, id);

create or replace function app.tenant_member(p_tenant_id uuid) returns boolean
language sql stable security definer set search_path = public, app, pg_temp as $$
    select exists (
        select 1 from users u
        where u.id = app.user_id()
          and u.tenant_id = p_tenant_id
          and u.disabled_at is null
    )
$$;

drop table tenant_members;
