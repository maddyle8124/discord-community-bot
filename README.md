# Discord Bot That Knows Your Community

A self-hosted Discord bot that remembers your members — their projects, interests, and conversations — and uses that context to deliver smarter, more personalized replies.

> Built for communities that want their bot to actually *know* who’s talking.

Built by Techies contributors [@Ca](https://github.com/an6122003) and [@Maddy](https://github.com/maddyle8124), with continued improvements from the [Techies Community](https://discord.com/invite/q5qkMCAaet).
---

## What it does

- **Remembers members** — automatically extracts facts from conversations (what people are building, learning, interested in)
- **Context-aware chat** — when you tag `@YourBot`, it knows who you are and what you've shared
- **Member profiles** — builds structured personas from message history
- **Channel summaries** — summarizes the last N hours with source links back to original messages
- **Timeline** — generates a topic timeline from recent messages
- **Privacy controls** — members can opt out, reset, or update their own data

---

## Commands

| Command | What it does |
|---|---|
| `@YourBot <message>` | Chat — replies with memory of who you are |
| `@YourBot @user <message>` | Chat with context about a tagged user |
| `@YourBot my profile` | View your auto-built profile |
| `@YourBot update my profile <context>` | Manually update your profile |
| `@YourBot profile @user` | View another member's profile |
| `@YourBot profile opt out` | Stop tracking your profile |
| `@YourBot summary 6h` | Summarize the last 6 hours of this channel |
| `@YourBot summary today` | Summarize today |
| `@YourBot summary @user 12h` | Summarize a specific user's messages |
| `@YourBot timeline` | Topic timeline from the last 500 messages |
| `@YourBot timeline 10:30 11:00` | Deep-dive a specific time window |
| `@YourBot reset` | Clear your conversation history |

---

## Setup

### What you need

| Requirement | Where to get it |
|---|---|
| Python 3.10+ | [python.org](https://python.org) |
| Discord bot token | [Discord Developer Portal](https://discord.com/developers/applications) |
| DeepSeek API key | [platform.deepseek.com](https://platform.deepseek.com/) |

The bot uses **SQLite by default** — no database setup needed for local use. For production/team access, see [Supabase setup](#production-supabase) below.

---

### Step 1 — Clone and install

```bash
git clone https://github.com/maddyle8124/discord-community-bot.git
cd discord-community-bot
pip install .
```

---

### Step 2 — Create your Discord bot

1. Go to [Discord Developer Portal](https://discord.com/developers/applications) → **New Application**
2. Go to **Bot** tab → **Add Bot**
3. Under **Privileged Gateway Intents**, enable:
   - ✅ **Message Content Intent**
   - ✅ **Server Members Intent**
4. Copy your **Bot Token**
5. Go to **OAuth2 → URL Generator** → select scope `bot` + permissions: `Send Messages`, `Read Message History`, `View Channels` → use the generated URL to invite the bot to your server

---

### Step 3 — Configure

**Secrets go in `.env`:**

```bash
cp .env.example .env
```

Edit `.env`:

```env
DISCORD_TOKEN=your-discord-bot-token
DEEPSEEK_API_KEY=your-deepseek-api-key
```

**Bot identity and persona go in `bot_config.yaml`:**

```bash
cp bot_config.example.yaml bot_config.yaml
```

Edit `bot_config.yaml`:

```yaml
bot:
  name: "YourBot"          # Name shown in responses and help text
  community: "Your Community"
  author: "Your Name"

persona:
  description: |
    You are a helpful community assistant. You know your members
    and remember what they've shared about themselves.
    Be concise and friendly.
  language: "auto"         # "auto" = match user's language, "en" = always English

features:
  summary: true
  timeline: true
  profile: true
  reset: true
```

---

### Step 4 — Run

```bash
python3 -m src.app.bot
```

The bot will log in and start responding to `@YourBot` mentions.

---

## Production (Supabase) <a name="production-supabase"></a>

For a persistent database your whole team can access, use Supabase instead of SQLite.

### Step 1 — Create a Supabase project

1. Go to [supabase.com](https://supabase.com) → **New Project**
2. From **Settings → API**, copy:
   - **Project URL** → `SUPABASE_URL`
   - **service_role** key *(not the anon key)* → `SUPABASE_KEY`

> ⚠️ Use the **service_role** key, not the anon key. The anon key is blocked by row-level security on the profiles table.

### Step 2 — Run the migration

In the Supabase **SQL Editor**, run the file `db-migration/001_create_user_profiles_table.sql`.

### Step 3 — Add to `.env`

```env
MEMORY_BACKEND=supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-service-role-key
```

---

## Deploy to a VPS

Example with systemd on Ubuntu/Debian:

```bash
# Copy your project to the server
scp -r . root@your-server:/opt/discord-community-bot

# Create a systemd service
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

The bot will still respond in excluded channels — it just won't save anything.

---

## How memory works

- **Facts** are extracted automatically from conversations — what people say about themselves (projects, goals, interests). These are stored per user and injected into the AI's context when that user is mentioned.
- **Profiles** are structured JSON summaries rebuilt from message history on demand.
- **Conversations** keep the last 10 turns as context per user.
- Members can opt out at any time with `@YourBot profile opt out`.

---

## Project structure

```
src/
├── app/bot.py                  # Discord event handlers, command router
├── services/ai_service.py      # AI calls, fact extraction, prompt assembly
├── services/persona_service.py # Profile/persona extraction and rendering
├── memory/                     # SQLite + Supabase memory backends
└── infra/                      # Config loader, rate limiter

bot_config.example.yaml         # Copy to bot_config.yaml and fill in
db-migration/                   # SQL migrations for Supabase
docs/                           # Feature documentation
tests/                          # pytest test suites
```

---

## Tech stack

- **[discord.py](https://discordpy.readthedocs.io/)** — Discord gateway client
- **[DeepSeek](https://platform.deepseek.com/)** (OpenAI-compatible API) — chat and fact extraction
- **SQLite** — local/dev memory store (zero setup)
- **[Supabase](https://supabase.com/)** — production memory store (Postgres + REST)
- **python-dotenv** — env config
- **pyyaml** — bot persona config

---

## Contributing

PRs welcome. Run tests with:

```bash
python -m pytest -q
```
