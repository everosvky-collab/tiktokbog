"""Aplicación de escritorio (GUI) para el Bot de TikTok Live con voz humana."""

from __future__ import annotations

import asyncio
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import customtkinter as ctk

from bot import EMOTION_LABELS, _extract_gift_info, _extract_user
from expressions import ExpressionEngine, ExpressiveLine, format_hz, format_percent, parse_hz, parse_percent
from queue_manager import LiveQueueManager
from speech import SpeechEngine, list_spanish_voices

APP_NAME = "Bot Directo TikTok"
APP_AUTHOR = "Everosvky"
APP_COPYRIGHT = "© 2026 Everosvky"
APP_DIR_NAME = "BotDirectoTikTok"

DEFAULT_CONFIG: Dict[str, Any] = {
    "tiktok_username": "@tu_usuario",
    "voice": "es-MX-DaliaNeural",
    "base_rate": "+4%",
    "base_pitch": "+0Hz",
    "volume": 1.0,
    "read_joins": True,
    "read_comments": True,
    "read_follows": True,
    "read_gifts": True,
    "read_shares": True,
    "join_cooldown_seconds": 120,
    "group_joins_window_seconds": 4.0,
    "pause_between_messages_ms": 420,
    "max_queue_size": 25,
    "max_comment_length": 220,
    "humanize_names": True,
    "ignore_users": [],
    "blocked_words": [],
}

CURATED_VOICES: List[str] = [
    "es-MX-DaliaNeural",
    "es-MX-JorgeNeural",
    "es-CO-SalomeNeural",
    "es-CO-GonzaloNeural",
    "es-AR-ElenaNeural",
    "es-AR-TomasNeural",
    "es-ES-ElviraNeural",
    "es-ES-AlvaroNeural",
    "es-US-PalomaNeural",
    "es-US-AlonsoNeural",
    "es-CL-CatalinaNeural",
    "es-CL-LorenzoNeural",
    "es-PE-CamilaNeural",
    "es-PE-AlexNeural",
]

EVENT_META: Dict[str, Tuple[str, str]] = {
    "join": ("ENTRADA", "#22d3ee"),
    "comment": ("COMENTARIO", "#4ade80"),
    "follow": ("SIGUIENDO", "#e879f9"),
    "gift": ("REGALO", "#facc15"),
    "share": ("COMPARTIDO", "#60a5fa"),
    "system": ("SISTEMA", "#94a3b8"),
    "error": ("ERROR", "#fb7185"),
}


