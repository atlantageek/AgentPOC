-- The external global administrator is not a users row, so tenant bootstrap
-- may begin without a database user assigned as creator.
alter table tenants alter column created_by drop not null;
