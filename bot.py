"""Bot de TikTok Live que lee comentarios uno a la vez y saluda con expresión humana."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

try:
    from colorama import Fore, Style, init as colorama_init

    colorama_init(autoreset=True)
except ImportError:
    class _NoColor:
        CYAN = GREEN = YELLOW = MAGENTA = BLUE = RED = WHITE = RESET_ALL = ""

    Fore = Style = _NoColor()

from expressions import ExpressionEngine, ExpressiveLine
from queue_manager import LiveQueueManager
from speech import SpeechEngine, list_spanish_voices

CONFIG_PATH = Path(__file__).resolve().parent / "config.json"

EVENT_STYLES = {
    "join": ("ENTRADA", Fore.CYAN),
    "comment": ("COMENTARIO", Fore.GREEN),
    "follow": ("SIGUIENDO", Fore.MAGENTA),
    "gift": ("REGALO", Fore.YELLOW),
    "share": ("COMPARTIDO", Fore.BLUE),
}

EMOTION_LABELS = {
    "warm_welcome": "cálido",
    "returning": "cercano",
    "excited": "emocionado",
    "curious": "curioso",
    "laughing": "risueño",
    "grateful": "agradecido",
    "empathetic": "empático",
    "casual": "natural",
}


def load_config(path: Path = CONFIG_PATH) -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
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
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        defaults.update(loaded)
    return defaults


def print_spoken_event(kind: str, raw_summary: str, line: ExpressiveLine) -> None:
    label, color = EVENT_STYLES.get(kind, (kind.upper(), Fore.WHITE))
    emotion_es = EMOTION_LABELS.get(line.emotion, line.emotion)
    print(f"{color}[{label}]{Style.RESET_ALL} {raw_summary}")
    print(f"   {Style.DIM if hasattr(Style, 'DIM') else ''}↳ ({emotion_es} | vel {line.rate} | tono {line.pitch}){Style.RESET_ALL} \"{line.text}\"")


def build_components(config: Dict[str, Any], voice_override: str | None, dry_run: bool) -> LiveQueueManager:
    voice = voice_override or config["voice"]
    expressions = ExpressionEngine(
        base_rate=config["base_rate"],
        base_pitch=config["base_pitch"],
        humanize_names_enabled=bool(config["humanize_names"]),
        max_comment_length=int(config["max_comment_length"]),
        blocked_words=config.get("blocked_words", []),
    )
    speech = SpeechEngine(
        voice=voice,
        volume=float(config["volume"]),
        pause_between_messages_ms=int(config["pause_between_messages_ms"]),
        dry_run=dry_run,
    )
    return LiveQueueManager(
        expressions=expressions,
        speech=speech,
        on_speak=print_spoken_event,
        join_cooldown_seconds=float(config["join_cooldown_seconds"]),
        group_joins_window_seconds=float(config["group_joins_window_seconds"]),
        max_queue_size=int(config["max_queue_size"]),
        ignore_users=set(config.get("ignore_users", [])),
    )


async def run_list_voices() -> None:
    print(f"{Fore.CYAN}Buscando voces en español disponibles en edge-tts...{Style.RESET_ALL}\n")
    voices = await list_spanish_voices()
    for short_name, gender, locale in voices:
        print(f"  {short_name:<28} | {gender:<7} | {locale}")
    print(f"\nTotal: {len(voices)} voces en español.")


async def run_voice_test(config: Dict[str, Any], voice_override: str | None, dry_run: bool) -> None:
    queue = build_components(config, voice_override=voice_override, dry_run=dry_run)
    voice = voice_override or config["voice"]
    print(f"{Fore.GREEN}Probando expresiones con la voz: {voice}{Style.RESET_ALL}\n")
    queue.start()
    try:
        queue.enqueue_join("carlos_mx", "Carlos")
        await asyncio.sleep(0.1)
        # Fuerza una pequeña separación para escuchar saludo individual, luego comentarios variados.
        queue.group_joins_window_seconds = 0.2
        queue.enqueue_comment("ana", "Ana", "¿Qué juego estás jugando hoy?")
        queue.enqueue_comment("luis", "Luis", "jajajaja qué buen momento 😂")
        queue.enqueue_comment("sofia", "Sofía", "Hoy tuve un día muy triste 😔")
        queue.enqueue_follow("mateo", "Mateo")
        queue.enqueue_gift("valeria", "Valeria", "Rose", count=1)
        await queue.wait_until_idle()
    finally:
        await queue.stop()


async def run_demo(config: Dict[str, Any], voice_override: str | None, dry_run: bool) -> None:
    queue = build_components(config, voice_override=voice_override, dry_run=dry_run)
    voice = voice_override or config["voice"]
    print(f"{Fore.CYAN}=== MODO DEMO ==={Style.RESET_ALL}")
    print(f"Voz activa: {voice} | dry-run: {dry_run}")
    print("Simulando un directo con entradas, comentarios uno a la vez, follow, regalo y retorno...\n")

    # En demo acortamos un poco la ventana de agrupación para que se sienta ágil.
    queue.join_cooldown_seconds = 3.0
    queue.group_joins_window_seconds = 1.5
    queue.start()
    try:
        # 1. Entra una persona sola
        queue.enqueue_join("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨")
        await asyncio.sleep(2.2)

        # 2. Llegan dos comentarios seguidos de la misma persona
        queue.enqueue_comment("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨", "Holaaa q tal estas hoy??")
        queue.enqueue_comment("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨", "Me encanta tu directo ❤️")

        # 3. Dos personas entran casi al mismo tiempo -> saludo grupal natural
        queue.enqueue_join("diego_gt", "Diego")
        await asyncio.sleep(0.2)
        queue.enqueue_join("camila_ar", "Camila")

        # 4. Comentarios con distintas emociones
        queue.enqueue_comment("diego_gt", "Diego", "jajaja no puede ser lo que paso xd 😂")
        queue.enqueue_comment("camila_ar", "Camila", "Saludos desde Argentina! 🙌")
        queue.enqueue_comment("pedro_triste", "Pedro", "La verdad tuve un mal dia hoy 😢")

        # 5. Follow, regalo y compartido
        queue.enqueue_follow("camila_ar", "Camila")
        queue.enqueue_gift("diego_gt", "Diego", "Rose", count=3)
        queue.enqueue_share("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨")

        # 6. Persona que regresa después del cooldown
        await asyncio.sleep(3.5)
        queue.enqueue_join("maria_99", "𝕸𝖆𝖗𝖎𝖆_1999✨")

        await queue.wait_until_idle()
        print(f"\n{Fore.GREEN}Demo finalizada correctamente.{Style.RESET_ALL}")
    finally:
        await queue.stop()


def _extract_user(event: Any) -> tuple[str, str]:
    user = getattr(event, "user", None)
    if user is None:
        return ("desconocido", "amigo")
    unique_id = getattr(user, "unique_id", None) or getattr(user, "username", None) or ""
    nickname = (
        getattr(user, "nick_name", None)
        or getattr(user, "nickname", None)
        or unique_id
        or "amigo"
    )
    uid = unique_id or nickname
    return (str(uid), str(nickname))


def _extract_gift_info(event: Any) -> tuple[str, int, bool]:
    """Devuelve (nombre_regalo, cantidad, debe_anunciarse_ahora)."""
    gift = getattr(event, "gift", None)
    gift_name = "regalo"
    if gift is not None:
        gift_name = (
            getattr(gift, "gift_name", None)
            or getattr(gift, "name", None)
            or getattr(getattr(gift, "info", None), "name", None)
            or "regalo"
        )
    repeat_count = int(getattr(event, "repeat_count", 1) or 1)
    # En TikTokLive 7.x: gift.streakable indica si es combo; event.streaking indica si sigue activo.
    streakable = bool(getattr(gift, "streakable", False)) if gift is not None else False
    streaking = bool(getattr(event, "streaking", False))
    should_announce = not (streakable and streaking)
    return (str(gift_name), repeat_count, should_announce)


async def run_live(config: Dict[str, Any], username: str, voice_override: str | None, dry_run: bool) -> None:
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

    clean_user = username.strip()
    if not clean_user.startswith("@"):
        clean_user = f"@{clean_user}"

    queue = build_components(config, voice_override=voice_override, dry_run=dry_run)
    voice = voice_override or config["voice"]

    print(f"{Fore.CYAN}=================================================={Style.RESET_ALL}")
    print(f"  Bot de TikTok Live (lectura humana uno a la vez)")
    print(f"  Canal: {clean_user}")
    print(f"  Voz:   {voice}")
    print(f"  Pulsa Ctrl+C para detener.")
    print(f"{Fore.CYAN}=================================================={Style.RESET_ALL}\n")

    queue.start()
    client = TikTokLiveClient(unique_id=clean_user)

    @client.on(ConnectEvent)
    async def on_connect(event: ConnectEvent) -> None:
        room_id = getattr(event, "room_id", "desconocida")
        print(f"{Fore.GREEN}[CONECTADO]{Style.RESET_ALL} Escuchando el directo de {clean_user} (sala {room_id}).\n")

    @client.on(DisconnectEvent)
    async def on_disconnect(_: DisconnectEvent) -> None:
        print(f"{Fore.YELLOW}[DESCONECTADO]{Style.RESET_ALL} Se perdió la conexión con {clean_user}.")

    if config.get("read_joins", True):
        @client.on(JoinEvent)
        async def on_join(event: JoinEvent) -> None:
            uid, nickname = _extract_user(event)
            queue.enqueue_join(uid, nickname)

    if config.get("read_comments", True):
        @client.on(CommentEvent)
        async def on_comment(event: CommentEvent) -> None:
            uid, nickname = _extract_user(event)
            comment = getattr(event, "comment", "") or ""
            queue.enqueue_comment(uid, nickname, str(comment))

    if config.get("read_follows", True):
        @client.on(FollowEvent)
        async def on_follow(event: FollowEvent) -> None:
            uid, nickname = _extract_user(event)
            queue.enqueue_follow(uid, nickname)

    if config.get("read_gifts", True):
        @client.on(GiftEvent)
        async def on_gift(event: GiftEvent) -> None:
            uid, nickname = _extract_user(event)
            gift_name, count, should_announce = _extract_gift_info(event)
            if should_announce:
                queue.enqueue_gift(uid, nickname, gift_name, count=count)

    if config.get("read_shares", True):
        @client.on(ShareEvent)
        async def on_share(event: ShareEvent) -> None:
            uid, nickname = _extract_user(event)
            queue.enqueue_share(uid, nickname)

    try:
        attempt = 0
        while True:
            try:
                await client.connect()
                break
            except KeyboardInterrupt:
                break
            except Exception as exc:  # noqa: BLE001
                attempt += 1
                wait_s = min(30, 5 * attempt)
                print(
                    f"{Fore.RED}[ERROR CONEXIÓN]{Style.RESET_ALL} {exc}\n"
                    f"   Verifica que {clean_user} esté en directo ahora mismo. "
                    f"Reintentando en {wait_s}s... (Ctrl+C para salir)"
                )
                await asyncio.sleep(wait_s)
    finally:
        await queue.stop()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bot de TikTok Live que lee comentarios uno a la vez con voz humana expresiva."
    )
    parser.add_argument("--user", "-u", help="Usuario de TikTok Live (ej: @tu_usuario).")
    parser.add_argument("--voice", "-v", help="Voz de edge-tts (ej: es-MX-DaliaNeural).")
    parser.add_argument("--demo", action="store_true", help="Simula un directo completo para probar el bot.")
    parser.add_argument("--test", action="store_true", help="Reproduce una prueba rápida de tonos y expresiones.")
    parser.add_argument("--list-voices", action="store_true", help="Lista todas las voces en español disponibles.")
    parser.add_argument("--dry-run", action="store_true", help="Muestra en consola lo que diría sin reproducir audio.")
    return parser.parse_args()


def main() -> None:
    if sys.platform == "win32":
        # Asegura emojis y tildes en consola de Windows.
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    args = parse_args()
    config = load_config()

    try:
        if args.list_voices:
            asyncio.run(run_list_voices())
            return

        if args.test:
            asyncio.run(run_voice_test(config, voice_override=args.voice, dry_run=args.dry_run))
            return

        if args.demo:
            asyncio.run(run_demo(config, voice_override=args.voice, dry_run=args.dry_run))
            return

        username = (args.user or config.get("tiktok_username") or "").strip()
        if not username or username.lower() == "@tu_usuario":
            print(f"{Fore.YELLOW}No configuraste todavía tu usuario en config.json.{Style.RESET_ALL}")
            username = input("Escribe tu usuario de TikTok Live (ej: @mi_canal): ").strip()
            if not username:
                print("No se indicó usuario. Saliendo.")
                return

        asyncio.run(run_live(config, username=username, voice_override=args.voice, dry_run=args.dry_run))
    except KeyboardInterrupt:
        print(f"\n{Fore.YELLOW}Bot detenido por el usuario. ¡Hasta luego!{Style.RESET_ALL}")


if __name__ == "__main__":
    main()
