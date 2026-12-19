"""Pruebas automatizadas para el motor de expresiones y la cola secuencial."""

from __future__ import annotations

import asyncio
import unittest
from typing import List, Tuple

from expressions import (
    ExpressionEngine,
    clean_comment_text,
    detect_emotion,
    humanize_name,
)
from queue_manager import LiveQueueManager


class FakeSpeechEngine:
    """Reemplazo en memoria que verifica que nunca haya dos audios encimados."""

    def __init__(self, delay: float = 0.02) -> None:
        self.delay = delay
        self.active = 0
        self.max_concurrent = 0
        self.spoken: List[Tuple[str, str, str]] = []
        self.stopped = False

    async def speak(self, text: str, rate: str = "+0%", pitch: str = "+0Hz") -> None:
        self.active += 1
        self.max_concurrent = max(self.max_concurrent, self.active)
        try:
            await asyncio.sleep(self.delay)
            self.spoken.append((text, rate, pitch))
        finally:
            self.active -= 1

    def stop(self) -> None:
        self.stopped = True


class TestExpressions(unittest.TestCase):
    def test_humanize_name(self) -> None:
        self.assertEqual(humanize_name("𝕸𝖆𝖗𝖎𝖆_1999✨"), "Maria")
        self.assertEqual(humanize_name("CARLOS_PRO_8842"), "Carlos Pro")
        self.assertEqual(humanize_name("🔥🔥🔥"), "amigo")
        self.assertEqual(humanize_name(""), "amigo")

    def test_detect_emotion(self) -> None:
        self.assertEqual(detect_emotion("jajajaja qué risa 😂"), "laughing")
        self.assertEqual(detect_emotion("¿A qué hora terminas?"), "curious")
        self.assertEqual(detect_emotion("Hoy tuve un mal día 😢"), "empathetic")
        self.assertEqual(detect_emotion("Gracias eres lo mejor ❤️"), "grateful")
        self.assertEqual(detect_emotion("¡Vamos con todo! 🔥"), "excited")
        self.assertEqual(detect_emotion("Estoy viendo el directo desde casa"), "casual")

    def test_clean_comment_text(self) -> None:
        self.assertEqual(clean_comment_text("holaaaaaa xq no hablas??"), "hola por qué no hablas?")
        self.assertEqual(clean_comment_text("mira https://ejemplo.com/abc"), "mira un enlace.")
        self.assertEqual(clean_comment_text("esto tiene spamfeo", blocked_words=["spamfeo"]), "")
        self.assertEqual(clean_comment_text("😂🔥"), "")

    def test_non_repeating_greetings(self) -> None:
        eng = ExpressionEngine(seed=42)
        greetings = [eng.build_join([f"User{i}"]).text for i in range(6)]
        for prev, curr in zip(greetings, greetings[1:]):
            self.assertNotEqual(prev, curr)


class TestQueueManager(unittest.IsolatedAsyncioTestCase):
    async def test_sequential_no_overlap_and_priority(self) -> None:
        speech = FakeSpeechEngine(delay=0.03)
        eng = ExpressionEngine(seed=1)
        events: List[str] = []
        queue = LiveQueueManager(
            expressions=eng,
            speech=speech,
            on_speak=lambda kind, _s, _l: events.append(kind),
            join_cooldown_seconds=1.0,
            group_joins_window_seconds=0.1,
        )
        queue.start()
        try:
            queue.enqueue_comment("u1", "Ana", "Primer comentario")
            queue.enqueue_comment("u1", "Ana", "Segundo comentario")
            queue.enqueue_gift("u2", "Luis", "Rose", count=2)
            queue.enqueue_join("u3", "Diego")
            queue.enqueue_join("u4", "Camila")
            await queue.wait_until_idle()
        finally:
            await queue.stop()

        self.assertEqual(speech.max_concurrent, 1)
        self.assertTrue(speech.stopped)
        # El segundo comentario consecutivo de Ana usa continuación natural.
        self.assertTrue(any(k == "gift" for k in events))
        self.assertEqual(events.count("comment"), 2)
        self.assertEqual(events.count("join"), 1)  # Diego y Camila agrupados
        joined_text = " ".join(text for text, _, _ in speech.spoken)
        self.assertIn("Diego y Camila", joined_text)
        self.assertIn("2 rosas", joined_text)

    async def test_join_cooldown_and_returning(self) -> None:
        speech = FakeSpeechEngine(delay=0.01)
        eng = ExpressionEngine(seed=7)
        queue = LiveQueueManager(
            expressions=eng,
            speech=speech,
            join_cooldown_seconds=0.15,
            group_joins_window_seconds=0.05,
        )
        queue.start()
        try:
            self.assertTrue(queue.enqueue_join("maria", "María"))
            # Duplicado inmediato dentro del cooldown -> ignorado
            self.assertFalse(queue.enqueue_join("maria", "María"))
            await queue.wait_until_idle()
            await asyncio.sleep(0.2)
            # Regresa después del cooldown -> saludo de regreso
            self.assertTrue(queue.enqueue_join("maria", "María"))
            await queue.wait_until_idle()
        finally:
            await queue.stop()

        self.assertEqual(len(speech.spoken), 2)


if __name__ == "__main__":
    unittest.main()
