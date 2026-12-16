"""Arma el video final de Cuentas Claras con fundidos suaves entre escenas.

Entradas:
  toma/ana.webm, toma/luis.webm, toma/marcas.json          (celulares, cobro real)
  toma-restaurante/restaurante.webm, .../marcas.json       (panel, cocina y mesero)
  tarjetas/titulo.png, tarjetas/cierre.png
Salida: final/cuentas-claras-demo.mp4
"""
import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).parent
TMP = RAIZ / "tmp"
FINAL = RAIZ / "final"
FUNDIDO = 0.6
FPS = 30
FONDO = "0xF5EFE6"
FUENTE = "Inter SemiBold"


def ff(*args):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *args], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)


def duracion(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return float(r.stdout.strip())


def cargar(carpeta):
    d = json.loads((RAIZ / carpeta / "marcas.json").read_text())
    return d, {x["n"]: x["s"] for x in d["marcas"]}


def ass(notas, dur, salida):
    """notas: [(inicio, texto)] relativas al clip; cada una dura hasta la siguiente."""
    def t(s):
        s = max(0, s)
        return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"
    lineas = []
    for i, (a, txt) in enumerate(notas):
        b = notas[i + 1][0] - 0.15 if i + 1 < len(notas) else dur - 0.2
        if b - a < 0.8:
            continue
        lineas.append(f"Dialogue: 0,{t(a + 0.25)},{t(b)},Nota,,0,0,0,,{{\\fad(250,250)}}{txt}")
    salida.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Nota,{FUENTE},25,&H00FFFFFF,&H00FFFFFF,&H1A0C0D0F,&H1A0C0D0F,0,0,0,0,100,100,0,0,3,14,0,2,120,120,22,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" + "\n".join(lineas) + "\n"
    )


def notas_de(d, a, b, corrimiento=0.0):
    return [(x["s"] - a + corrimiento, x["nota"]) for x in d["marcas"] if x["nota"] and a - 0.01 <= x["s"] < b]


def clip_restaurante(nombre, d, m, a_marca, b_marca):
    a, b = m[a_marca] - 0.3, m[b_marca] - 0.2
    dur = b - a
    sub = TMP / f"{nombre}.ass"
    ass(notas_de(d, a, b), dur, sub)
    ff("-ss", f"{a - m['inicio']:.2f}", "-t", f"{dur:.2f}", "-i", str(RAIZ / "toma-restaurante/restaurante.webm"),
       "-vf", f"fps={FPS},scale=1280:720,format=yuv420p,ass={sub}", "-an", "-c:v", "libx264", "-crf", "18", "-preset", "medium", str(TMP / f"{nombre}.mp4"))
    return TMP / f"{nombre}.mp4"


def clip_celulares(nombre, m, a, b, notas):
    """Ana y Luis lado a lado sobre el fondo del restaurante."""
    dur = b - a
    sub = TMP / f"{nombre}.ass"
    ass(notas, dur, sub)
    alto, borde = 596, 9
    ancho = round(390 * alto / 844)
    xa, xl, y = 640 - ancho - 2 * borde - 26, 640 + 26, 14
    tel = f"fps={FPS},scale={ancho}:{alto},pad={ancho + 2 * borde}:{alto + 2 * borde}:{borde}:{borde}:color=0x1C1917"
    etiqueta = "drawtext=font='Inter Display':fontsize=30:fontcolor=0x2B2622:text='{t}':x={x}:y=300"
    filtro = (
        f"[1:v]{tel}[a];[2:v]{tel}[l];[0:v][a]overlay={xa}:{y}[t1];[t1][l]overlay={xl}:{y}[t2];"
        f"[t2]{etiqueta.format(t='Ana', x=xa - 90)},{etiqueta.format(t='Luis', x=xl + ancho + 2 * borde + 28)},"
        f"format=yuv420p,ass={sub}[v]"
    )
    ff("-f", "lavfi", "-i", f"color=c={FONDO}:s=1280x720:r={FPS}:d={dur:.2f}",
       "-ss", f"{a - m['inicio_ana']:.2f}", "-t", f"{dur:.2f}", "-i", str(RAIZ / "toma/ana.webm"),
       "-ss", f"{a - m['inicio_luis']:.2f}", "-t", f"{dur:.2f}", "-i", str(RAIZ / "toma/luis.webm"),
       "-filter_complex", filtro, "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-t", f"{dur:.2f}", str(TMP / f"{nombre}.mp4"))
    return TMP / f"{nombre}.mp4"


def clip_tarjeta(nombre, png, dur):
    ff("-loop", "1", "-t", f"{dur}", "-i", str(png), "-vf",
       f"scale=2560:1440,zoompan=z='1+0.0005*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur * FPS)}:s=1280x720:fps={FPS},format=yuv420p",
       "-t", f"{dur}", "-c:v", "libx264", "-crf", "18", "-preset", "medium", str(TMP / f"{nombre}.mp4"))
    return TMP / f"{nombre}.mp4"


def unir(clips, salida):
    entradas, partes = [], []
    for c in clips:
        entradas += ["-i", str(c)]
    durs = [duracion(c) for c in clips]
    previo, acumulado = "[0:v]", durs[0]
    for i in range(1, len(clips)):
        partes.append(f"{previo}[{i}:v]xfade=transition=fade:duration={FUNDIDO}:offset={acumulado - FUNDIDO:.3f}[x{i}]")
        previo, acumulado = f"[x{i}]", acumulado + durs[i] - FUNDIDO
    partes.append(f"{previo}fade=t=in:st=0:d=0.6,fade=t=out:st={acumulado - 0.8:.2f}:d=0.8,format=yuv420p[v]")
    ff(*entradas, "-filter_complex", ";".join(partes), "-map", "[v]", "-c:v", "libx264", "-crf", "20", "-preset", "slow",
       "-movflags", "+faststart", "-r", str(FPS), str(salida))
    return acumulado


def main():
    TMP.mkdir(exist_ok=True)
    FINAL.mkdir(exist_ok=True)
    dc, mc = cargar("toma")
    dr, mr = cargar("toma-restaurante")
    pago = mc.get("pago_recibido", mc.get("pago_no_llego"))
    a2, b2 = mc["abre_ana"] - 0.3, mc["ronda_enviada"]
    a4, b4 = mc["pagar"] - 0.3, mc["qr"] + 5
    a5, b5 = pago - 1.2, mc["fin"]
    clips = [
        clip_tarjeta("00-titulo", RAIZ / "tarjetas/titulo.png", 4.5),
        clip_restaurante("01-panel", dr, mr, "panel_marca", "cocina"),
        clip_celulares("02-pedir", mc, a2, b2, notas_de(dc, a2, b2)),
        clip_restaurante("03-cocina", dr, mr, "cocina", "mesero"),
        clip_celulares("04-pagar", mc, a4, b4, notas_de(dc, a4, b4)),
        clip_celulares("05-pagado", mc, a5, b5, [(0.9, "¡Pagado! pey avisa por webhook y la cuenta de la mesa se actualiza sola")] + notas_de(dc, pago + 0.5, b5, pago + 0.5 - a5)),
        clip_restaurante("06-mesero", dr, mr, "mesero", "fin_mesero"),
        clip_tarjeta("07-cierre", RAIZ / "tarjetas/cierre.png", 5.5),
    ]
    total = unir(clips, FINAL / "cuentas-claras-demo.mp4")
    print(f"Listo: final/cuentas-claras-demo.mp4 ({total:.1f} s)")


if __name__ == "__main__":
    main()
