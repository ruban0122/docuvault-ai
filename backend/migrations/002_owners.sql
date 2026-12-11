-- Each document now belongs to one user (Supabase Auth user id).
alter table documents add column if not exists user_id uuid;
-- Documents uploaded before login have no owner, so they are removed.
delete from documents where user_id is null;
alter table documents alter column user_id set not null;
-- Two users may upload files with the same name; one user may not.
alter table documents drop constraint if exists documents_filename_key;
create unique index if not exists documents_user_filename on documents (user_id, filename);
