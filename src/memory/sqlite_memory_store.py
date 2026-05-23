import sqlite3
from typing import Any, Dict, List
from src.memory.memory_store import MemoryStore
import time
import json

class SqliteMemoryStore(MemoryStore):
    def __init__(self, db_path: str = "memory.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _normalize_user_scope(self, guild_id: int, user_id: int | None) -> tuple[int, int]:
        if user_id is None:
            return 0, guild_id
        return guild_id, user_id

    def _init_schema(self) -> None:
        cursor = self.conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS facts (
                guild_id INTEGER,
                user_id INTEGER,
                signature TEXT,
                value TEXT,
                PRIMARY KEY (guild_id, user_id, signature)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversation (
                guild_id INTEGER,
                user_id INTEGER,
                role TEXT,
                content TEXT,
                created_at INTEGER
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS channel_messages (
                guild_id INTEGER,
                channel_id INTEGER,
                parent_channel_id INTEGER,
                thread_id INTEGER,
                thread_name TEXT,
                message_id TEXT,
                author_id INTEGER,
                author_name TEXT,
                content TEXT,
                created_at INTEGER,
                jump_url TEXT,
                reference_message_id TEXT,
                PRIMARY KEY (guild_id, message_id)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS channel_summaries (
                guild_id INTEGER,
                channel_id INTEGER,
                compacted_summary TEXT,
                recent_messages TEXT,
                last_processed_message_id INTEGER,
                updated_at INTEGER,
                PRIMARY KEY (guild_id, channel_id)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS channel_summary_blocks (
                guild_id INTEGER,
                channel_id INTEGER,
                start_at INTEGER,
                end_at INTEGER,
                user_id INTEGER,
                summary_json TEXT,
                evidence_message_ids TEXT,
                created_at INTEGER,
                PRIMARY KEY (guild_id, channel_id, start_at, end_at, user_id)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS todo (
                user_id INTEGER,
                item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                item TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                guild_id INTEGER,
                user_id INTEGER,
                profile_json TEXT,
                opted_out INTEGER,
                updated_at INTEGER,
                PRIMARY KEY (guild_id, user_id)
            )
        """)
        self.conn.commit()

    def get_facts(self, guild_id: int, user_id: int | None = None) -> Dict[str, str]:
        guild_id, user_id = self._normalize_user_scope(guild_id, user_id)
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT signature, value FROM facts WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id)
        )
        return {row["signature"]: row["value"] for row in cursor.fetchall()}

    def save_facts(self, guild_id: int, user_id: int | Dict[str, str], facts: Dict[str, str] | None = None) -> None:
        if facts is None:
            facts = user_id
            guild_id, user_id = self._normalize_user_scope(guild_id, None)
        else:
            guild_id, user_id = self._normalize_user_scope(guild_id, user_id)
        cursor = self.conn.cursor()
        for signature, value in facts.items():
            cursor.execute(
                "INSERT OR REPLACE INTO facts (guild_id, user_id, signature, value) VALUES (?, ?, ?, ?)",
                (guild_id, user_id, signature, value)
            )
        self.conn.commit()

    def reset_user(self, guild_id: int, user_id: int | None = None) -> None:
        guild_id, user_id = self._normalize_user_scope(guild_id, user_id)
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM facts WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        cursor.execute("DELETE FROM conversation WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        self.conn.commit()

    def get_conversation(self, guild_id: int, user_id: int | None = None, limit: int = 10) -> List[Dict]:
        guild_id, user_id = self._normalize_user_scope(guild_id, user_id)
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT role, content FROM conversation
            WHERE guild_id = ? AND user_id = ?
            ORDER BY created_at ASC
            """,
            (guild_id, user_id)
        )
        rows = cursor.fetchall()[-limit:]
        return [{"role": row["role"], "content": row["content"]} for row in rows]

    def save_conversation(self, guild_id: int, user_id: int | List[Dict], messages: List[Dict] | None = None) -> None:
        if messages is None:
            messages = user_id
            guild_id, user_id = self._normalize_user_scope(guild_id, None)
        else:
            guild_id, user_id = self._normalize_user_scope(guild_id, user_id)
        cursor = self.conn.cursor()
        timestamp = int(time.time())
        for message in messages:
            cursor.execute(
                "INSERT INTO conversation (guild_id, user_id, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
                (guild_id, user_id, message["role"], message["content"], timestamp)
            )
        self.conn.commit()

    def add_todo(self, user_id: int, item: str) -> Dict[int, str]:
        cursor = self.conn.cursor()
        cursor.execute(
            "INSERT INTO todo (user_id, item) VALUES (?, ?)",
            (user_id, item)
        )
        self.conn.commit()
        cursor.execute(
            "SELECT item_id, item FROM todo WHERE user_id = ? ORDER BY item_id ASC",
            (user_id,)
        )
        return {row["item_id"]: row["item"] for row in cursor.fetchall()}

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
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT OR REPLACE INTO channel_summary_blocks (
                guild_id, channel_id, start_at, end_at, user_id,
                summary_json, evidence_message_ids, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                channel_id,
                start_at,
                end_at,
                user_id or 0,
                summary_json,
                json.dumps([str(item) for item in evidence_message_ids], ensure_ascii=False),
                int(time.time()),
            )
        )
        self.conn.commit()

    def get_channel_summary_blocks(
        self,
        guild_id: int,
        channel_id: int,
        start_at: int,
        end_at: int,
        user_id: int | None = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT start_at, end_at, user_id, summary_json, evidence_message_ids, created_at
            FROM channel_summary_blocks
            WHERE guild_id = ?
              AND channel_id = ?
              AND end_at >= ?
              AND start_at <= ?
              AND user_id IN (0, ?)
            ORDER BY end_at DESC
            LIMIT ?
            """,
            (guild_id, channel_id, start_at, end_at, user_id or 0, limit)
        )
        blocks = []
        for row in cursor.fetchall():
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

    def get_todo(self, user_id: int) -> List[str]:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT item FROM todo WHERE user_id = ? ORDER BY item_id ASC",
            (user_id,)
        )
        return [row["item"] for row in cursor.fetchall()]

    def save_channel_messages(self, messages: List[Dict[str, Any]]) -> None:
        if not messages:
            return

        cursor = self.conn.cursor()
        for message in messages:
            cursor.execute(
                """
                INSERT OR REPLACE INTO channel_messages (
                    guild_id, channel_id, parent_channel_id, thread_id, thread_name,
                    message_id, author_id, author_name, content, created_at, jump_url,
                    reference_message_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message["guild_id"],
                    message["channel_id"],
                    message.get("parent_channel_id"),
                    message.get("thread_id"),
                    message.get("thread_name"),
                    str(message["message_id"]),
                    message["author_id"],
                    message["author_name"],
                    message["content"],
                    message["created_at"],
                    message["jump_url"],
                    message.get("reference_message_id"),
                )
            )
        self.conn.commit()

    def get_channel_message_map(self, guild_id: int, message_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        ids = [str(message_id) for message_id in message_ids if str(message_id)]
        if not ids:
            return {}

        placeholders = ",".join("?" for _ in ids)
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT * FROM channel_messages
            WHERE guild_id = ? AND message_id IN ({placeholders})
            """,
            (guild_id, *ids)
        )
        return {row["message_id"]: dict(row) for row in cursor.fetchall()}

    def get_channel_summary_state(self, guild_id: int, channel_id: int) -> Dict[str, Any]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT compacted_summary, recent_messages, last_processed_message_id, updated_at
            FROM channel_summaries
            WHERE guild_id = ? AND channel_id = ?
            """,
            (guild_id, channel_id)
        )
        row = cursor.fetchone()
        if not row:
            return {
                "compacted_summary": "",
                "recent_messages": [],
                "last_processed_message_id": 0,
                "updated_at": 0,
            }

        try:
            recent_messages = json.loads(row["recent_messages"] or "[]")
        except json.JSONDecodeError:
            recent_messages = []

        return {
            "compacted_summary": row["compacted_summary"] or "",
            "recent_messages": recent_messages,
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
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT OR REPLACE INTO channel_summaries (
                guild_id, channel_id, compacted_summary, recent_messages,
                last_processed_message_id, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                channel_id,
                compacted_summary,
                json.dumps(recent_messages, ensure_ascii=False),
                last_processed_message_id,
                int(time.time()),
            )
        )
        self.conn.commit()

    def get_user_profile(self, guild_id: int, user_id: int) -> Dict[str, Any] | None:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT profile_json, opted_out
            FROM user_profiles
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id)
        )
        row = cursor.fetchone()
        if not row:
            return None
        try:
            profile = json.loads(row["profile_json"] or "{}")
        except json.JSONDecodeError:
            profile = {}
        profile["opted_out"] = bool(row["opted_out"])
        return profile

    def save_user_profile(self, guild_id: int, user_id: int, profile: Dict[str, Any]) -> None:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT OR REPLACE INTO user_profiles (
                guild_id, user_id, profile_json, opted_out, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                user_id,
                json.dumps(profile, ensure_ascii=False),
                1 if profile.get("opted_out") else 0,
                int(time.time()),
            )
        )
        self.conn.commit()

    def opt_out_user_profile(self, guild_id: int, user_id: int, display_name: str = "") -> None:
        profile = {
            "user_id": str(user_id),
            "display_name": display_name or str(user_id),
            "opted_out": True,
            "last_updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        self.save_user_profile(guild_id, user_id, profile)
