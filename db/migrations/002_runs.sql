-- Task execution records (benchmark rows and live routed runs). No prompt text: task_hash only.
create table if not exists runs (
  id text primary key,
  created_at timestamptz not null,
  source text,                 -- benchmark | routed | upload
  task_hash text,
  category text,
  complexity text,
  model text not null,
  attempt int,
  escalated_from text,
  input_tokens int,
  output_tokens int,
  reasoning_tokens int,
  latency_s numeric,
  cost_usd numeric,
  cost_label text,             -- provider-reported | modeled | assumed
  kwh numeric,
  kwh_label text,              -- measured | modeled
  verified boolean,
  verifier_reason text,
  graded_ok boolean,
  user_feedback boolean,
  simulated boolean,
  error text
);
create index if not exists runs_model_category on runs (model, category);
-- Row level security: only the service role (backend) may write.
alter table runs enable row level security;
