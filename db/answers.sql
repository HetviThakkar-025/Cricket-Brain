-- Finished answers, so a repeated question needs no model call (D-023).
-- Run by: python -m api.setup_limits. Safe to run again: it keeps the answers.

CREATE TABLE IF NOT EXISTS saved_answers (
    question_hash  text PRIMARY KEY,     -- of the question and the chosen names; the question itself is not kept
    code_version   text NOT NULL,        -- fingerprint of the code that made the answer
    reply          jsonb NOT NULL,
    saved_at       timestamptz NOT NULL DEFAULT now()
);
