-- Sprint 16: Recommendation intent capture for wardrobe uploads and outfit flows
-- Safe to run multiple times.

alter table if exists public.user_wardrobe
  add column if not exists upload_type_hint text;

alter table if exists public.user_wardrobe
  add column if not exists recommendation_goal_prompt text;

alter table if exists public.user_wardrobe
  add column if not exists recommendation_intent jsonb;

comment on column public.user_wardrobe.upload_type_hint is
  'User-provided clothing type hint during upload (used as classifier prior).';

comment on column public.user_wardrobe.recommendation_goal_prompt is
  'User natural language prompt describing what they want from recommendations for this uploaded garment.';

comment on column public.user_wardrobe.recommendation_intent is
  'Parsed intent (LLM/deterministic) used to steer retrieval filters while keeping ranking deterministic.';
