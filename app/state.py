import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set

from fastapi import WebSocket


class WorkspaceState:
    def __init__(self, token: str):
        self.token = token
        self.tiktok_username: Optional[str] = None
        self.scores: Dict[str, int] = {}
        self.round_running: bool = False
        self.delay_running: bool = False
        self.round_end: Optional[datetime] = None
        self.delay_end: Optional[datetime] = None
        self.winner_name: Optional[str] = None
        self.winner_amount: int = 0
        self.last_gift_repeats: Dict[str, int] = {}
        self.connection_status: str = "disconnected"
        self.round_task: Optional[asyncio.Task] = None
        self.delay_task: Optional[asyncio.Task] = None
        self.test_mode: bool = False
        self.stop_listener_flag: bool = False

    def reset_scores(self):
        self.scores = {}
        self.last_gift_repeats = {}
        self.winner_name = None
        self.winner_amount = 0

    def _update_repeat(self, unique_id: str, repeat_count: int) -> bool:
        last_count = self.last_gift_repeats.get(unique_id, 0)
        if repeat_count <= last_count:
            return False
        self.last_gift_repeats[unique_id] = repeat_count
        return True

    def add_gift(self, gifter: str, coins: int, repeat_count: int, unique_id: str):
        if not self.round_running:
            return
        if not self._update_repeat(unique_id, repeat_count):
            return
        self.scores[gifter] = self.scores.get(gifter, 0) + coins

    def calculate_winner(self):
        if not self.scores:
            self.winner_name = None
            self.winner_amount = 0
            return
        winner = max(self.scores.items(), key=lambda x: x[1])
        self.winner_name, self.winner_amount = winner


class WorkspaceManager:
    def __init__(self):
        self.states: Dict[str, WorkspaceState] = {}
        self.websockets: Dict[str, Set[WebSocket]] = {}

    def get_state(self, token: str) -> WorkspaceState:
        if token not in self.states:
            self.states[token] = WorkspaceState(token)
        return self.states[token]

    def set_test_mode(self, token: str, enabled: bool):
        state = self.get_state(token)
        state.test_mode = enabled

    async def register_ws(self, token: str, ws: WebSocket):
        await ws.accept()
        self.websockets.setdefault(token, set()).add(ws)
        await self.send_state(token)

    def unregister_ws(self, token: str, ws: WebSocket):
        if token in self.websockets:
            self.websockets[token].discard(ws)
            if not self.websockets[token]:
                self.websockets.pop(token, None)

    async def broadcast(self, token: str, message: dict):
        dead: List[WebSocket] = []
        for ws in self.websockets.get(token, set()):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.unregister_ws(token, ws)

    def _build_leaderboard(self, state: WorkspaceState):
        leaderboard = sorted(state.scores.items(), key=lambda x: x[1], reverse=True)
        top_three = [
            {"name": name, "coins": coins}
            for name, coins in leaderboard[:3]
        ]
        return top_three

    async def send_state(self, token: str):
        state = self.get_state(token)
        payload = {
            "type": "state",
            "roundRunning": state.round_running,
            "delayRunning": state.delay_running,
            "timerRemaining": max(int((state.round_end - datetime.utcnow()).total_seconds()), 0)
            if state.round_running and state.round_end else 0,
            "delayRemaining": max(int((state.delay_end - datetime.utcnow()).total_seconds()), 0)
            if state.delay_running and state.delay_end else 0,
            "leaderboard": self._build_leaderboard(state),
            "connectionStatus": state.connection_status,
            "testMode": state.test_mode,
            "winner": {
                "name": state.winner_name,
                "coins": state.winner_amount,
            },
        }
        await self.broadcast(token, payload)

    async def start_round(self, token: str):
        state = self.get_state(token)
        if state.round_task and not state.round_task.done():
            state.round_task.cancel()
        if state.delay_task and not state.delay_task.done():
            state.delay_task.cancel()
        state.reset_scores()
        state.round_running = True
        state.delay_running = False
        state.round_end = datetime.utcnow() + timedelta(minutes=2)
        state.delay_end = None
        state.winner_name = None
        state.winner_amount = 0
        state.stop_listener_flag = False
        state.round_task = asyncio.create_task(self._run_round(token))
        await self.send_state(token)

    async def reset_round(self, token: str):
        state = self.get_state(token)
        if state.round_task and not state.round_task.done():
            state.round_task.cancel()
        if state.delay_task and not state.delay_task.done():
            state.delay_task.cancel()
        state.reset_scores()
        state.round_running = False
        state.delay_running = False
        state.round_end = None
        state.delay_end = None
        state.winner_name = None
        state.winner_amount = 0
        await self.send_state(token)

    async def stop_listener(self, token: str):
        state = self.get_state(token)
        state.stop_listener_flag = True
        state.connection_status = "stopped"
        if state.round_task and not state.round_task.done():
            state.round_task.cancel()
        if state.delay_task and not state.delay_task.done():
            state.delay_task.cancel()
        state.round_running = False
        state.delay_running = False
        state.round_end = None
        state.delay_end = None
        await self.send_state(token)

    async def _run_round(self, token: str):
        state = self.get_state(token)
        try:
            while state.round_running and state.round_end and datetime.utcnow() < state.round_end:
                await asyncio.sleep(1)
                await self.send_state(token)
            state.round_running = False
            state.delay_running = True
            state.delay_end = datetime.utcnow() + timedelta(seconds=30)
            await self.send_state(token)
            state.delay_task = asyncio.create_task(self._run_delay(token))
        except asyncio.CancelledError:
            return

    async def _run_delay(self, token: str):
        state = self.get_state(token)
        try:
            while state.delay_running and state.delay_end and datetime.utcnow() < state.delay_end:
                await asyncio.sleep(1)
                await self.send_state(token)
            state.delay_running = False
            state.calculate_winner()
            await self.send_state(token)
            if state.winner_name:
                await self.broadcast(token, {
                    "type": "winner",
                    "winner": state.winner_name,
                    "coins": state.winner_amount,
                })
        except asyncio.CancelledError:
            return
