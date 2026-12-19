"""Síntesis de voz natural con edge-tts y reproducción secuencial con pygame-ce."""

from __future__ import annotations

import asyncio
import os
import tempfile
from typing import List, Tuple

import edge_tts

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


def _clamp_volume(volume: float) -> float:
    return max(0.0, min(1.0, float(volume)))


class SpeechEngine:
    """Genera audio con edge-tts y lo reproduce uno a la vez sin encimar voces."""

    def __init__(
        self,
        voice: str = "es-MX-DaliaNeural",
        volume: float = 1.0,
        pause_between_messages_ms: int = 420,
        dry_run: bool = False,
    ) -> None:
        self.voice = voice
        self.volume = _clamp_volume(volume)
        self.pause_seconds = max(0.0, pause_between_messages_ms / 1000.0)
        self.dry_run = dry_run
        self._mixer_ready = False
        self._closed = False
        self._temp_dir = tempfile.TemporaryDirectory(prefix="tiktok_tts_")

    def _ensure_mixer(self) -> None:
        if self.dry_run or self._mixer_ready:
            return
        import pygame

        pygame.mixer.init(frequency=24000, size=-16, channels=1, buffer=2048)
        pygame.mixer.music.set_volume(self.volume)
        self._mixer_ready = True

    async def synthesize(
        self,
        text: str,
        rate: str = "+0%",
        pitch: str = "+0Hz",
        retries: int = 2,
    ) -> str | None:
        """Genera un archivo MP3 temporal y devuelve su ruta."""
        if self.dry_run:
            return None

        fd, mp3_path = tempfile.mkstemp(suffix=".mp3", dir=self._temp_dir.name)
        os.close(fd)

        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                communicate = edge_tts.Communicate(
                    text=text,
                    voice=self.voice,
                    rate=rate,
                    pitch=pitch,
                )
                await communicate.save(mp3_path)
                if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 0:
                    return mp3_path
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt < retries:
                    await asyncio.sleep(0.6 * (attempt + 1))

        self._safe_remove(mp3_path)
        if last_error is not None:
            raise RuntimeError(f"Error al sintetizar voz con edge-tts: {last_error}") from last_error
        return None

    async def play_file(self, mp3_path: str | None) -> None:
        """Reproduce el MP3 completo y luego limpia el archivo temporal."""
        if self.dry_run or not mp3_path:
            # Pequeña pausa simulada en modo dry-run.
            await asyncio.sleep(0.15)
            return

        try:
            self._ensure_mixer()
            import pygame

            pygame.mixer.music.load(mp3_path)
            pygame.mixer.music.set_volume(self.volume)
            pygame.mixer.music.play()

            while pygame.mixer.music.get_busy() and not self._closed:
                await asyncio.sleep(0.05)

            pygame.mixer.music.stop()
            # Importante en Windows: liberar el archivo antes de eliminarlo.
            if hasattr(pygame.mixer.music, "unload"):
                pygame.mixer.music.unload()
        finally:
            self._safe_remove(mp3_path)

        if self.pause_seconds > 0 and not self._closed:
            await asyncio.sleep(self.pause_seconds)

    async def speak(self, text: str, rate: str = "+0%", pitch: str = "+0Hz") -> None:
        """Sintetiza y reproduce una frase completa."""
        mp3_path = await self.synthesize(text=text, rate=rate, pitch=pitch)
        await self.play_file(mp3_path)

    def stop(self) -> None:
        """Detiene cualquier reproducción en curso y limpia recursos."""
        self._closed = True
        if self._mixer_ready:
            try:
                import pygame

                pygame.mixer.music.stop()
                if hasattr(pygame.mixer.music, "unload"):
                    pygame.mixer.music.unload()
                pygame.mixer.quit()
            except Exception:  # noqa: BLE001
                pass
            self._mixer_ready = False
        try:
            self._temp_dir.cleanup()
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _safe_remove(path: str) -> None:
        try:
            if path and os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


async def list_spanish_voices() -> List[Tuple[str, str, str]]:
    """Devuelve lista de tuplas (ShortName, Gender, Locale) de voces en español."""
    voices = await edge_tts.list_voices()
    spanish = [
        (v["ShortName"], v.get("Gender", ""), v.get("Locale", ""))
        for v in voices
        if v.get("Locale", "").lower().startswith("es")
    ]
    spanish.sort(key=lambda item: (item[2], item[0]))
    return spanish
