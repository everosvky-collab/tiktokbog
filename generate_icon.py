"""Genera un icono moderno multi-resolución para la aplicación y el instalador."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parent / "assets"
ICON_PNG = OUT_DIR / "app_icon.png"
ICON_ICO = OUT_DIR / "app_icon.ico"


def build_icon() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    size = 1024
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Fondo oscuro con esquinas redondeadas.
    pad = 44
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=220,
        fill=(18, 20, 30, 255),
        outline=(42, 48, 70, 255),
        width=18,
    )

    # Acento luminoso sutil estilo directo (cian izquierda, coral derecha).
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([90, 140, 560, 610], fill=(0, 232, 224, 52))
    gd.ellipse([470, 370, 930, 830], fill=(254, 44, 85, 58))
    img = Image.alpha_composite(img, glow)
    draw = ImageDraw.Draw(img)

    # Burbuja de comentario detrás del micrófono (con doble trazo cian/coral).
    bubble_box = [190, 185, 834, 690]
    draw.rounded_rectangle(
        [bubble_box[0] - 12, bubble_box[1] - 8, bubble_box[2] - 12, bubble_box[3] - 8],
        radius=150,
        outline=(0, 232, 224, 210),
        width=26,
    )
    draw.rounded_rectangle(
        [bubble_box[0] + 12, bubble_box[1] + 8, bubble_box[2] + 12, bubble_box[3] + 8],
        radius=150,
        outline=(254, 44, 85, 210),
        width=26,
    )
    draw.rounded_rectangle(
        bubble_box,
        radius=150,
        fill=(26, 30, 44, 255),
        outline=(245, 248, 255, 240),
        width=18,
    )

    # Cola de la burbuja de comentario.
    tail = [(330, 675), (275, 825), (465, 675)]
    draw.polygon(tail, fill=(26, 30, 44, 255))
    draw.line([(330, 680), (275, 825), (465, 680)], fill=(245, 248, 255, 240), width=18, joint="curve")

    # Micrófono central (cápsula blanca con detalle cian).
    draw.rounded_rectangle(
        [436, 268, 588, 494],
        radius=76,
        fill=(248, 250, 255, 255),
    )
    # Ranuras de rejilla del micrófono.
    for y in (322, 362, 402):
        draw.line([(468, y), (556, y)], fill=(30, 36, 52, 180), width=16)

    # Arco y base del micrófono.
    draw.arc([378, 340, 646, 560], start=0, end=180, fill=(0, 232, 224, 255), width=26)
    draw.line([(512, 552), (512, 622)], fill=(248, 250, 255, 255), width=26)
    draw.line([(432, 622), (592, 622)], fill=(254, 44, 85, 255), width=26)

    # Ondas de voz humanas a los lados.
    draw.arc([255, 315, 395, 505], start=125, end=235, fill=(0, 232, 224, 255), width=22)
    draw.arc([629, 315, 769, 505], start=305, end=55, fill=(254, 44, 85, 255), width=22)

    # Guardar PNG y ICO multi-tamaño.
    img.resize((256, 256), Image.Resampling.LANCZOS).save(ICON_PNG, format="PNG")
    img.save(
        ICON_ICO,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    print(f"Iconos generados:\n  - {ICON_PNG}\n  - {ICON_ICO}")


if __name__ == "__main__":
    build_icon()
