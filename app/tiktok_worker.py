import asyncio
import logging
from typing import Dict, Optional

from TikTokLive import TikTokLiveClient
from TikTokLive.types.events import ConnectEvent, DisconnectEvent, GiftEvent, LiveEndEvent

from .state import WorkspaceManager

logger = logging.getLogger(__name__)


class TikTokWorker:
    def __init__(self, manager: WorkspaceManager):
        self.manager = manager
        self.client_tasks: Dict[str, asyncio.Task] = {}
        self.clients: Dict[str, TikTokLiveClient] = {}

    async def connect(self, token: str, username: str):
        state = self.manager.get_state(token)
        state.tiktok_username = username
        state.stop_listener_flag = False
        if token in self.client_tasks:
            task = self.client_tasks[token]
            if not task.done():
                task.cancel()
        task = asyncio.create_task(self._run_client(token, username))
        self.client_tasks[token] = task
        await self.manager.send_state(token)

    async def stop(self, token: str):
        state = self.manager.get_state(token)
        state.stop_listener_flag = True
        client = self.clients.get(token)
        if client:
            await client.disconnect()
        if token in self.client_tasks:
            task = self.client_tasks[token]
            task.cancel()
        await self.manager.stop_listener(token)

    async def _run_client(self, token: str, username: str):
        state = self.manager.get_state(token)
        while not state.stop_listener_flag:
            try:
                client = TikTokLiveClient(unique_id=username, enable_extended_gift_info=True)
                self.clients[token] = client

                @client.on("connect")
                async def on_connect(_: ConnectEvent):
                    state.connection_status = "connected"
                    await self.manager.send_state(token)

                @client.on("disconnect")
                async def on_disconnect(_: DisconnectEvent):
                    state.connection_status = "disconnected"
                    await self.manager.send_state(token)

                @client.on("live_end")
                async def on_live_end(_: LiveEndEvent):
                    state.connection_status = "live ended"
                    await self.manager.send_state(token)

                @client.on("gift")
                async def on_gift(event: GiftEvent):
                    unique_id = f"{event.userId}-{event.gift.id}"
                    coins = event.gift.diamond_count
                    self.manager.get_state(token).add_gift(event.user.nickname or "Guest", coins, event.repeat_count, unique_id)
                    await self.manager.send_state(token)

                state.connection_status = "connecting"
                await self.manager.send_state(token)
                await client.run()
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                logger.exception("TikTok connection error: %s", exc)
                state.connection_status = "reconnecting"
                await self.manager.send_state(token)
                await asyncio.sleep(3)
        state.connection_status = "stopped"
        await self.manager.send_state(token)
