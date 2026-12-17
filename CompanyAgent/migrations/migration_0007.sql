-- Each tenant has exactly one database-backed tenant administrator.
do $$
declare
    duplicate_tenants text;
begin
    select string_agg(tenant_id::text, ', ' order by tenant_id)
      into duplicate_tenants
      from users
     where tenant_id is not null and is_tenant_admin
     group by tenant_id
    having count(*) > 1;
    if duplicate_tenants is not null then
        raise exception 'Cannot migrate: tenants have multiple tenant admins (%)', duplicate_tenants;
    end if;
end $$;

create unique index if not exists one_tenant_admin_idx
    on users (tenant_id)
    where tenant_id is not null and is_tenant_admin;
