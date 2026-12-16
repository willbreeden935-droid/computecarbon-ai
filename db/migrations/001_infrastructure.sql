-- ComputeCarbon AI: Global AI Infrastructure Intelligence Database
-- Target: Supabase Postgres with PostGIS. Not yet applied anywhere (needs a Supabase
-- project; see API_SETUP.md). The same tables are built locally in SQLite by
-- `python -m computecarbon.infra_db` (geometry stored as lat/lon there).
-- Rules: observations are append-only (corrections insert a new row and set
-- superseded_by); missing values are NULL with a status, never 0; the model
-- developer is never assumed to be the host.

create extension if not exists postgis;

create table source_documents (
  id text primary key,
  publisher text not null,
  url text not null,
  file_url text,
  methodology_url text,
  passage text,
  retrieved date not null,
  sha256 text,
  notes text
);

create table serving_providers (
  id text primary key,              -- aws, google, microsoft, anthropic, openai, mistral ...
  name text not null,
  kind text not null check (kind in ('cloud','model_api','self_hosted','router'))
);

create table cloud_regions (
  provider_id text references serving_providers(id),
  region_code text,
  name text not null,
  geography text,
  country_iso3 text,
  grid_zone text,
  geom geography(point, 4326),      -- region metro centroid only; never a facility claim
  primary key (provider_id, region_code)
);

create table facilities (
  id text primary key,
  operator_id text references serving_providers(id),
  name text not null,
  country_iso3 text,
  geom geography(point, 4326),
  evidence_quality text not null,
  source_id text references source_documents(id)
);

create table model_registry (
  id text primary key,
  developer text not null,
  label text not null,
  registry_version text not null,
  last_verified date
);

create table deployment_configs (
  id text primary key,
  model_id text references model_registry(id),
  serving_provider_id text references serving_providers(id),  -- host, not developer
  access_path text not null,       -- e.g. bedrock-in-region, bedrock-us-profile, vertex-regional
  evidence_level text not null check (evidence_level in ('L1','L2','L3','L4')),
  candidate_regions text[],
  doc_url text,
  notes text
);

create type obs_status as enum ('reported','not_reported','not_applicable');

create table pue_observations (
  id text primary key,
  provider_id text references serving_providers(id),
  scope text not null check (scope in ('fleet','geography','cloud_region','campus','facility')),
  entity_name text not null,
  region_code text,
  period text not null,            -- CY2025, FY25, 2026Q2, TTM-2026Q2
  value numeric check (value is null or value >= 1),
  original_text text not null,
  status obs_status not null,
  definition text,
  source_id text references source_documents(id),
  extraction text not null,
  extraction_confidence text not null,
  evidence_quality text not null,
  review_status text not null default 'pending',
  retrieved date not null,
  superseded_by text references pue_observations(id),
  check (status <> 'reported' or value is not null)
);

create table wue_observations (
  like pue_observations including all,
  water_type text not null,        -- withdrawal | consumption | onsite_cooling_humidification
  denominator text not null default 'IT kWh'
);
alter table wue_observations drop constraint if exists pue_observations_value_check;
alter table wue_observations add check (value is null or value >= 0);

create table grid_ci_observations (
  id text primary key,
  zone text not null,
  method text not null check (method in ('location_average','location_hourly','marginal','market_residual')),
  period_start timestamptz,
  period_end timestamptz,
  kg_per_kwh numeric not null,
  source text not null,
  retrieved timestamptz not null
);

create table hardware_benchmarks (
  id text primary key,
  model_ref text,
  hardware text,
  wh_per_1k_output_tokens numeric,
  boundary text not null,          -- GPU only | server IT | facility
  source text not null,
  measured boolean not null
);

create table task_assessments (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  spec jsonb not null,             -- TaskSpec; never prompt text
  analyzer text not null
);

create table inference_requests (
  id uuid primary key,
  provider_request_id text,
  deployment_id text references deployment_configs(id),
  source_region text,
  inference_region text,
  evidence_level text,
  status text not null,
  input_tokens int,
  output_tokens int,
  latency_s numeric,
  started_at timestamptz not null
);

create table location_evidence (
  id uuid primary key default gen_random_uuid(),
  inference_id uuid references inference_requests(id),
  level text not null,
  evidence_text text not null,
  raw jsonb,
  observed_at timestamptz not null default now()
);

create table environmental_calculations (
  id uuid primary key default gen_random_uuid(),
  inference_id uuid references inference_requests(id),
  task_id uuid references task_assessments(id),
  method_version text not null,
  inputs jsonb not null,
  results jsonb not null,
  created_at timestamptz not null default now()
);

create table recommendations (
  id uuid primary key default gen_random_uuid(),
  task_id uuid references task_assessments(id),
  constraints jsonb not null,
  ranking jsonb not null,
  created_at timestamptz not null default now()
);

-- Immutable history: block updates/deletes on observation tables.
create or replace function forbid_change() returns trigger language plpgsql as $$
begin
  if tg_op = 'UPDATE' and old.superseded_by is null and new.superseded_by is not null
     and row(old.value, old.period, old.status) is not distinct from row(new.value, new.period, new.status) then
    return new;  -- only allowed update: marking a row superseded
  end if;
  raise exception 'observations are append-only';
end $$;
create trigger pue_immutable before update or delete on pue_observations for each row execute function forbid_change();
create trigger wue_immutable before update or delete on wue_observations for each row execute function forbid_change();
