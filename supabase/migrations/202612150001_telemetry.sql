-- LETHE opt-in telemetry. No direct client access; writes go through the Edge Function.
create table if not exists public.telemetry_events (
    id bigint generated always as identity primary key,
    installation_hash text not null,
    event_name text not null check (event_name in ('command_invoked', 'installation_activated')),
    command_name text,
    lethe_version text not null,
    os_family text not null check (os_family in ('windows', 'linux', 'darwin', 'other')),
    python_version text not null,
    created_at timestamptz not null default now()
);

create index if not exists telemetry_events_created_at_idx
    on public.telemetry_events (created_at desc);
create index if not exists telemetry_events_installation_idx
    on public.telemetry_events (installation_hash, created_at desc);

alter table public.telemetry_events enable row level security;

-- No anon/authenticated policies: clients cannot read or write this table.
revoke all on public.telemetry_events from anon, authenticated;
grant all on public.telemetry_events to service_role;

grant usage, select on sequence public.telemetry_events_id_seq to service_role;
