import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

from supabase import create_client, Client
from src.memory.memory_store import MemoryStore


class SupabaseMemoryStore(MemoryStore):
    def __init__(self):
        self.client: Client = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_KEY"),
        )
        self._message_cache: dict[str, dict] = {}

    # ── facts ────────────────────────────────────────────────────────────────

    def get_facts(self, guild_id: int, user_id: int | None = None) -> Dict[str, str]:
        if user_id is None:
            gid, uid = 0, guild_id
        else:
            gid, uid = guild_id, user_id
        res = (
            self.client.table("facts")
            .select("signature, value")
            .eq("guild_id", str(gid))
            .eq("user_id", str(uid))
            .execute()
        )
        return {row["signature"]: row["value"] for row in res.data}

    def save_facts(self, guild_id: int, user_id: int | Dict[str, str], facts: Dict[str, str] | None = None) -> None:
        if facts is None:
            facts = user_id  # type: ignore[assignment]
            gid, uid = 0, guild_id
        else:
            gid, uid = guild_id, user_id  # type: ignore[assignment]
        self.client.table("facts").delete() \
            .eq("guild_id", str(gid)).eq("user_id", str(uid)).execute()
        if facts:
            rows = [
                {"guild_id": str(gid), "user_id": str(uid), "signature": sig, "value": val}
                for sig, val in facts.items()
            ]
            self.client.table("facts").insert(rows).execute()

    # ── conversation ─────────────────────────────────────────────────────────

    def get_conversation(self, guild_id: int, user_id: int | None = None, limit: int = 10) -> List[Dict]:
        if user_id is None:
            gid, uid = 0, guild_id
        else:
            gid, uid = guild_id, user_id
        res = (
            self.client.table("conversation")
            .select("role, content, created_at")
            .eq("guild_id", str(gid))
            .eq("user_id", str(uid))
            .order("created_at", desc=False)
            .execute()
        )
        rows = res.data[-limit:]
        return [{"role": r["role"], "content": r["content"]} for r in rows]

    def save_conversation(self, guild_id: int, user_id: int | List[Dict], messages: List[Dict] | None = None) -> None:
        if messages is None:
            messages = user_id  # type: ignore[assignment]
            gid, uid = 0, guild_id
        else:
            gid, uid = guild_id, user_id  # type: ignore[assignment]
        now = datetime.now(timezone.utc).isoformat()
        rows = [
            {"guild_id": str(gid), "user_id": str(uid), "role": m["role"], "content": m["content"], "created_at": now}
            for m in messages
        ]
        self.client.table("conversation").insert(rows).execute()

    # ── user reset ───────────────────────────────────────────────────────────

    def reset_user(self, guild_id: int, user_id: int | None = None) -> None:
        if user_id is None:
            gid, uid = 0, guild_id
        else:
            gid, uid = guild_id, user_id
        self.client.table("facts").delete() \
            .eq("guild_id", str(gid)).eq("user_id", str(uid)).execute()
        self.client.table("conversation").delete() \
            .eq("guild_id", str(gid)).eq("user_id", str(uid)).execute()

    # ── channel messages ─────────────────────────────────────────────────────

    def save_channel_messages(self, messages: List[Dict[str, Any]]) -> None:
        if not messages:
            return
        for msg in messages:
            self._message_cache[str(msg["message_id"])] = msg
        rows = [
            {
                "guild_id": m["guild_id"],
                "channel_id": m["channel_id"],
                "parent_channel_id": m.get("parent_channel_id"),
                "thread_id": m.get("thread_id"),
                "thread_name": m.get("thread_name"),
                "message_id": str(m["message_id"]),
                "author_id": m["author_id"],
                "author_name": m["author_name"],
                "content": m["content"],
                "created_at": m["created_at"],
                "jump_url": m["jump_url"],
                "reference_message_id": m.get("reference_message_id"),
            }
            for m in messages
        ]
        for i in range(0, len(rows), 500):
            self.client.table("channel_messages").upsert(
                rows[i:i+500], on_conflict="guild_id,message_id"
            ).execute()

    def get_channel_message_map(self, guild_id: int, message_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        ids = [str(mid) for mid in message_ids if mid]
        if not ids:
            return {}
        cached = {mid: self._message_cache[mid] for mid in ids if mid in self._message_cache}
        missing = [mid for mid in ids if mid not in cached]
        if missing:
            res = (
                self.client.table("channel_messages")
                .select("*")
                .eq("guild_id", guild_id)
                .in_("message_id", missing)
                .execute()
            )
            for row in res.data:
                cached[row["message_id"]] = row
        return cached

    # ── channel summary state ────────────────────────────────────────────────

    def get_channel_summary_state(self, guild_id: int, channel_id: int) -> Dict[str, Any]:
        res = (
            self.client.table("channel_summaries")
            .select("*")
            .eq("guild_id", guild_id)
            .eq("channel_id", channel_id)
            .execute()
        )
        if not res.data:
            return {"compacted_summary": "", "recent_messages": [], "last_processed_message_id": 0, "updated_at": 0}
        row = res.data[0]
        try:
            recent = json.loads(row["recent_messages"] or "[]")
        except json.JSONDecodeError:
            recent = []
        return {
            "compacted_summary": row["compacted_summary"] or "",
            "recent_messages": recent,
            "last_processed_message_id": row["last_processed_message_id"] or 0,
            "updated_at": row["updated_at"] or 0,
        }

    def save_channel_summary_state(
        self,
        guild_id: int,
        channel_id: int,
        compacted_summary: str,
        recent_messages: List[Dict[str, Any]],
        last_processed_message_id: int,
    ) -> None:
        self.client.table("channel_summaries").upsert({
            "guild_id": guild_id,
            "channel_id": channel_id,
            "compacted_summary": compacted_summary,
            "recent_messages": json.dumps(recent_messages, ensure_ascii=False),
            "last_processed_message_id": last_processed_message_id,
            "updated_at": int(time.time()),
        }, on_conflict="guild_id,channel_id").execute()

    # ── channel summary blocks ───────────────────────────────────────────────

    def save_channel_summary_block(
        self,
        guild_id: int,
        channel_id: int,
        start_at: int,
        end_at: int,
        user_id: int | None,
        summary_json: str,
        evidence_message_ids: List[str],
    ) -> None:
        self.client.table("channel_summary_blocks").upsert({
            "guild_id": guild_id,
            "channel_id": channel_id,
            "start_at": start_at,
            "end_at": end_at,
            "user_id": user_id or 0,
            "summary_json": summary_json,
            "evidence_message_ids": json.dumps([str(i) for i in evidence_message_ids], ensure_ascii=False),
            "created_at": int(time.time()),
        }, on_conflict="guild_id,channel_id,start_at,end_at,user_id").execute()

    def get_channel_summary_blocks(
        self,
        guild_id: int,
        channel_id: int,
        start_at: int,
        end_at: int,
        user_id: int | None = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        res = (
            self.client.table("channel_summary_blocks")
            .select("*")
            .eq("guild_id", guild_id)
            .eq("channel_id", channel_id)
            .gte("end_at", start_at)
            .lte("start_at", end_at)
            .in_("user_id", [0, user_id or 0])
            .order("end_at", desc=True)
            .limit(limit)
            .execute()
        )
        blocks = []
        for row in res.data:
            try:
                evidence_ids = json.loads(row["evidence_message_ids"] or "[]")
            except json.JSONDecodeError:
                evidence_ids = []
            blocks.append({
                "start_at": row["start_at"],
                "end_at": row["end_at"],
                "user_id": None if row["user_id"] == 0 else row["user_id"],
                "summary_json": row["summary_json"] or "[]",
                "evidence_message_ids": evidence_ids,
                "created_at": row["created_at"],
            })
        return blocks

    # ── user persona profiles ───────────────────────────────────────────────

    def get_user_profile(self, guild_id: int, user_id: int) -> Dict[str, Any] | None:
        res = (
            self.client.table("user_profiles")
            .select("profile_json, opted_out")
            .eq("guild_id", guild_id)
            .eq("user_id", user_id)
            .execute()
        )
        if not res.data:
            return None
        row = res.data[0]
        profile_json = row.get("profile_json") or {}
        if isinstance(profile_json, str):
            try:
                profile = json.loads(profile_json)
            except json.JSONDecodeError:
                profile = {}
        else:
            profile = profile_json
        profile["opted_out"] = bool(row.get("opted_out"))
        return profile

    def save_user_profile(self, guild_id: int, user_id: int, profile: Dict[str, Any]) -> None:
        self.client.table("user_profiles").upsert({
            "guild_id": guild_id,
            "user_id": user_id,
            "profile_json": profile,
            "opted_out": bool(profile.get("opted_out")),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }, on_conflict="guild_id,user_id").execute()

    def opt_out_user_profile(self, guild_id: int, user_id: int, display_name: str = "") -> None:
        self.save_user_profile(guild_id, user_id, {
            "user_id": str(user_id),
            "display_name": display_name or str(user_id),
            "opted_out": True,
            "last_updated": datetime.now(timezone.utc).isoformat(),
        })