def get_resource_path(relative: str) -> Path:
    """Devuelve la ruta de un recurso tanto en desarrollo como empaquetado con PyInstaller."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base = Path(__file__).resolve().parent
    return base / relative


def get_config_path() -> Path:
    """Guarda la configuración en %APPDATA% cuando está instalado, o local en desarrollo."""
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA")
        cfg_dir = (Path(appdata) / APP_DIR_NAME) if appdata else Path.home() / f".{APP_DIR_NAME}"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        return cfg_dir / "config.json"
    return Path(__file__).resolve().parent / "config.json"


def load_app_config() -> Dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    cfg_path = get_config_path()
    if cfg_path.exists():
        try:
            with cfg_path.open("r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:  # noqa: BLE001
            pass
    else:
        # Si es la primera ejecución empaquetada, copia la plantilla incluida si existe.
        bundled = get_resource_path("config.json")
        if bundled.exists() and bundled != cfg_path:
            try:
                with bundled.open("r", encoding="utf-8") as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    cfg.update(loaded)
                save_app_config(cfg)
            except Exception:  # noqa: BLE001
                pass
    return cfg


def save_app_config(cfg: Dict[str, Any]) -> Path:
    cfg_path = get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    with cfg_path.open("w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    return cfg_path


class BotRunnerThread:
    """Ejecuta el loop asyncio del bot en segundo plano sin congelar la interfaz."""

    def __init__(self, ui_queue: "queue.Queue[Tuple[str, Any]]") -> None:
        self._ui_queue = ui_queue
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running and self._thread is not None and self._thread.is_alive()

    def _emit_log(self, kind: str, summary: str, detail: str = "") -> None:
        self._ui_queue.put(("log", (kind, summary, detail)))

    def _emit_status(self, label: str, color: str) -> None:
        self._ui_queue.put(("status", (label, color)))

    def _emit_finished(self) -> None:
        self._ui_queue.put(("finished", None))

    def start_mode(self, mode: str, config: Dict[str, Any]) -> None:
        if self.is_running:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._thread_entry,
            args=(mode, dict(config)),
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        loop = self._loop
        stop_ev = self._stop_event
        if loop is not None and stop_ev is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(stop_ev.set)
            except RuntimeError:
                pass

    def _thread_entry(self, mode: str, config: Dict[str, Any]) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._stop_event = asyncio.Event()
        try:
            if mode == "live":
                loop.run_until_complete(self._run_live(config))
            elif mode == "demo":
                loop.run_until_complete(self._run_demo(config))
            elif mode == "test":
                loop.run_until_complete(self._run_test(config))
        except Exception as exc:  # noqa: BLE001
            self._emit_log("error", "Error inesperado del bot", str(exc))
        finally:
            self._running = False
            try:
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:  # noqa: BLE001
                pass
            loop.close()
            self._loop = None
            self._stop_event = None
            self._emit_status("Desconectado", "#64748b")
            self._emit_finished()

    def _build_queue(self, config: Dict[str, Any]) -> LiveQueueManager:
        expressions = ExpressionEngine(
            base_rate=str(config["base_rate"]),
            base_pitch=str(config["base_pitch"]),
            humanize_names_enabled=bool(config["humanize_names"]),
            max_comment_length=int(config["max_comment_length"]),
            blocked_words=config.get("blocked_words", []),
        )
        speech = SpeechEngine(
            voice=str(config["voice"]),
            volume=float(config["volume"]),
            pause_between_messages_ms=int(config["pause_between_messages_ms"]),
            dry_run=False,
        )

        def on_speak(kind: str, raw_summary: str, line: ExpressiveLine) -> None:
            emotion_es = EMOTION_LABELS.get(line.emotion, line.emotion)
            detail = f"({emotion_es} | vel {line.rate} | tono {line.pitch}) \"{line.text}\""
            self._emit_log(kind, raw_summary, detail)

        return LiveQueueManager(
            expressions=expressions,
            speech=speech,
            on_speak=on_speak,
            join_cooldown_seconds=float(config["join_cooldown_seconds"]),
            group_joins_window_seconds=float(config["group_joins_window_seconds"]),
            max_queue_size=int(config["max_queue_size"]),
            ignore_users=set(config.get("ignore_users", [])),
        )

    async def _sleep_or_stop(self, seconds: float) -> bool:
        """Duerme hasta `seconds` o hasta que se solicite detener. Devuelve True si debe detenerse."""
        assert self._stop_event is not None
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=seconds)
            return True
        except asyncio.TimeoutError:
            return False

    async def _wait_idle_or_stop(self, q: LiveQueueManager) -> None:
        assert self._stop_event is not None
        while (q.has_pending() or q._speaking) and not self._stop_event.is_set():  # noqa: SLF001
            await asyncio.sleep(0.1)

    async def _run_test(self, config: Dict[str, Any]) -> None:
        self._emit_status("Probando voz", "#38bdf8")
        self._emit_log("system", f"Probando expresiones con la voz {config['voice']}...")
        q = self._build_queue(config)
        q.group_joins_window_seconds = 0.2
        q.start()
        try:
            q.enqueue_join("carlos_mx", "Carlos")
            q.enqueue_comment("ana", "Ana", "¿Qué juego estás jugando hoy?")
            q.enqueue_comment("luis", "Luis", "jajajaja qué buen momento 😂")
            q.enqueue_comment("sofia", "Sofía", "Hoy tuve un día muy triste 😔")
            q.enqueue_follow("mateo", "Mateo")
            q.enqueue_gift("valeria", "Valeria", "Rose", count=1)
            await self._wait_idle_or_stop(q)
            self._emit_log("system", "Prueba de voz finalizada.")
        finally:
            await q.stop()

    async def _run_demo(self, config: Dict[str, Any]) -> None:
        self._emit_status("Demo en curso", "#a78bfa")
        self._emit_log("system", f"Iniciando demo simulada con la voz {config['voice']}...")
        q = self._build_queue(config)
        q.join_cooldown_seconds = 3.0
        q.group_joins_window_seconds = 1.5
        q.start()
        try:
            q.enqueue_join("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨")
            if await self._sleep_or_stop(2.0):
                return
            q.enqueue_comment("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨", "Holaaa q tal estas hoy??")
            q.enqueue_comment("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨", "Me encanta tu directo ❤️")
            q.enqueue_join("diego_gt", "Diego")
            if await self._sleep_or_stop(0.25):
                return
            q.enqueue_join("camila_ar", "Camila")
            q.enqueue_comment("diego_gt", "Diego", "jajaja no puede ser lo que paso xd 😂")
            q.enqueue_comment("camila_ar", "Camila", "Saludos desde Argentina! 🙌")
            q.enqueue_comment("pedro_triste", "Pedro", "La verdad tuve un mal dia hoy 😢")
            q.enqueue_follow("camila_ar", "Camila")
            q.enqueue_gift("diego_gt", "Diego", "Rose", count=3)
            q.enqueue_share("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨")
            if await self._sleep_or_stop(3.5):
                return
            q.enqueue_join("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨")
            await self._wait_idle_or_stop(q)
            self._emit_log("system", "Demo finalizada correctamente.")
        finally:
            await q.stop()

    async def _run_live(self, config: Dict[str, Any]) -> None:
        from TikTokLive import TikTokLiveClient
        from TikTokLive.events import (
            CommentEvent,
            ConnectEvent,
            DisconnectEvent,
            FollowEvent,
            GiftEvent,
            JoinEvent,
            ShareEvent,
        )

        assert self._stop_event is not None
        username = str(config.get("tiktok_username", "")).strip()
        if not username.startswith("@"):
            username = f"@{username}"

        q = self._build_queue(config)
        q.start()
        self._emit_status("Conectando...", "#f59e0b")
        self._emit_log("system", f"Conectando al directo de {username} (voz: {config['voice']})...")

        try:
            attempt = 0
            while not self._stop_event.is_set():
                client = TikTokLiveClient(unique_id=username)

                @client.on(ConnectEvent)
                async def on_connect(event: ConnectEvent) -> None:
                    nonlocal attempt
                    attempt = 0
                    room_id = getattr(event, "room_id", "desconocida")
                    self._emit_status(f"En vivo: {username}", "#22c55e")
                    self._emit_log("system", f"Conectado al directo de {username} (sala {room_id}).")

                @client.on(DisconnectEvent)
                async def on_disconnect(_: DisconnectEvent) -> None:
                    if not self._stop_event.is_set():
                        self._emit_status("Reconectando...", "#f59e0b")
                        self._emit_log("system", f"Se perdió la conexión con {username}.")

                if config.get("read_joins", True):
                    @client.on(JoinEvent)
                    async def on_join(event: JoinEvent) -> None:
                        uid, nickname = _extract_user(event)
                        q.enqueue_join(uid, nickname)

                if config.get("read_comments", True):
                    @client.on(CommentEvent)
                    async def on_comment(event: CommentEvent) -> None:
                        uid, nickname = _extract_user(event)
                        comment = getattr(event, "comment", "") or ""
                        q.enqueue_comment(uid, nickname, str(comment))

                if config.get("read_follows", True):
                    @client.on(FollowEvent)
                    async def on_follow(event: FollowEvent) -> None:
                        uid, nickname = _extract_user(event)
                        q.enqueue_follow(uid, nickname)

                if config.get("read_gifts", True):
                    @client.on(GiftEvent)
                    async def on_gift(event: GiftEvent) -> None:
                        uid, nickname = _extract_user(event)
                        gift_name, count, should_announce = _extract_gift_info(event)
                        if should_announce:
                            q.enqueue_gift(uid, nickname, gift_name, count=count)

                if config.get("read_shares", True):
                    @client.on(ShareEvent)
                    async def on_share(event: ShareEvent) -> None:
                        uid, nickname = _extract_user(event)
                        q.enqueue_share(uid, nickname)

                connect_task = asyncio.create_task(client.connect())
                stop_task = asyncio.create_task(self._stop_event.wait())
                try:
                    done, pending = await asyncio.wait(
                        {connect_task, stop_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if stop_task in done:
                        connect_task.cancel()
                        try:
                            await client.disconnect()
                        except Exception:  # noqa: BLE001
                            pass
                        break
                    stop_task.cancel()
                    exc = connect_task.exception()
                    if exc is not None:
                        raise exc
                    # Si terminó sin excepción (directo cerrado), salimos o reintentamos si no fue detenido.
                    self._emit_log("system", "El directo finalizó o se cerró la transmisión.")
                    break
                except Exception as exc:  # noqa: BLE001
                    if self._stop_event.is_set():
                        break
                    attempt += 1
                    wait_s = min(30, 5 * attempt)
                    self._emit_status("Reintentando...", "#ef4444")
                    self._emit_log(
                        "error",
                        f"No se pudo conectar a {username}",
                        f"{exc} | Verifica que el canal esté en directo. Reintento en {wait_s}s.",
                    )
                    if await self._sleep_or_stop(wait_s):
                        break
        finally:
            await q.stop()


class BotDirectoApp(ctk.CTk):
    """Ventana principal de la aplicación."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title(f"{APP_NAME} — por {APP_AUTHOR}")
        self.geometry("980x690")
        self.minsize(860, 590)

        icon_path = get_resource_path("assets/app_icon.ico")
        if icon_path.exists():
            try:
                self.iconbitmap(str(icon_path))
            except Exception:  # noqa: BLE001
                pass

        self.config_data = load_app_config()
        self.ui_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self.runner = BotRunnerThread(self.ui_queue)

        self._build_ui()
        self._load_values_into_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll_ui_queue)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=0, minsize=345)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # ---- Encabezado ----
        header = ctk.CTkFrame(self, fg_color="#111827", corner_radius=0, height=64)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        header.grid_propagate(False)

        title_frame = ctk.CTkFrame(header, fg_color="transparent")
        title_frame.grid(row=0, column=0, sticky="w", padx=20, pady=10)
        ctk.CTkLabel(
            title_frame,
            text="Bot de Directo TikTok",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#f8fafc",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_frame,
            text=f"Lectura uno a la vez con voz humana y expresiones naturales  •  {APP_COPYRIGHT}",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).pack(anchor="w")

        self.status_badge = ctk.CTkLabel(
            header,
            text="  ● Desconectado  ",
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#1f2937",
            text_color="#94a3b8",
            corner_radius=14,
            height=30,
        )
        self.status_badge.grid(row=0, column=1, sticky="e", padx=20, pady=17)

        # ---- Panel izquierdo (Controles con pestañas) ----
        left_panel = ctk.CTkFrame(self, fg_color="#0f172a", corner_radius=12)
        left_panel.grid(row=1, column=0, sticky="nsew", padx=(14, 8), pady=14)
        left_panel.grid_rowconfigure(0, weight=1)
        left_panel.grid_columnconfigure(0, weight=1)

        tabs = ctk.CTkTabview(left_panel, fg_color="transparent", segmented_button_fg_color="#1e293b")
        tabs.grid(row=0, column=0, sticky="nsew", padx=12, pady=(8, 6))
        tab_main = tabs.add("Principal")
        tab_adv = tabs.add("Avanzado")

        # -- Pestaña Principal --
        ctk.CTkLabel(tab_main, text="Usuario de TikTok Live", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(8, 2)
        )
        self.user_entry = ctk.CTkEntry(tab_main, placeholder_text="@tu_usuario", height=36)
        self.user_entry.pack(fill="x", pady=(0, 12))

        voice_row = ctk.CTkFrame(tab_main, fg_color="transparent")
        voice_row.pack(fill="x", pady=(0, 2))
        ctk.CTkLabel(voice_row, text="Voz humana en español", font=ctk.CTkFont(weight="bold")).pack(side="left")
        self.load_voices_btn = ctk.CTkButton(
            voice_row,
            text="Cargar todas",
            width=92,
            height=24,
            font=ctk.CTkFont(size=11),
            fg_color="#1e293b",
            hover_color="#334155",
            command=self._load_all_voices_async,
        )
        self.load_voices_btn.pack(side="right")

        self.voice_menu = ctk.CTkOptionMenu(tab_main, values=CURATED_VOICES, height=34)
        self.voice_menu.pack(fill="x", pady=(2, 12))

        # Sliders de voz
        self.volume_label = ctk.CTkLabel(tab_main, text="Volumen: 100%")
        self.volume_label.pack(anchor="w")
        self.volume_slider = ctk.CTkSlider(
            tab_main, from_=0.1, to=1.0, number_of_steps=18, command=self._update_slider_labels
        )
        self.volume_slider.pack(fill="x", pady=(2, 8))

        self.rate_label = ctk.CTkLabel(tab_main, text="Velocidad base: +4%")
        self.rate_label.pack(anchor="w")
        self.rate_slider = ctk.CTkSlider(
            tab_main, from_=-15, to=20, number_of_steps=35, command=self._update_slider_labels
        )
        self.rate_slider.pack(fill="x", pady=(2, 8))

        self.pitch_label = ctk.CTkLabel(tab_main, text="Tono base: +0Hz")
        self.pitch_label.pack(anchor="w")
        self.pitch_slider = ctk.CTkSlider(
            tab_main, from_=-8, to=8, number_of_steps=16, command=self._update_slider_labels
        )
        self.pitch_slider.pack(fill="x", pady=(2, 12))

        # Interruptores de eventos
        ctk.CTkLabel(tab_main, text="Qué leer en el directo", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(2, 6)
        )
        self.sw_joins = ctk.CTkSwitch(tab_main, text="Saludar a quien va entrando")
        self.sw_joins.pack(anchor="w", pady=3)
        self.sw_comments = ctk.CTkSwitch(tab_main, text="Leer comentarios uno a la vez")
        self.sw_comments.pack(anchor="w", pady=3)
        self.sw_follows = ctk.CTkSwitch(tab_main, text="Agradecer nuevos seguidores")
        self.sw_follows.pack(anchor="w", pady=3)
        self.sw_gifts = ctk.CTkSwitch(tab_main, text="Agradecer regalos")
        self.sw_gifts.pack(anchor="w", pady=3)
        self.sw_shares = ctk.CTkSwitch(tab_main, text="Agradecer compartidos")
        self.sw_shares.pack(anchor="w", pady=3)

        # -- Pestaña Avanzado --
        ctk.CTkLabel(tab_adv, text="Espera antes de re-saludar (seg)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(8, 2)
        )
        self.cooldown_entry = ctk.CTkEntry(tab_adv, height=32)
        self.cooldown_entry.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(tab_adv, text="Ventana para agrupar entradas (seg)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(4, 2)
        )
        self.group_window_entry = ctk.CTkEntry(tab_adv, height=32)
        self.group_window_entry.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(tab_adv, text="Pausa entre mensajes (ms)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(4, 2)
        )
        self.pause_entry = ctk.CTkEntry(tab_adv, height=32)
        self.pause_entry.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(tab_adv, text="Usuarios ignorados (separados por coma)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(4, 2)
        )
        self.ignore_entry = ctk.CTkEntry(tab_adv, placeholder_text="bot1, spammer", height=32)
        self.ignore_entry.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(tab_adv, text="Palabras bloqueadas (separadas por coma)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(4, 2)
        )
        self.blocked_entry = ctk.CTkEntry(tab_adv, placeholder_text="groseria1, spam", height=32)
        self.blocked_entry.pack(fill="x", pady=(0, 10))

        self.sw_humanize = ctk.CTkSwitch(tab_adv, text="Limpiar nombres raros y emojis")
        self.sw_humanize.pack(anchor="w", pady=4)

        self.save_btn = ctk.CTkButton(
            tab_adv,
            text="Guardar configuración",
            fg_color="#334155",
            hover_color="#475569",
            command=self._save_config_clicked,
        )
        self.save_btn.pack(fill="x", pady=(12, 4))

        ctk.CTkLabel(
            tab_adv,
            text=f"Archivo: {get_config_path()}",
            font=ctk.CTkFont(size=10),
            text_color="#64748b",
            wraplength=285,
            justify="left",
        ).pack(anchor="w", pady=(6, 0))

        # -- Botones de acción principales (siempre visibles abajo) --
        actions = ctk.CTkFrame(left_panel, fg_color="transparent")
        actions.grid(row=1, column=0, sticky="ew", padx=14, pady=(2, 14))

        self.connect_btn = ctk.CTkButton(
            actions,
            text="Conectar al directo",
            height=42,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#0ea5e9",
            hover_color="#0284c7",
            command=self._toggle_live,
        )
        self.connect_btn.pack(fill="x", pady=(0, 8))

        sub_row = ctk.CTkFrame(actions, fg_color="transparent")
        sub_row.pack(fill="x")
        sub_row.grid_columnconfigure((0, 1), weight=1)

        self.demo_btn = ctk.CTkButton(
            sub_row,
            text="Probar demo",
            height=34,
            fg_color="#7c3aed",
            hover_color="#6d28d9",
            command=self._start_demo,
        )
        self.demo_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.test_btn = ctk.CTkButton(
            sub_row,
            text="Probar voz",
            height=34,
            fg_color="#1e293b",
            hover_color="#334155",
            command=self._start_test,
        )
        self.test_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # ---- Panel derecho (Registro en vivo) ----
        right_panel = ctk.CTkFrame(self, fg_color="#0f172a", corner_radius=12)
        right_panel.grid(row=1, column=1, sticky="nsew", padx=(8, 14), pady=14)
        right_panel.grid_rowconfigure(1, weight=1)
        right_panel.grid_columnconfigure(0, weight=1)

        log_header = ctk.CTkFrame(right_panel, fg_color="transparent")
        log_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        ctk.CTkLabel(
            log_header,
            text="Actividad del directo en tiempo real",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")
        ctk.CTkButton(
            log_header,
            text="Limpiar",
            width=76,
            height=26,
            fg_color="#1e293b",
            hover_color="#334155",
            command=self._clear_log,
        ).pack(side="right")

        self.log_box = ctk.CTkTextbox(
            right_panel,
            fg_color="#020617",
            text_color="#e2e8f0",
            font=ctk.CTkFont(family="Consolas", size=12),
            wrap="word",
            corner_radius=8,
        )
        self.log_box.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self.log_box.configure(state="disabled")

        # Tags de color para cada tipo de evento.
        tb = self.log_box._textbox  # noqa: SLF001
        for kind, (_label, color) in EVENT_META.items():
            tb.tag_config(f"tag_{kind}", foreground=color)
        tb.tag_config("detail", foreground="#94a3b8")
        tb.tag_config("summary", foreground="#f1f5f9")
        tb.tag_config("time", foreground="#475569")

        self._append_log(
            "system",
            "¡Listo para empezar!",
            "Escribe tu usuario de TikTok Live y pulsa 'Conectar al directo', o prueba con 'Probar demo'.",
        )

    def _load_values_into_ui(self) -> None:
        c = self.config_data
        self.user_entry.insert(0, str(c.get("tiktok_username", "@tu_usuario")))

        voice = str(c.get("voice", "es-MX-DaliaNeural"))
        if voice not in CURATED_VOICES:
            self.voice_menu.configure(values=[voice] + CURATED_VOICES)
        self.voice_menu.set(voice)

        self.volume_slider.set(float(c.get("volume", 1.0)))
        self.rate_slider.set(parse_percent(str(c.get("base_rate", "+4%"))))
        self.pitch_slider.set(parse_hz(str(c.get("base_pitch", "+0Hz"))))
        self._update_slider_labels()

        for sw, key in (
            (self.sw_joins, "read_joins"),
            (self.sw_comments, "read_comments"),
            (self.sw_follows, "read_follows"),
            (self.sw_gifts, "read_gifts"),
            (self.sw_shares, "read_shares"),
            (self.sw_humanize, "humanize_names"),
        ):
            if c.get(key, True):
                sw.select()
            else:
                sw.deselect()

        self.cooldown_entry.insert(0, str(c.get("join_cooldown_seconds", 120)))
        self.group_window_entry.insert(0, str(c.get("group_joins_window_seconds", 4.0)))
        self.pause_entry.insert(0, str(c.get("pause_between_messages_ms", 420)))
        self.ignore_entry.insert(0, ", ".join(c.get("ignore_users", [])))
        self.blocked_entry.insert(0, ", ".join(c.get("blocked_words", [])))

    def _update_slider_labels(self, _value: float | None = None) -> None:
        vol_pct = int(round(self.volume_slider.get() * 100))
        rate_val = int(round(self.rate_slider.get()))
        pitch_val = int(round(self.pitch_slider.get()))
        self.volume_label.configure(text=f"Volumen: {vol_pct}%")
        self.rate_label.configure(text=f"Velocidad base: {format_percent(rate_val)}")
        self.pitch_label.configure(text=f"Tono base: {format_hz(pitch_val)}")

    def _collect_config(self) -> Dict[str, Any]:
        def _safe_float(text: str, default: float) -> float:
            try:
                return max(0.0, float(text.strip()))
            except ValueError:
                return default

        def _safe_int(text: str, default: int) -> int:
            try:
                return max(0, int(float(text.strip())))
            except ValueError:
                return default

        ignore_users = [x.strip() for x in self.ignore_entry.get().split(",") if x.strip()]
        blocked_words = [x.strip() for x in self.blocked_entry.get().split(",") if x.strip()]

        cfg = dict(self.config_data)
        cfg.update(
            {
                "tiktok_username": self.user_entry.get().strip() or "@tu_usuario",
                "voice": self.voice_menu.get().strip() or "es-MX-DaliaNeural",
                "volume": round(float(self.volume_slider.get()), 2),
                "base_rate": format_percent(int(round(self.rate_slider.get()))),
                "base_pitch": format_hz(int(round(self.pitch_slider.get()))),
                "read_joins": bool(self.sw_joins.get()),
                "read_comments": bool(self.sw_comments.get()),
                "read_follows": bool(self.sw_follows.get()),
                "read_gifts": bool(self.sw_gifts.get()),
                "read_shares": bool(self.sw_shares.get()),
                "humanize_names": bool(self.sw_humanize.get()),
                "join_cooldown_seconds": _safe_float(self.cooldown_entry.get(), 120.0),
                "group_joins_window_seconds": _safe_float(self.group_window_entry.get(), 4.0),
                "pause_between_messages_ms": _safe_int(self.pause_entry.get(), 420),
                "ignore_users": ignore_users,
                "blocked_words": blocked_words,
            }
        )
        self.config_data = cfg
        return cfg

    def _save_config_clicked(self) -> None:
        cfg = self._collect_config()
        path = save_app_config(cfg)
        self._append_log("system", "Configuración guardada", str(path))

    def _set_running_buttons(self, running: bool) -> None:
        if running:
            self.connect_btn.configure(text="Detener", fg_color="#e11d48", hover_color="#be123c")
            self.demo_btn.configure(state="disabled")
            self.test_btn.configure(state="disabled")
        else:
            self.connect_btn.configure(text="Conectar al directo", fg_color="#0ea5e9", hover_color="#0284c7")
            self.demo_btn.configure(state="normal")
            self.test_btn.configure(state="normal")

    def _toggle_live(self) -> None:
        if self.runner.is_running:
            self._append_log("system", "Deteniendo bot...")
            self.runner.stop()
            return

        cfg = self._collect_config()
        username = cfg["tiktok_username"].strip()
        if not username or username.lower() == "@tu_usuario":
            self._append_log(
                "error",
                "Falta tu usuario de TikTok Live",
                "Escribe tu @usuario en el campo de arriba antes de conectar (o usa 'Probar demo').",
            )
            self.user_entry.focus_set()
            return
        save_app_config(cfg)
        self._set_running_buttons(True)
        self.runner.start_mode("live", cfg)

    def _start_demo(self) -> None:
        if self.runner.is_running:
            return
        cfg = self._collect_config()
        save_app_config(cfg)
        self._set_running_buttons(True)
        self.runner.start_mode("demo", cfg)

    def _start_test(self) -> None:
        if self.runner.is_running:
            return
        cfg = self._collect_config()
        save_app_config(cfg)
        self._set_running_buttons(True)
        self.runner.start_mode("test", cfg)

    def _load_all_voices_async(self) -> None:
        self.load_voices_btn.configure(state="disabled", text="Cargando...")

        def worker() -> None:
            try:
                voices = asyncio.run(list_spanish_voices())
                names = [v[0] for v in voices]
                self.ui_queue.put(("voices", names))
            except Exception as exc:  # noqa: BLE001
                self.ui_queue.put(("voices_error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _append_log(self, kind: str, summary: str, detail: str = "") -> None:
        label, _color = EVENT_META.get(kind, (kind.upper(), "#e2e8f0"))
        ts = time.strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        tb = self.log_box._textbox  # noqa: SLF001
        tb.insert("end", f"[{ts}] ", "time")
        tb.insert("end", f"[{label}] ", f"tag_{kind}")
        tb.insert("end", f"{summary}\n", "summary")
        if detail:
            tb.insert("end", f"           ↳ {detail}\n", "detail")
        tb.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _poll_ui_queue(self) -> None:
        try:
            while True:
                event_type, payload = self.ui_queue.get_nowait()
                if event_type == "log":
                    kind, summary, detail = payload
                    self._append_log(kind, summary, detail)
                elif event_type == "status":
                    label, color = payload
                    self.status_badge.configure(text=f"  ● {label}  ", text_color=color)
                elif event_type == "finished":
                    self._set_running_buttons(False)
                elif event_type == "voices":
                    names: List[str] = payload
                    if names:
                        current = self.voice_menu.get()
                        self.voice_menu.configure(values=names)
                        self.voice_menu.set(current if current in names else names[0])
                        self._append_log("system", f"Se cargaron {len(names)} voces en español.")
                    self.load_voices_btn.configure(state="normal", text="Cargar todas")
                elif event_type == "voices_error":
                    self._append_log("error", "No se pudieron cargar las voces", str(payload))
                    self.load_voices_btn.configure(state="normal", text="Cargar todas")
        except queue.Empty:
            pass
        self.after(100, self._poll_ui_queue)

    def _on_close(self) -> None:
        try:
            save_app_config(self._collect_config())
        except Exception:  # noqa: BLE001
            pass
        if self.runner.is_running:
            self.runner.stop()
        self.destroy()


def main() -> None:
    app = BotDirectoApp()
    app.mainloop()


if __name__ == "__main__":
    main()
