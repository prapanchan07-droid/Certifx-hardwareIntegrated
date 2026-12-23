-- CertifyX: profiles, verification history, roles and row-level security.
-- Run once in the Supabase SQL Editor (Dashboard -> SQL Editor -> New query).
-- Safe to re-run: every statement is idempotent.

-- 1. Tables ---------------------------------------------------------------

create table if not exists public.profiles (
  id         uuid primary key references auth.users (id) on delete cascade,
  email      text not null,
  role       text not null default 'user' check (role in ('user', 'admin')),
  created_at timestamptz not null default now()
);

create table if not exists public.verification_history (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references public.profiles (id) on delete cascade,
  doc_type    text not null check (doc_type in ('sslc', 'hsc', 'nptel')),
  filename    text,
  verdict     text not null check (verdict in ('GENUINE', 'SUSPICIOUS', 'FAKE', 'UNVERIFIED')),
  confidence  integer not null,
  qr_domain   text,
  result_json jsonb not null,   -- full result minus raw OCR text; contains personal data
  created_at  timestamptz not null default now()
);

create index if not exists verification_history_user_idx
  on public.verification_history (user_id, created_at desc);
create index if not exists verification_history_created_idx
  on public.verification_history (created_at desc);

-- 2. A profile row for every sign-up (role always starts as 'user') ---------

create or replace function public.handle_new_user()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (id, email)
  values (new.id, coalesce(new.email, ''))
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- Users who signed up before this script ran
insert into public.profiles (id, email)
select id, coalesce(email, '') from auth.users
on conflict (id) do nothing;

-- 3. Admin check used by the policies (security definer avoids recursive RLS) --

create or replace function public.is_admin()
returns boolean language sql stable security definer set search_path = public as $$
  select exists (
    select 1 from public.profiles where id = auth.uid() and role = 'admin'
  );
$$;

revoke all on function public.is_admin() from public;
grant execute on function public.is_admin() to authenticated;

-- 4. Row-level security ---------------------------------------------------
-- Clients (anon / authenticated keys) can only READ, and only their own rows,
-- or everything if they are an admin. There are deliberately NO insert, update
-- or delete policies: history rows and roles are written only by the FastAPI
-- server, using the service-role key, which bypasses RLS.

alter table public.profiles             enable row level security;
alter table public.verification_history enable row level security;

drop policy if exists "read own profile"        on public.profiles;
drop policy if exists "admins read profiles"    on public.profiles;
drop policy if exists "read own history"        on public.verification_history;
drop policy if exists "admins read all history" on public.verification_history;

create policy "read own profile" on public.profiles
  for select to authenticated using (id = auth.uid());
create policy "admins read profiles" on public.profiles
  for select to authenticated using (public.is_admin());

create policy "read own history" on public.verification_history
  for select to authenticated using (user_id = auth.uid());
create policy "admins read all history" on public.verification_history
  for select to authenticated using (public.is_admin());

-- Belt and braces: take away write privileges as well as policies.
revoke all on public.profiles, public.verification_history from anon;
revoke insert, update, delete on public.profiles, public.verification_history from authenticated;

-- 5. Make yourself the first admin (run separately, with your own email) ------
-- update public.profiles set role = 'admin' where email = 'you@example.com';
