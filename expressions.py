"""Motor de expresiones humanas, limpieza de texto y detección de tono."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import random
import re
import unicodedata
from typing import Dict, List, Sequence, Tuple


@dataclass(frozen=True)
class VoiceStyle:
    """Ajuste de velocidad y tono relativo para dar emoción natural a la voz."""

    emotion: str
    rate_delta: int = 0   # porcentaje (+/-)
    pitch_delta: int = 0  # Hz (+/-)
    rate_jitter: int = 2
    pitch_jitter: int = 1


@dataclass(frozen=True)
class ExpressiveLine:
    """Frase lista para pronunciar junto con su estilo emocional."""

    text: str
    emotion: str
    rate: str
    pitch: str


VOICE_STYLES: Dict[str, VoiceStyle] = {
    "warm_welcome": VoiceStyle("warm_welcome", rate_delta=2, pitch_delta=3, rate_jitter=2, pitch_jitter=1),
    "returning": VoiceStyle("returning", rate_delta=4, pitch_delta=4, rate_jitter=2, pitch_jitter=1),
    "excited": VoiceStyle("excited", rate_delta=7, pitch_delta=6, rate_jitter=2, pitch_jitter=2),
    "curious": VoiceStyle("curious", rate_delta=0, pitch_delta=3, rate_jitter=2, pitch_jitter=1),
    "laughing": VoiceStyle("laughing", rate_delta=6, pitch_delta=5, rate_jitter=2, pitch_jitter=1),
    "grateful": VoiceStyle("grateful", rate_delta=-2, pitch_delta=2, rate_jitter=2, pitch_jitter=1),
    "empathetic": VoiceStyle("empathetic", rate_delta=-8, pitch_delta=-3, rate_jitter=1, pitch_jitter=1),
    "casual": VoiceStyle("casual", rate_delta=0, pitch_delta=0, rate_jitter=2, pitch_jitter=1),
}

# Reemplazos de abreviaturas comunes de chat en español para sonar natural.
SLANG_REPLACEMENTS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bxq\b", re.IGNORECASE), "por qué"),
    (re.compile(r"\bpq\b", re.IGNORECASE), "porque"),
    (re.compile(r"\btmb\b|\btb\b", re.IGNORECASE), "también"),
    (re.compile(r"\btqm\b", re.IGNORECASE), "te quiero mucho"),
    (re.compile(r"\bntp\b", re.IGNORECASE), "no te preocupes"),
    (re.compile(r"\bbn\b", re.IGNORECASE), "bien"),
    (re.compile(r"\bdnd\b", re.IGNORECASE), "dónde"),
    (re.compile(r"\bq\b", re.IGNORECASE), "que"),
    (re.compile(r"\bk\b", re.IGNORECASE), "que"),
    (re.compile(r"\bps\b", re.IGNORECASE), "pues"),
    (re.compile(r"\bpa\b", re.IGNORECASE), "para"),
    (re.compile(r"\btk\b", re.IGNORECASE), "te quiero"),
    (re.compile(r"\bsi\s+q\s+si\b", re.IGNORECASE), "sí que sí"),
    (re.compile(r"\bwtf\b", re.IGNORECASE), "qué locura"),
    (re.compile(r"\bomg\b", re.IGNORECASE), "oh por Dios"),
    (re.compile(r"\bpls\b|\bplis\b|\bplz\b", re.IGNORECASE), "por favor"),
    (re.compile(r"\bgrax\b|\bgxs\b", re.IGNORECASE), "gracias"),
    (re.compile(r"\bsldos?\b|\bsaluditos\b", re.IGNORECASE), "saludos"),
    (re.compile(r"\bholi+\b|\bholaa+\b", re.IGNORECASE), "hola"),
    (re.compile(r"\bxd+\b", re.IGNORECASE), ""),
]

URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
MENTION_RE = re.compile(r"@([A-Za-z0-9_.]+)")
LAUGH_RE = re.compile(r"\b(ja){2,}j?|\b(je){2,}j?|\b(ji){2,}j?|\blol\b|\blmao\b", re.IGNORECASE)
XD_RE = re.compile(r"\bxd+\b", re.IGNORECASE)
REPEATED_CHAR_RE = re.compile(r"(.)\1{2,}", re.IGNORECASE)
MULTISPACE_RE = re.compile(r"\s+")

LAUGH_EMOJIS = set("😂🤣😹😆😄")
SAD_EMOJIS = set("😢😭😔😞💔🥺😩😫")
LOVE_EMOJIS = set("❤❤️💖💕💗💓😍🥰😘🫶🙏🌹✨")
EXCITED_EMOJIS = set("🔥🎉🥳🤩👏🙌💥⚡😱😮")

SAD_KEYWORDS = re.compile(
    r"\b(triste|llorando|lloro|mal d[ií]a|me siento mal|deprimid[oa]|extra[ñn]o|falleci[oó]|duele|soledad|solo estoy|malo|horrible|perd[ií])\b",
    re.IGNORECASE,
)
GRATEFUL_KEYWORDS = re.compile(
    r"\b(gracias|te amo|me encantas?|eres lo mejor|qu[eé] lind[oa]|buen directo|gran directo|saludos?|bendiciones|abrazos?|besos?)\b",
    re.IGNORECASE,
)
EXCITED_KEYWORDS = re.compile(
    r"\b(wow|wao|gua+u|no manches|no puede ser|incre[ií]ble|brutal|genial|[eé]pico|vamos|vamoo+s|por fin|ganamos|me encanta)\b",
    re.IGNORECASE,
)

# Frases variadas y humanas (neutras en género para evitar errores con nombres).
JOIN_SINGLE_TEMPLATES: List[str] = [
    "¡Hey, hola {name}! Qué gusto verte por aquí.",
    "¡Pasa adelante, {name}! Qué bueno que llegaste.",
    "¡Mira quién llegó! Hola {name}, ¿cómo estás?",
    "¡Hola {name}! Ponte a gusto, gracias por pasarte.",
    "¡Qué onda, {name}! Qué alegría tenerte en el directo.",
    "¡Bienvenido al directo, {name}! Ojalá la pases súper bien.",
    "¡Saludos, {name}! Qué bueno verte sumarte por acá.",
    "¡Hola, hola {name}! Gracias por entrar a acompañar un rato.",
    "¡Ey, {name}! Justo a tiempo, qué gusto que estés aquí.",
    "¡Qué tal, {name}! Me alegra mucho que te hayas unido.",
    "¡Buenas, {name}! Siéntete en casa.",
    "¡Ahí está {name}! Hola, qué tal tu día.",
    "¡Un saludo grande para {name}, que acaba de llegar!",
    "¡Hola {name}! Qué buena vibra que te pases por el live.",
    "¡Hey {name}! Qué bonito verte por aquí, pásale.",
    "¡Miren nada más, llegó {name}! ¡Hola!",
]

JOIN_RETURNING_TEMPLATES: List[str] = [
    "¡Hey, volviste {name}! Qué bueno verte de nuevo.",
    "¡Otra vez por aquí, {name}! Siempre es un gusto.",
    "¡Qué tal de nuevo, {name}! No nos abandones.",
    "¡Hola de vuelta, {name}! Ya se te extrañaba por acá.",
    "¡Mira, regresó {name}! Qué alegría.",
]

JOIN_GROUP_TEMPLATES: List[str] = [
    "¡Hola {names}! Qué gusto verlos entrar al directo.",
    "¡Saludos a {names}! Pónganse cómodos, gracias por pasarse.",
    "¡Hey, hola {names}! Qué bueno que se sumaron.",
    "¡Bienvenidos {names}! Qué alegría tenerlos por aquí.",
    "¡Miren cuánta compañía! Hola {names}, ¿cómo están?",
]

JOIN_CROWD_TEMPLATES: List[str] = [
    "¡Wow, cuánta gente llegando! Hola {names} y todos los que acaban de entrar.",
    "¡Se puso bueno esto! Qué gusto recibir a {names} y a toda la gente nueva.",
    "¡Hola a todos los que van entrando! En especial a {names}, gracias por sumarse.",
]

COMMENT_LEAD_TEMPLATES: Dict[str, List[str]] = {
    "casual": [
        "{name} dice: {comment}",
        "Mira, {name} nos comenta: {comment}",
        "{name} escribe: {comment}",
        "Por acá {name} comenta: {comment}",
        "A ver, {name} dice: {comment}",
        "Dice {name}: {comment}",
        "Nos deja {name}: {comment}",
        "{name} opina: {comment}",
    ],
    "curious": [
        "Mmm, {name} pregunta: {comment}",
        "Oye, {name} quiere saber: {comment}",
        "A ver, pregunta de {name}: {comment}",
        "Nos pregunta {name}: {comment}",
        "Fíjate que {name} pregunta: {comment}",
    ],
    "laughing": [
        "¡Qué risa! {name} dice: {comment}",
        "Ja ja, mira lo que pone {name}: {comment}",
        "Ay no, {name} se ríe y dice: {comment}",
        "Ja, {name} nos suelta: {comment}",
    ],
    "excited": [
        "¡Opa! {name} dice con toda la actitud: {comment}",
        "¡Escuchen a {name}! {comment}",
        "¡Eso! {name} comenta: {comment}",
        "¡Qué buena energía! {name} dice: {comment}",
    ],
    "grateful": [
        "¡Ay, qué lindo! {name} dice: {comment}",
        "Qué bonito mensaje de {name}: {comment}",
        "Mira qué detalle, {name} escribe: {comment}",
    ],
    "empathetic": [
        "Oigan, {name} nos comparte algo: {comment}",
        "Ay, {name} nos dice: {comment}",
        "Un abrazo para {name}, que nos comenta: {comment}",
    ],
}

SAME_USER_FOLLOWUP_TEMPLATES: List[str] = [
    "Y {name} agrega: {comment}",
    "También dice {name}: {comment}",
    "Sigue {name}: {comment}",
    "Y añade: {comment}",
    "Y además comenta: {comment}",
]

FOLLOW_TEMPLATES: List[str] = [
    "¡Muchísimas gracias por seguirme, {name}! Qué alegría tenerte en la comunidad.",
    "¡Ey, gracias por ese follow, {name}! Se te agradece un montón.",
    "¡Aww, {name} empezó a seguirnos! Gracias de corazón.",
    "¡Un aplauso para {name} por ese follow! Gracias por apoyar.",
    "¡Qué detallazo, {name}! Gracias por seguir la cuenta.",
    "¡Sí! Gracias por unirte, {name}. Eres lo máximo.",
]

GIFT_SINGLE_TEMPLATES: List[str] = [
    "¡Ay, qué detallazo! Muchísimas gracias {name} por {gift}.",
    "¡Wow! {name} nos mandó {gift}. ¡Mil gracias de corazón!",
    "¡No manches, {name}! Gracias por {gift}, qué buena vibra.",
    "¡Gracias, gracias {name} por {gift}! Se agradece muchísimo.",
    "¡Qué increíble detalle de {name}! Muchas gracias por {gift}.",
]

GIFT_MULTI_TEMPLATES: List[str] = [
    "¡Wow, wow! {name} nos mandó {count} {gift}. ¡Muchísimas gracias por tanto apoyo!",
    "¡No te pases, {name}! {count} {gift}. ¡Te la rifaste, mil gracias!",
    "¡Qué locura! Gracias {name} por {count} {gift}, de verdad te luciste.",
]

SHARE_TEMPLATES: List[str] = [
    "¡Gracias por compartir el directo, {name}! Nos ayudas muchísimo.",
    "¡Ey, {name} compartió el live! Qué grande, mil gracias.",
    "¡Se agradece un montón que compartas, {name}!",
    "¡Qué buen apoyo, {name}! Gracias por compartir.",
]

# Nombres amigables en español para regalos comunes de TikTok: (singular, plural).
GIFT_NAME_MAP: Dict[str, Tuple[str, str]] = {
    "rose": ("una rosa", "rosas"),
    "rosa": ("una rosa", "rosas"),
    "tiktok": ("un regalo de TikTok", "regalos de TikTok"),
    "heart me": ("un corazón", "corazones"),
    "finger heart": ("un corazoncito", "corazoncitos"),
    "ice cream cone": ("un helado", "helados"),
    "gg": ("un GG", "GGs"),
    "doughnut": ("una dona", "donas"),
    "perfume": ("un perfume", "perfumes"),
    "cap": ("una gorra", "gorras"),
    "confetti": ("confeti", "confetis"),
    "love you": ("un te quiero", "te quieros"),
    "panda": ("un panda", "pandas"),
    "corgi": ("un perrito corgi", "perritos corgi"),
    "lion": ("un león", "leones"),
    "universe": ("un universo", "universos"),
}


def parse_percent(value: str) -> int:
    match = re.search(r"([+-]?\d+)", str(value))
    return int(match.group(1)) if match else 0


def parse_hz(value: str) -> int:
    match = re.search(r"([+-]?\d+)", str(value))
    return int(match.group(1)) if match else 0


def format_percent(value: int) -> str:
    clamped = max(-20, min(25, value))
    return f"+{clamped}%" if clamped >= 0 else f"{clamped}%"


def format_hz(value: int) -> str:
    clamped = max(-10, min(12, value))
    return f"+{clamped}Hz" if clamped >= 0 else f"{clamped}Hz"


def _strip_emojis_and_symbols(text: str) -> str:
    """Elimina emojis y símbolos decorativos manteniendo letras, números y puntuación básica."""
    cleaned_chars: List[str] = []
    for ch in text:
        # Elimina selectores de variación y separadores invisibles de emoji.
        if ch in "\ufe0e\ufe0f\u200d\u200b\u200c":
            continue
        cat = unicodedata.category(ch)
        if cat.startswith(("L", "N", "Z")) or ch in ".,;:!?¿¡'\"-()":
            cleaned_chars.append(ch)
        elif cat == "Mn":
            # Mantiene tildes y diéresis.
            cleaned_chars.append(ch)
        else:
            cleaned_chars.append(" ")
    return MULTISPACE_RE.sub(" ", "".join(cleaned_chars)).strip()


def humanize_name(raw_name: str, fallback: str = "amigo") -> str:
    """Limpia apodos decorados de TikTok para que la voz los pronuncie con naturalidad."""
    if not raw_name:
        return fallback

    # Normaliza fuentes estilizadas (ej: 𝕮𝖆𝖗𝖑𝖔𝖘 -> Carlos).
    text = unicodedata.normalize("NFKC", raw_name)
    text = text.replace("_", " ").replace(".", " ").replace("-", " ")
    text = _strip_emojis_and_symbols(text)

    # Quita sufijos largos de dígitos aleatorios (ej: "carlos 1998432" -> "carlos").
    tokens = [t for t in text.split() if not (t.isdigit() and len(t) >= 3)]
    cleaned = " ".join(tokens).strip(" .,;:!?\"'()")

    # Si quedó un nombre demasiado largo, toma las primeras dos palabras.
    words = cleaned.split()
    if len(words) > 2:
        cleaned = " ".join(words[:2])

    # Si no contiene ninguna letra (ej: solo números o emojis), usa fallback.
    if not any(ch.isalpha() for ch in cleaned):
        return fallback

    # Evita gritar nombres en puras mayúsculas.
    if cleaned.isupper() and len(cleaned) > 3:
        cleaned = cleaned.title()

    return cleaned


def detect_emotion(raw_text: str) -> str:
    """Detecta el tono emocional predominante de un comentario."""
    if not raw_text:
        return "casual"

    has_sad_emoji = any(ch in SAD_EMOJIS for ch in raw_text)
    has_laugh_emoji = any(ch in LAUGH_EMOJIS for ch in raw_text)
    has_love_emoji = any(ch in LOVE_EMOJIS for ch in raw_text)
    has_excited_emoji = any(ch in EXCITED_EMOJIS for ch in raw_text)

    if has_sad_emoji or SAD_KEYWORDS.search(raw_text):
        return "empathetic"
    if has_laugh_emoji or LAUGH_RE.search(raw_text) or XD_RE.search(raw_text):
        return "laughing"
    if "?" in raw_text or "¿" in raw_text:
        return "curious"
    if has_love_emoji or GRATEFUL_KEYWORDS.search(raw_text):
        return "grateful"
    if "!" in raw_text or has_excited_emoji or EXCITED_KEYWORDS.search(raw_text):
        return "excited"
    return "casual"


def clean_comment_text(raw_text: str, max_length: int = 220, blocked_words: Sequence[str] = ()) -> str:
    """Normaliza un comentario de chat para lectura fluida y natural."""
    text = unicodedata.normalize("NFKC", raw_text or "").strip()
    if not text:
        return ""

    # Filtro básico de palabras bloqueadas.
    lowered = text.lower()
    for word in blocked_words:
        w = word.strip().lower()
        if w and w in lowered:
            return ""

    # Reemplaza URLs y menciones.
    text = URL_RE.sub("un enlace", text)
    text = MENTION_RE.sub(lambda m: humanize_name(m.group(1), ""), text)

    # Quita "xd" y emojis para que la voz no diga nombres raros ni repita risas.
    text = XD_RE.sub("", text)
    text = _strip_emojis_and_symbols(text)

    # Convierte risas escritas muy largas a un "ja ja" natural.
    text = LAUGH_RE.sub("ja ja", text)
    # Limpia espacio antes de puntuación que pueda quedar al quitar emojis/xd.
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)

    # Reduce letras alargadas exageradas ("holaaaaaa" -> "holaa").
    text = REPEATED_CHAR_RE.sub(r"\1\1", text)

    # Aplica reemplazos de abreviaturas comunes.
    for pattern, replacement in SLANG_REPLACEMENTS:
        text = pattern.sub(replacement, text)

    # Normaliza signos repetidos ("???" -> "?", "!!!" -> "!").
    text = re.sub(r"\?{2,}", "?", text)
    text = re.sub(r"!{2,}", "!", text)
    text = re.sub(r"\.{4,}", "...", text)
    text = MULTISPACE_RE.sub(" ", text).strip()

    if not any(ch.isalnum() for ch in text):
        return ""

    # Recorta suavemente en límite de palabra si excede max_length.
    if len(text) > max_length:
        truncated = text[:max_length].rsplit(" ", 1)[0].strip()
        text = (truncated or text[:max_length]).rstrip(".,;:") + "..."

    # Asegura puntuación final para buena entonación.
    if text[-1] not in ".!?":
        text += "."

    return text


def format_name_list(names: Sequence[str]) -> str:
    """Une nombres en español natural: 'Ana', 'Ana y Luis', 'Ana, Luis y Carla'."""
    items = [n for n in names if n]
    if not items:
        return "amigos"
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} y {items[1]}"
    return ", ".join(items[:-1]) + f" y {items[-1]}"


def _natural_gift_name(gift_name: str, count: int) -> str:
    clean = (gift_name or "un regalo").strip()
    lowered = clean.lower()
    if lowered in GIFT_NAME_MAP:
        singular, plural = GIFT_NAME_MAP[lowered]
        return singular if count <= 1 else plural
    if count <= 1:
        return f"un {clean}"
    return clean


class _ShuffleBag:
    """Evita repetir frases seguidas para sonar más espontáneo."""

    def __init__(self, items: Sequence[str], rng: random.Random) -> None:
        self._source = list(items)
        self._rng = rng
        self._recent: deque[str] = deque(maxlen=max(1, min(4, len(self._source) - 1)))
        self._bag: List[str] = []

    def pick(self) -> str:
        if not self._bag:
            pool = self._source[:]
            self._rng.shuffle(pool)
            # Evita que la primera del nuevo ciclo coincida con la última usada.
            if len(pool) > 1 and pool[0] in self._recent:
                for i in range(1, len(pool)):
                    if pool[i] not in self._recent:
                        pool[0], pool[i] = pool[i], pool[0]
                        break
            self._bag = pool
        choice = self._bag.pop(0)
        self._recent.append(choice)
        return choice


class ExpressionEngine:
    """Construye frases humanas variadas y ajusta velocidad/tono según emoción."""

    def __init__(
        self,
        base_rate: str = "+4%",
        base_pitch: str = "+0Hz",
        humanize_names_enabled: bool = True,
        max_comment_length: int = 220,
        blocked_words: Sequence[str] = (),
        seed: int | None = None,
    ) -> None:
        self._base_rate = parse_percent(base_rate)
        self._base_pitch = parse_hz(base_pitch)
        self._humanize_names_enabled = humanize_names_enabled
        self._max_comment_length = max_comment_length
        self._blocked_words = tuple(blocked_words)
        self._rng = random.Random(seed)

        self._bags: Dict[str, _ShuffleBag] = {
            "join_single": _ShuffleBag(JOIN_SINGLE_TEMPLATES, self._rng),
            "join_returning": _ShuffleBag(JOIN_RETURNING_TEMPLATES, self._rng),
            "join_group": _ShuffleBag(JOIN_GROUP_TEMPLATES, self._rng),
            "join_crowd": _ShuffleBag(JOIN_CROWD_TEMPLATES, self._rng),
            "follow": _ShuffleBag(FOLLOW_TEMPLATES, self._rng),
            "gift_single": _ShuffleBag(GIFT_SINGLE_TEMPLATES, self._rng),
            "gift_multi": _ShuffleBag(GIFT_MULTI_TEMPLATES, self._rng),
            "share": _ShuffleBag(SHARE_TEMPLATES, self._rng),
            "same_user": _ShuffleBag(SAME_USER_FOLLOWUP_TEMPLATES, self._rng),
        }
        for emotion, templates in COMMENT_LEAD_TEMPLATES.items():
            self._bags[f"comment_{emotion}"] = _ShuffleBag(templates, self._rng)

    def format_name(self, raw_name: str) -> str:
        if self._humanize_names_enabled:
            return humanize_name(raw_name, fallback="amigo")
        cleaned = (raw_name or "").strip()
        return cleaned if cleaned else "amigo"

    def _build_line(self, text: str, emotion: str) -> ExpressiveLine:
        style = VOICE_STYLES.get(emotion, VOICE_STYLES["casual"])
        r_jitter = self._rng.randint(-style.rate_jitter, style.rate_jitter)
        p_jitter = self._rng.randint(-style.pitch_jitter, style.pitch_jitter)
        rate = format_percent(self._base_rate + style.rate_delta + r_jitter)
        pitch = format_hz(self._base_pitch + style.pitch_delta + p_jitter)
        return ExpressiveLine(text=text, emotion=emotion, rate=rate, pitch=pitch)

    def build_join(self, raw_names: Sequence[str], returning: bool = False) -> ExpressiveLine:
        names = [self.format_name(n) for n in raw_names]
        if len(names) == 1:
            template_key = "join_returning" if returning else "join_single"
            emotion = "returning" if returning else "warm_welcome"
            text = self._bags[template_key].pick().format(name=names[0])
            return self._build_line(text, emotion)

        if len(names) <= 4:
            text = self._bags["join_group"].pick().format(names=format_name_list(names))
            return self._build_line(text, "warm_welcome")

        featured = format_name_list(names[:3])
        text = self._bags["join_crowd"].pick().format(names=featured)
        return self._build_line(text, "excited")

    def build_comment(
        self,
        raw_name: str,
        raw_comment: str,
        same_user_as_last: bool = False,
    ) -> ExpressiveLine | None:
        cleaned = clean_comment_text(
            raw_comment,
            max_length=self._max_comment_length,
            blocked_words=self._blocked_words,
        )
        if not cleaned:
            return None

        name = self.format_name(raw_name)
        emotion = detect_emotion(raw_comment)

        if same_user_as_last:
            text = self._bags["same_user"].pick().format(name=name, comment=cleaned)
        else:
            bag_key = f"comment_{emotion}"
            if bag_key not in self._bags:
                bag_key = "comment_casual"
            text = self._bags[bag_key].pick().format(name=name, comment=cleaned)

        return self._build_line(text, emotion)

    def build_follow(self, raw_name: str) -> ExpressiveLine:
        name = self.format_name(raw_name)
        text = self._bags["follow"].pick().format(name=name)
        return self._build_line(text, "excited")

    def build_gift(self, raw_name: str, gift_name: str, count: int = 1) -> ExpressiveLine:
        name = self.format_name(raw_name)
        friendly_gift = _natural_gift_name(gift_name, count)
        if count > 1:
            text = self._bags["gift_multi"].pick().format(name=name, gift=friendly_gift, count=count)
        else:
            text = self._bags["gift_single"].pick().format(name=name, gift=friendly_gift)
        return self._build_line(text, "excited")

    def build_share(self, raw_name: str) -> ExpressiveLine:
        name = self.format_name(raw_name)
        text = self._bags["share"].pick().format(name=name)
        return self._build_line(text, "grateful")
