# Discord Bot That Knows Your Community

A self-hosted Discord bot that remembers your community members — their projects, interests, and conversations — and uses that knowledge to give context-aware replies.

> Built for communities that want their bot to actually *know* who's talking.

---

## What it does

- **Remembers members** — extracts facts from conversations automatically (what people are building, learning, interested in)
- **Context-aware chat** — when you tag `@YourBot`, it knows who you are and what you've shared before
- **Member profiles** — builds structured personas from chat history
- **Channel summaries** — summarizes the last N hours of a channel with source links
- **Timeline** — generates a topic timeline from recent messages
- **Privacy controls** — members can opt out, reset, or update their own data

---

## Commands

All triggered by mentioning the bot `@YourBot`:

| Command | What it does |
|---|---|
| `@YourBot <message>` | Chat — replies with memory of who you are |
| `@YourBot @user <message>` | Chat with context about the tagged user |
| `@YourBot my profile` | View your auto-built profile from recent messages |
| `@YourBot update my profile <context>` | Manually update your profile |
| `@YourBot profile @user` | View another member's profile |
| `@YourBot profile opt out` | Stop tracking your profile |
| `@YourBot facts` | Show stored facts about you |
| `@YourBot facts @user` | Show stored facts about a user |
| `@YourBot summary 6h` | Summarize the last 6 hours of this channel |
| `@YourBot summary today` | Summarize today |
| `@YourBot summary @user 12h` | Summarize a specific user's messages |
| `@YourBot timeline` | Topic timeline from last 500 messages |
| `@YourBot timeline 10:30 11:00` | Deep-dive a specific time window |
| `@YourBot reset` | Clear your conversation history and facts |

---

## Setup

### Requirements

- Python 3.10+
- A Discord bot token
- A DeepSeek API key ([get one here](https://platform.deepseek.com/))
- SQLite (default, zero setup) **or** Supabase (for production/team access)

### Step 1 — Clone the repo

```bash
git clone https://github.com/maddyle8124/discord-community-bot.git
cd discord-community-bot
pip install .
```

### Step 2 — Create your Discord bot

1. Go to [Discord Developer Portal](https://discord.com/developers/applications) → **New Application**
2. Go to **Bot** tab → **Add Bot**
3. Under **Privileged Gateway Intents**, enable:
   - ✅ **Message Content Intent**
   - ✅ **Server Members Intent**
4. Copy your **Bot Token**
5. Go to **OAuth2 → URL Generator** → select `bot` scope + `Send Messages`, `Read Message History`, `View Channels` permissions → invite to your server

### Step 3 — Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```env
DISCORD_TOKEN=your-discord-bot-token
DEEPSEEK_API_KEY=your-deepseek-key

BOT_NAME=YourBotName
COMMUNITY_NAME=Your Community Name
BOT_AUTHOR=Your Name

MEMORY_BACKEND=sqlite   # use "supabase" for production
```

### Step 4 — Run locally

```bash
python3 -m src.app.bot
```

The bot will log in and start responding to `@YourBot` mentions.

---

## Production setup (Supabase)

For production use with persistent storage accessible to your team:

### Step 1 — Create a Supabase project

1. Go to [supabase.com](https://supabase.com) → **New Project**
2. From **Settings → API**, copy your:
   - **Project URL** → `SUPABASE_URL`
   - **service_role** key (not anon) → `SUPABASE_KEY`

### Step 2 — Run migrations

In the Supabase **SQL Editor**, run each file in `db-migration/` in order:

```sql
-- db-migration/001_create_user_profiles_table.sql
```

### Step 3 — Update your .env

```env
MEMORY_BACKEND=supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-service-role-key
```

### Step 4 — Deploy to a VPS

Example with systemd (Ubuntu/Debian):

```bash
# Copy your project to the server
scp -r . root@your-vps:/opt/discord-community-bot

# Create systemd service
cat > /etc/systemd/system/communitybot.service << EOF
[Unit]
Description=Discord Community Bot
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/discord-community-bot
ExecStart=/usr/bin/python3 -m src.app.bot
Restart=on-failure
RestartSec=5
EnvironmentFile=/opt/discord-community-bot/.env

[Install]
WantedBy=multi-user.target
EOF

systemctl enable communitybot
systemctl start communitybot
journalctl -u communitybot -f
```

---

## Exclude channels from memory

To prevent the bot from saving facts/conversations in test or sandbox channels:

```env
MEMORY_EXCLUDE_CHANNELS_ENABLED=true
MEMORY_EXCLUDED_CHANNEL_NAMES=bot-sandbox,testing
MEMORY_EXCLUDED_CHANNEL_IDS=   # optional: comma-separated channel IDs
```

---

## Project structure

```
src/
├── app/bot.py                 # Discord event handlers, command router
├── services/ai_service.py     # AI calls, fact extraction, prompt assembly
├── services/persona_service.py # Profile/persona extraction and rendering
├── memory/                    # SQLite + Supabase memory stores
└── infra/rate_limiter.py      # 5 req / 60s per user

db-migration/                  # SQL migrations for Supabase
docs/                          # Feature documentation
tests/                         # pytest test suites
```

---

## Tech stack

- **[discord.py](https://discordpy.readthedocs.io/)** — Discord gateway client
- **[DeepSeek](https://platform.deepseek.com/)** (OpenAI-compatible API) — chat and fact extraction
- **SQLite** — local/dev memory store
- **[Supabase](https://supabase.com/)** — production memory store (Postgres + REST)
- **python-dotenv** — config

---

## Memory model

Facts are stored per `(guild_id, user_id)` and keyed by a normalized signature so the same fact updated over time overwrites instead of duplicating. Conversation history keeps the last 10 turns as context. Profile data is a structured JSON object extracted from channel history.

Members can opt out at any time with `@YourBot profile opt out` — their profile will be cleared and not rebuilt.

---

## Contributing

PRs welcome. Run tests with:

```bash
python -m pytest -q
```
