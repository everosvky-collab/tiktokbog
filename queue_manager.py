"""Cola inteligente con prioridades, agrupación de entradas y lectura uno a la vez."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
import time
from typing import Callable, Deque, Dict, List, Optional, Set

from expressions import ExpressionEngine, ExpressiveLine
from speech import SpeechEngine


@dataclass
class QueueItem:
    kind: str  # "gift", "follow", "comment", "join", "share"
    line: ExpressiveLine
    raw_summary: str
    created_at: float = field(default_factory=time.monotonic)


@dataclass
class UserMemory:
    display_name: str
    join_count: int = 0
    last_greeted_at: float = 0.0


LogCallback = Callable[[str, str, ExpressiveLine], None]


class LiveQueueManager:
    """Gestiona eventos entrantes y garantiza que el bot hable estrictamente uno a la vez."""

    def __init__(
        self,
        expressions: ExpressionEngine,
        speech: SpeechEngine,
        on_speak: LogCallback | None = None,
        join_cooldown_seconds: float = 120.0,
        group_joins_window_seconds: float = 4.0,
        max_queue_size: int = 25,
        ignore_users: Set[str] | None = None,
    ) -> None:
        self.expressions = expressions
        self.speech = speech
        self.on_speak = on_speak
        self.join_cooldown_seconds = max(0.0, float(join_cooldown_seconds))
        self.group_joins_window_seconds = max(0.0, float(group_joins_window_seconds))
        self.max_queue_size = max(5, int(max_queue_size))
        self.ignore_users = {u.lstrip("@").strip().lower() for u in (ignore_users or set()) if u.strip()}

        self._priority_events: Deque[QueueItem] = deque()  # gifts & follows
        self._comments: Deque[QueueItem] = deque()
        self._shares: Deque[QueueItem] = deque()

        # Entradas acumuladas brevemente para saludar en grupo si entran varios juntos.
        self._pending_joins: List[tuple[str, str, bool]] = []  # (user_id, display_name, returning)
        self._first_pending_join_at: float | None = None

        self._users: Dict[str, UserMemory] = {}
        self._last_comment_user_id: Optional[str] = None

        self._notify = asyncio.Event()
        self._running = False
        self._speaking = False
        self._worker_task: Optional[asyncio.Task[None]] = None

    def _is_ignored(self, user_id: str, display_name: str) -> bool:
        return (
            user_id.lstrip("@").lower() in self.ignore_users
            or display_name.lstrip("@").lower() in self.ignore_users
        )

    def _trim_if_needed(self) -> None:
        total = len(self._priority_events) + len(self._comments) + len(self._shares)
        while total > self.max_queue_size:
            if self._shares:
                self._shares.popleft()
            elif self._comments:
                self._comments.popleft()
            elif self._priority_events:
                self._priority_events.popleft()
            else:
                break
            total -= 1

    def enqueue_join(self, user_id: str, display_name: str) -> bool:
        """Registra una entrada al directo respetando el cooldown por persona."""
        uid = (user_id or display_name).strip().lower()
        name = (display_name or user_id or "amigo").strip()
        if self._is_ignored(uid, name):
            return False

        now = time.monotonic()
        mem = self._users.get(uid)
        if mem is not None and (now - mem.last_greeted_at) < self.join_cooldown_seconds:
            return False

        returning = mem is not None and mem.join_count >= 1
        if mem is None:
            mem = UserMemory(display_name=name, join_count=1, last_greeted_at=now)
            self._users[uid] = mem
        else:
            mem.display_name = name
            mem.join_count += 1
            mem.last_greeted_at = now

        # Evita duplicados si ya está esperando en el lote actual.
        if any(existing_uid == uid for existing_uid, _, _ in self._pending_joins):
            return False

        self._pending_joins.append((uid, name, returning))
        if self._first_pending_join_at is None:
            self._first_pending_join_at = now
        self._notify.set()
        return True

    def enqueue_comment(self, user_id: str, display_name: str, comment_text: str) -> bool:
        """Encola un comentario para leerlo uno a la vez con emoción natural."""
        uid = (user_id or display_name).strip().lower()
        name = (display_name or user_id or "amigo").strip()
        if self._is_ignored(uid, name):
            return False

        same_user = self._last_comment_user_id == uid
        line = self.expressions.build_comment(name, comment_text, same_user_as_last=same_user)
        if line is None:
            return False

        self._last_comment_user_id = uid
        self._comments.append(
            QueueItem(
                kind="comment",
                line=line,
                raw_summary=f"{name}: {comment_text}",
            )
        )
        self._trim_if_needed()
        self._notify.set()
        return True

    def enqueue_follow(self, user_id: str, display_name: str) -> bool:
        uid = (user_id or display_name).strip().lower()
        name = (display_name or user_id or "amigo").strip()
        if self._is_ignored(uid, name):
            return False

        line = self.expressions.build_follow(name)
        self._priority_events.append(
            QueueItem(kind="follow", line=line, raw_summary=f"{name} empezó a seguir")
        )
        self._trim_if_needed()
        self._notify.set()
        return True

    def enqueue_gift(self, user_id: str, display_name: str, gift_name: str, count: int = 1) -> bool:
        uid = (user_id or display_name).strip().lower()
        name = (display_name or user_id or "amigo").strip()
        if self._is_ignored(uid, name):
            return False

        line = self.expressions.build_gift(name, gift_name, count=count)
        self._priority_events.append(
            QueueItem(kind="gift", line=line, raw_summary=f"{name} envió {count}x {gift_name}")
        )
        self._trim_if_needed()
        self._notify.set()
        return True

    def enqueue_share(self, user_id: str, display_name: str) -> bool:
        uid = (user_id or display_name).strip().lower()
        name = (display_name or user_id or "amigo").strip()
        if self._is_ignored(uid, name):
            return False

        line = self.expressions.build_share(name)
        self._shares.append(
            QueueItem(kind="share", line=line, raw_summary=f"{name} compartió el directo")
        )
        self._trim_if_needed()
        self._notify.set()
        return True

    def _pop_pending_join_item(self, force: bool = False) -> Optional[QueueItem]:
        if not self._pending_joins or self._first_pending_join_at is None:
            return None

        elapsed = time.monotonic() - self._first_pending_join_at
        if not force and elapsed < self.group_joins_window_seconds:
            return None

        batch = self._pending_joins[:]
        self._pending_joins.clear()
        self._first_pending_join_at = None

        names = [entry[1] for entry in batch]
        returning = len(batch) == 1 and batch[0][2]
        line = self.expressions.build_join(names, returning=returning)
        summary = ", ".join(names) + (" (regresa)" if returning else " entró")
        return QueueItem(kind="join", line=line, raw_summary=summary)

    def _pop_next_item(self, force_joins: bool = False) -> Optional[QueueItem]:
        if self._priority_events:
            return self._priority_events.popleft()
        if self._comments:
            return self._comments.popleft()
        join_item = self._pop_pending_join_item(force=force_joins)
        if join_item is not None:
            return join_item
        if self._shares:
            return self._shares.popleft()
        return None

    def _time_until_join_ready(self) -> Optional[float]:
        if not self._pending_joins or self._first_pending_join_at is None:
            return None
        remaining = self.group_joins_window_seconds - (time.monotonic() - self._first_pending_join_at)
        return max(0.0, remaining)

    def has_pending(self) -> bool:
        return bool(
            self._priority_events
            or self._comments
            or self._pending_joins
            or self._shares
        )

    def start(self) -> asyncio.Task[None]:
        if self._worker_task is None or self._worker_task.done():
            self._running = True
            self._worker_task = asyncio.create_task(self._worker_loop(), name="tts_speaker_worker")
        return self._worker_task

    async def wait_until_idle(self) -> None:
        """Espera a que se lean todos los eventos pendientes (incluyendo el audio en curso)."""
        while self.has_pending() or self._speaking:
            await asyncio.sleep(0.1)

    async def stop(self, flush: bool = False) -> None:
        if flush:
            # Fuerza salida inmediata de entradas pendientes si existieran.
            while self._pending_joins:
                item = self._pop_pending_join_item(force=True)
                if item:
                    self._comments.append(item)
            await self.wait_until_idle()
        self._running = False
        self._notify.set()
        if self._worker_task is not None:
            try:
                await asyncio.wait_for(self._worker_task, timeout=3.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._worker_task.cancel()
        self.speech.stop()

    async def _worker_loop(self) -> None:
        """Loop principal que sintetiza y reproduce estrictamente un elemento a la vez."""
        while self._running:
            item = self._pop_next_item(force_joins=False)
            if item is None:
                wait_timeout = self._time_until_join_ready()
                self._notify.clear()
                # Revisa de nuevo antes de dormir para evitar condiciones de carrera.
                if self._pop_next_item(force_joins=False) is not None:
                    continue
                if wait_timeout is not None:
                    try:
                        await asyncio.wait_for(self._notify.wait(), timeout=wait_timeout)
                    except asyncio.TimeoutError:
                        pass
                else:
                    await self._notify.wait()
                continue

            if self.on_speak is not None:
                self.on_speak(item.kind, item.raw_summary, item.line)

            self._speaking = True
            try:
                await self.speech.speak(
                    text=item.line.text,
                    rate=item.line.rate,
                    pitch=item.line.pitch,
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[AVISO TTS] No se pudo reproducir el mensaje: {exc}")
            finally:
                self._speaking = False
