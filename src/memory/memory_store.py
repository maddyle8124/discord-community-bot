from abc import ABC, abstractmethod
from typing import List, Dict, Any

class MemoryStore(ABC):

    @abstractmethod
    def get_conversation(self, guild_id: int, user_id: int) -> List[Dict]:
        pass

    @abstractmethod
    def save_conversation(self, guild_id: int, user_id: int, messages: List[Dict]) -> None:
        pass

    @abstractmethod
    def get_facts(self, guild_id: int, user_id: int) -> Dict[str, str]:
        pass

    @abstractmethod
    def save_facts(self, guild_id: int, user_id: int, facts: Dict[str, str]) -> None:
        pass

    @abstractmethod
    def reset_user(self, guild_id: int, user_id: int) -> None:
        pass

    @abstractmethod
    def save_channel_messages(self, messages: List[Dict[str, Any]]) -> None:
        pass

    @abstractmethod
    def get_channel_message_map(self, guild_id: int, message_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        pass

    @abstractmethod
    def get_channel_summary_state(self, guild_id: int, channel_id: int) -> Dict[str, Any]:
        pass

    @abstractmethod
    def save_channel_summary_state(
        self,
        guild_id: int,
        channel_id: int,
        compacted_summary: str,
        recent_messages: List[Dict[str, Any]],
        last_processed_message_id: int,
    ) -> None:
        pass

    @abstractmethod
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
        pass

    @abstractmethod
    def get_channel_summary_blocks(
        self,
        guild_id: int,
        channel_id: int,
        start_at: int,
        end_at: int,
        user_id: int | None = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def get_user_profile(self, guild_id: int, user_id: int) -> Dict[str, Any] | None:
        pass

    @abstractmethod
    def save_user_profile(self, guild_id: int, user_id: int, profile: Dict[str, Any]) -> None:
        pass

    @abstractmethod
    def opt_out_user_profile(self, guild_id: int, user_id: int, display_name: str = "") -> None:
        pass
