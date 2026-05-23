from src.commands.base import Command
from src.errors.command_error import CommandError
from src.services.ai_service import AiService
import time

class ChatCommand(Command):
    trigger = "!chat"

    def __init__(self, ai_service: AiService):
        self.ai_service = ai_service

    async def execute(self, message, args):
        start = time.perf_counter()

        user_text = " ".join(args)
        try:
            user_id = message.author.id
            reply = await self.ai_service.ask(user_id, user_text)
            elapsed = time.perf_counter() - start
            print(f"AI response time: {elapsed:.2f}s")
            if not reply or not reply.strip():
                reply = "I'm here — want to tell me a bit more?"
            await message.channel.send(reply)
        except CommandError as e:
            await message.channel.send(str(e))
