create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text unique,
  role text not null default 'student' check (role in ('student', 'admin')),
  created_at timestamptz not null default now()
);

create table if not exists public.essays (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null,
  status text not null default 'draft' check (status in ('draft', 'submitted')),
  created_at timestamptz not null default now(),
  submitted_at timestamptz
);

create table if not exists public.essay_versions (
  id uuid primary key default gen_random_uuid(),
  essay_id uuid not null references public.essays(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  text text not null,
  trigger text not null check (trigger in ('autosave', 'accept', 'submit')),
  created_at timestamptz not null default now()
);

create table if not exists public.interactions (
  id uuid primary key default gen_random_uuid(),
  essay_id uuid not null references public.essays(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  mode text not null check (mode in ('generate', 'modify')),
  instruction text not null,
  input_text text not null default '',
  output_text text not null,
  decision text not null default 'pending'
    check (decision in ('accepted', 'edited', 'rejected', 'pending')),
  final_text text not null default '',
  latency_ms integer not null default 0,
  model text not null,
  created_at timestamptz not null default now()
);

create table if not exists public.essay_chat_history (
  id uuid primary key default gen_random_uuid(),
  essay_id uuid not null unique references public.essays(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  messages jsonb not null default '[]'::jsonb
    check (jsonb_typeof(messages) = 'array'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.profiles enable row level security;
alter table public.essays enable row level security;
alter table public.essay_versions enable row level security;
alter table public.interactions enable row level security;
alter table public.essay_chat_history enable row level security;

create policy "Users read own profile"
on public.profiles for select
using (id = auth.uid());

create policy "Users update own profile"
on public.profiles for update
using (id = auth.uid());

create policy "Users read own essays"
on public.essays for select
using (user_id = auth.uid());

create policy "Users insert own essays"
on public.essays for insert
with check (user_id = auth.uid());

create policy "Users update own essays"
on public.essays for update
using (user_id = auth.uid())
with check (user_id = auth.uid());

create policy "Users read own essay versions"
on public.essay_versions for select
using (user_id = auth.uid());

create policy "Users insert own essay versions"
on public.essay_versions for insert
with check (user_id = auth.uid());

create policy "Users read own interactions"
on public.interactions for select
using (user_id = auth.uid());

create policy "Users insert own interactions"
on public.interactions for insert
with check (user_id = auth.uid());

create policy "Users update own interactions"
on public.interactions for update
using (user_id = auth.uid())
with check (user_id = auth.uid());

create policy "Users read own essay chat history"
on public.essay_chat_history for select
using (user_id = auth.uid());

create policy "Users insert own essay chat history"
on public.essay_chat_history for insert
with check (user_id = auth.uid());

create policy "Users update own essay chat history"
on public.essay_chat_history for update
using (user_id = auth.uid())
with check (user_id = auth.uid());

