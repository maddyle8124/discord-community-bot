# Summary Feature Design

## Goal

`@Teckie summary` gives members a compact, grounded digest of recent Discord
conversation without feeding the model unbounded server history. The feature is
meant to answer “what happened here?” with citations back to the exact Discord
messages that support each point.

## User Commands

- `@Teckie summary 6h`
- `@Teckie summary today`
- `@Teckie summary yesterday`
- `@Teckie summary @user`
- `@Teckie summary @user 12h`

At least one friendly scope is required. If the only scope is a user mention,
Teckie defaults to `SUMMARY_DEFAULT_USER_HOURS`.

## Product Behavior

- Summaries run on the current channel or current thread only.
- Bot messages and the command message are excluded.
- Raw input is capped by `SUMMARY_MAX_MESSAGES` and `SUMMARY_MAX_CHARS`.
- Previous summary blocks are used as lightweight context, capped by
  `SUMMARY_CONTEXT_BLOCK_LIMIT` and `SUMMARY_CONTEXT_MAX_CHARS`.
- Summary output is grouped by point kind:
  - `Tóm tắt chính`
  - `Quyết định`
  - `Việc cần làm`
  - `Câu hỏi mở`
  - `Tài liệu / tham chiếu`
- Each visible point must have at least one resolved evidence message.
- The model selects message IDs only. The app resolves IDs to stored Discord
  `jump_url`s and renders source links.

## Grounding Contract

The model returns JSON objects with:

```json
{
  "kind": "recap",
  "point": "Plain text point with <@USER_ID> tokens when needed.",
  "evidence_message_ids": ["123"],
  "formatting": [
    {"text": "exact substring from point", "style": "bold"}
  ]
}
```

Rules:

- `point` must be plain text, not raw Markdown.
- `evidence_message_ids` must come from the supplied raw messages or previous
  summary context.
- The app drops any point whose evidence IDs cannot resolve to canonical message
  records.
- User references are rendered as no-ping Discord mentions.
- Source links render as visible `[1]` style citations using masked Discord
  links.

## Storage

`channel_messages` stores canonical message records:

- guild/channel/thread IDs
- author ID/name
- content
- timestamp
- Discord jump URL
- reply reference ID

`channel_summary_blocks` stores bounded summary results for future lightweight
context:

- guild/channel scope
- time window
- optional user filter
- summary JSON
- evidence message IDs

`channel_summaries` remains for compatibility with earlier rolling-summary
experiments, but the current command path uses block-based context.

## Markdown Safety

Discord formatting is applied by `DiscordMessageFormatter`, not trusted directly
from model prose. The model can request formatting intents for exact substrings,
and app code applies only the supported Discord Markdown subset.

Previous summary blocks may already contain Markdown or source labels, so context
loading strips stale Markdown and legacy `Sources:`/link text before sending it
back to the model.

## Sandbox Exclusion

Production can exclude test channels from memory ingestion:

```env
MEMORY_EXCLUDE_CHANNELS_ENABLED=true
MEMORY_EXCLUDED_CHANNEL_NAMES=teckie-bro-sandbox
MEMORY_EXCLUDED_CHANNEL_IDS=
```

When enabled, summary commands are blocked in excluded channels and in threads
whose parent channel is excluded.

## Key Tradeoffs

- The command is bounded instead of full-history auto-compaction to control token
  cost in noisy servers.
- Previous summary blocks preserve continuity, but every visible current output
  still needs grounded evidence.
- The model writes content and selects IDs; the app owns citations, formatting,
  trimming, and safety.
