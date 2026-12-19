# Bot de TikTok Live con Voz Humana Expresiva

Aplicación de escritorio instalable para Windows que:
- Se abre como una **app con ventana gráfica moderna** con solo hacer doble clic en su icono (sin consola negra).
- Lee los **comentarios uno a la vez**, sin encimar voces.
- Saluda a **quien va entrando al directo** con frases variadas y naturales (sin repetir siempre la misma).
- Detecta **emociones en los comentarios** (risa, preguntas, tristeza, entusiasmo, cariño) y ajusta dinámicamente la **velocidad** y el **tono** de la voz para sonar como una persona real.
- Recuerda a los usuarios de la sesión (saludo especial si vuelven a entrar, y frases como *"Sigue Maria: ..."* si comentan dos veces seguidas).
- Agrupa entradas si varias personas entran casi al mismo tiempo (*"¡Hola Diego y Camila!"*).
- Reacciona también a **follows**, **regalos** (esperando a que termine el combo) y **compartidos**.
- Limpia nombres estilizados (`𝕸𝖆𝖗𝖎𝖆_1999✨` → `Maria`), abreviaturas (`q`, `xq`, `tmb`, `bn`), enlaces y emojis.

## Instalar la aplicación (Windows)
1. Ejecuta **`installer_output\Instalador_BotDirectoTikTok_v1.0.exe`**.
2. Sigue el asistente (en español, no requiere permisos de administrador).
3. El instalador crea automáticamente el **icono en el escritorio** y en el **Menú Inicio**, y ofrece abrir la app al finalizar.
4. Desde entonces, solo haz doble clic en el icono **Bot Directo TikTok** para abrirla al instante.

La configuración de la app instalada se guarda automáticamente en `%APPDATA%\BotDirectoTikTok\config.json` para que tus ajustes se conserven aunque actualices.

## Uso dentro de la aplicación
- **Usuario de TikTok Live**: escribe tu `@usuario` real.
- **Voz humana en español**: elige una de las voces integradas (predeterminada: `es-MX-DaliaNeural`) o pulsa **Cargar todas** para traer todas las voces en español de `edge-tts`.
- **Controles de voz**: ajusta volumen, velocidad base y tono base en tiempo real.
- **Qué leer**: activa o desactiva saludos de entrada, comentarios, seguidores, regalos y compartidos.
- **Probar demo**: simula un directo completo con entradas, comentarios con emociones, regalo, follow y retorno.
- **Probar voz**: prueba rápida de expresiones.
- **Conectar al directo**: conecta al directo activo de TikTok Live.

## Recompilar el instalador desde el código fuente
Si en algún momento modificas el código, ejecuta **`compilar_instalador.bat`** para regenerar el icono, el ejecutable y el instalador `.exe`.

## Uso opcional por consola
También puedes seguir usando el bot desde terminal:
```powershell
.\.venv\Scripts\python.exe bot.py --demo
.\.venv\Scripts\python.exe bot.py --user @tu_usuario
.\.venv\Scripts\python.exe bot.py --list-voices
```
