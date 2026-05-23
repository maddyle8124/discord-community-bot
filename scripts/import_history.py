import json
import os
import asyncio
import re
from openai import AsyncOpenAI
from dotenv import load_dotenv

load_dotenv()

client = AsyncOpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com"
)

SKIP_AUTHORS = {"Teckie Bro", "💌", "J2TeamNNL"}  # bots / system

async def extract_facts_for_member(author: str, messages: list[str]) -> list[str]:
    sample = messages[:60]  # top 60 messages per person
    combined = "\n".join(f"- {m}" for m in sample)
    prompt = (
        f"These are Discord messages written by '{author}'.\n\n"
        f"{combined}\n\n"
        "Extract persistent facts about this person — "
        "their background, what they're building, goals, learning, interests, job, skills.\n"
        "Rules:\n"
        "- Only facts clearly stated by or about this specific person.\n"
        "- Return each fact as a short sentence on its own line.\n"
        "- If no clear facts, reply: NONE\n"
        "- Do NOT explain. Do NOT add commentary."
    )
    response = await client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": prompt}]
    )
    raw = (response.choices[0].message.content or "").strip()
    if not raw or raw.upper() == "NONE":
        return []
    return [line.strip("-• ").strip() for line in raw.split("\n") if line.strip()]

async def main():
    with open("/Users/maddy/Downloads/discord_1449678532786524181_1779022010649.json") as f:
        data = json.load(f)

    # group messages by author
    by_author: dict[str, list[str]] = {}
    for channel, msgs in data.items():
        for m in msgs:
            author = m.get("author", "")
            content = m.get("content", "").strip()
            if author in SKIP_AUTHORS or not content:
                continue
            by_author.setdefault(author, []).append(content)

    print(f"Processing {len(by_author)} members...\n")

    results = {}
    for author, messages in sorted(by_author.items()):
        print(f"  → {author} ({len(messages)} messages)...", end=" ", flush=True)
        facts = await extract_facts_for_member(author, messages)
        results[author] = facts
        print(f"{len(facts)} facts")

    # write per-member markdown files
    out_dir = "/Users/maddy/reevee-discord-bot/logs/members"
    for author, facts in results.items():
        safe_name = re.sub(r'[^\w\s-]', '', author).strip().replace(' ', '_')
        path = os.path.join(out_dir, f"{safe_name}.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# {author}\n\n")
            if facts:
                f.write("## Facts\n")
                for fact in facts:
                    f.write(f"- {fact}\n")
            else:
                f.write("_No facts extracted._\n")

    # write index
    index_path = os.path.join(out_dir, "index.md")
    with open(index_path, "w", encoding="utf-8") as f:
        f.write("# Member Index\n\n")
        for author, facts in sorted(results.items()):
            f.write(f"## {author}\n")
            if facts:
                for fact in facts:
                    f.write(f"- {fact}\n")
            else:
                f.write("_No facts._\n")
            f.write("\n")

    print(f"\nDone. Files saved to {out_dir}/")

asyncio.run(main())
