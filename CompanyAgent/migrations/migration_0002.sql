-- Replace external SSO subjects with local password authentication metadata.
alter table users add column if not exists password_hash text;
create index if not exists users_auth_subject_idx on users(auth_subject);

-- Existing users must be assigned a password through the management UI before login.
