-- Chạy toàn bộ file này trong Supabase > SQL Editor.
create extension if not exists pgcrypto;

create table if not exists public.quiz_attempts (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    set_id smallint not null check (set_id in (1, 2, 3)),
    set_name text not null,
    mode text not null check (mode in ('Luyện tập', 'Thi thử')),
    status text not null default 'in_progress' check (status in ('in_progress', 'completed')),
    answers jsonb not null default '{}'::jsonb,
    current_index integer not null default 0,
    shuffle_questions boolean not null default false,
    shuffle_options boolean not null default false,
    score integer,
    total integer not null default 83,
    started_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    completed_at timestamptz
);

alter table public.quiz_attempts enable row level security;

-- Mỗi tài khoản chỉ được đọc / tạo / cập nhật lượt làm của chính mình.
drop policy if exists "read own quiz attempts" on public.quiz_attempts;
create policy "read own quiz attempts"
    on public.quiz_attempts for select
    using (auth.uid() = user_id);

drop policy if exists "insert own quiz attempts" on public.quiz_attempts;
create policy "insert own quiz attempts"
    on public.quiz_attempts for insert
    with check (auth.uid() = user_id);

drop policy if exists "update own quiz attempts" on public.quiz_attempts;
create policy "update own quiz attempts"
    on public.quiz_attempts for update
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

create index if not exists quiz_attempts_user_started_idx
    on public.quiz_attempts (user_id, started_at desc);
