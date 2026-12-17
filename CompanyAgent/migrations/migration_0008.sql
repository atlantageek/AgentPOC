-- Assign the first user in any tenant without an administrator.
with candidates as (
    select u.id, row_number() over (partition by u.tenant_id order by u.created_at, u.id) as position
    from users u
    where u.tenant_id is not null
      and not exists (select 1 from users existing where existing.tenant_id = u.tenant_id and existing.is_tenant_admin)
)
update users u
   set is_tenant_admin = true
  from candidates c
 where u.id = c.id and c.position = 1;
