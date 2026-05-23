CREATE TABLE IF NOT EXISTS user_profiles (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    profile_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    opted_out BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, user_id)
);

ALTER TABLE user_profiles ENABLE ROW LEVEL SECURITY;

-- Intentionally no anon/authenticated policies.
-- The Discord bot is a trusted backend service and should use the Supabase
-- service_role key, which bypasses RLS. Client-side anon/authenticated keys
-- should not be able to read or write member persona profiles directly.
