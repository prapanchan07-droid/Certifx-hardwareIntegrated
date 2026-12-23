-- Run once in the Supabase SQL Editor if you created the tables BEFORE NPTEL
-- support. Without it, NPTEL verifications are rejected by the old CHECK
-- constraint and silently not saved to history.
alter table public.verification_history
  drop constraint if exists verification_history_doc_type_check;
alter table public.verification_history
  add constraint verification_history_doc_type_check
  check (doc_type in ('sslc', 'hsc', 'nptel'));
