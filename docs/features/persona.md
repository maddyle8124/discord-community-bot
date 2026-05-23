# Persona Profile Feature Design

## Goal

Persona profiles let Teckie understand community members over time without
requiring a form. The stored profile is structured memory; the displayed profile
is an LLM-written narrative similar to a “what I know about you” summary.

## User Commands

- `@Teckie my profile`
- `@Teckie update my profile <context>`
- `@Teckie profile @user`
- `@Teckie profile opt out`
- `@Teckie profile opt in`
- `@Teckie delete my profile`

`@Teckie help profile` shows the current command surface.

## Profile Schema

Each member has one `user_profiles` row keyed by `(guild_id, user_id)`.

```json
{
  "user_id": "123",
  "display_name": "Ca",
  "basic_info": {
    "name": null,
    "age": null
  },
  "background": {
    "industry": null,
    "role": null,
    "seniority": null,
    "education": null
  },
  "hobby": {
    "pets": [],
    "entertainment": [],
    "activities": []
  },
  "side_hustle": [],
  "interests": [],
  "fun_facts": [],
  "self_fields": [],
  "last_checkpoint_id": null,
  "last_updated": null,
  "opted_out": false,
  "created_at": "..."
}
```

## Refresh Flow

`@Teckie my profile`:

1. Load the stored profile or create a default profile.
2. Stop immediately if `opted_out=true`.
3. Fetch the member's readable guild messages after `last_checkpoint_id`.
4. Skip bot messages, the command message, and excluded sandbox channels.
5. Cap messages with:
   - `PROFILE_REFRESH_BATCH_SIZE`
   - `PROFILE_INITIAL_LOOKBACK_MESSAGES`
   - `PROFILE_MESSAGE_MAX_CHARS`
6. Ask the model for a structured partial update.
7. Merge the update into the profile.
8. Advance `last_checkpoint_id`.
9. Save the profile.
10. Ask the model to render a natural persona narrative.

No operational footer is shown to the user; batch-limit information goes to logs.

## Onboarding Other Members

`@Teckie profile @user`:

- If a profile exists and is not opted out, render it.
- If a profile exists and is opted out, do not render it.
- If no profile exists, bootstrap one from that member's recent readable messages,
  save it, and render the narrative.

This onboarding is read-only from the requester's perspective; only the target's
message history is used.

## Manual Updates

`@Teckie update my profile <context>` lets the profile owner correct or add
profile details directly. The text goes through the same extraction/merge layer,
but the prompt prefers an MCP-like edit contract.

Example model output:

```json
{
  "operations": [
    {"op": "set", "path": "background.role", "value": "student"},
    {"op": "add", "path": "interests", "value": "quant trading"},
    {"op": "remove", "path": "side_hustle", "match": "movie streaming"},
    {"op": "clear", "path": "hobby.entertainment"}
  ]
}
```

Allowed operations:

- `set` / `replace` scalar fields.
- `add` array facts.
- `remove` specific matching array facts.
- `clear` an entire whitelisted field when the user clearly asks.

Allowed paths:

- `basic_info.name`
- `basic_info.age`
- `background.industry`
- `background.role`
- `background.seniority`
- `background.education`
- `hobby.pets`
- `hobby.entertainment`
- `hobby.activities`
- `side_hustle`
- `interests`
- `fun_facts`

The LLM cannot edit internal fields such as `user_id`, checkpoint state, or
`opted_out`.

## Redaction and Privacy

Privacy instructions are edit instructions, not persona facts.

If a user says something should not be mentioned, is private, should not be tied
to them, is wrong, or should be removed:

- The model should return `remove[]` and/or `operations[]` remove edits.
- App code also runs a deterministic redaction pass over manual-update text.
- The narrative prompt tells the model not to mention redaction preferences.

So “do not associate the private movie site with me” should remove matching
profile facts rather than storing “does not want X associated with them.”

## Opt Out / Opt In

Opt-out commands write an opted-out profile record:

- `@Teckie profile opt out`
- `@Teckie disable my profile`
- `@Teckie delete my profile`
- `@Teckie stop tracking my profile`

When opted out:

- The owner cannot render or refresh their profile.
- Other users cannot render or onboard that profile.
- Normal chat context injection skips the profile.

Opt-in commands set `opted_out=false`:

- `@Teckie profile opt in`
- `@Teckie enable my profile`

After opting in, the member can run `@Teckie my profile` to refresh.

## Narrative Rendering

The stored profile is not displayed directly. Teckie calls
`render_profile_narrative()` to produce a natural response:

- thematic headings
- concise bullets
- full-sentence explanations
- no empty fields
- no database/schema wording
- no invented facts

The deterministic `render_profile()` remains as a fallback if the model returns
empty output.

## Supabase / RLS

`db-migration/001_create_user_profiles_table.sql` creates `user_profiles` and
enables Row Level Security:

```sql
ALTER TABLE user_profiles ENABLE ROW LEVEL SECURITY;
```

The script intentionally creates no anon/authenticated policies. The Discord bot
is a trusted backend service and should use the Supabase `service_role` key,
which bypasses RLS. Do not expose this key to browsers or client-side code.

If the bot is ever moved to a client-facing architecture, add explicit policies
before using anon/authenticated keys.

## Sandbox Exclusion

Profile refresh/onboarding skips excluded channels:

```env
MEMORY_EXCLUDE_CHANNELS_ENABLED=true
MEMORY_EXCLUDED_CHANNEL_NAMES=teckie-bro-sandbox
MEMORY_EXCLUDED_CHANNEL_IDS=
```

Threads under excluded parent channels are skipped too.
