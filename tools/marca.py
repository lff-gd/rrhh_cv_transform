"""Genera la marca de Kapito: la foca con gafas en azul hielo.

    python tools/marca.py

- resources/branding/*.svg         originales vectoriales (icono, icono pequeño, foca completa, logotipo)
- resources/branding/kapito.ico    icono del ejecutable (16 a 256 px)
- src/kapito/recursos/*.png        icono y foca que usa la app (no necesita QtSvg)

Para retocar la mascota, cambia los colores o las formas de este fichero y vuelve
a ejecutarlo.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
BRANDING = RAIZ / "resources" / "branding"
RECURSOS = RAIZ / "src" / "kapito" / "recursos"
TAMANOS_ICONO = (16, 20, 24, 32, 40, 48, 64, 128, 256)

TINTA = "#123B4F"      # contornos y texto
HIELO_50 = "#EAF7FC"
HIELO_200 = "#BFE7F6"
HIELO_400 = "#8FD3EE"  # color principal
HIELO_600 = "#4FAED6"


def _franja(cx, cy, r, d1, d2, angulo=35):
    """Franja de reflejo dentro de un círculo, entre las distancias d1 y d2 del centro."""
    import math
    a = math.radians(angulo)
    u = (math.sin(a), -math.cos(a))      # dirección de la franja
    n = (math.cos(a), math.sin(a))       # perpendicular
    puntos = []
    for d, signo in ((d1, 1), (d2, 1), (d2, -1), (d1, -1)):
        h = math.sqrt(max(r * r - d * d, 0)) * 0.97
        puntos.append((cx + n[0] * d + signo * u[0] * h, cy + n[1] * d + signo * u[1] * h))
    return '<polygon fill="#FFFFFF" points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in puntos) + '"/>'


# --------------------------------------------------- foca completa (mascota)
# Estilo redondeado con volumen: luz arriba a la izquierda (degradados radiales),
# sombras de contacto difuminadas, brillos y un contraluz azul hielo a la derecha.
# Qt SVG no admite filtros de desenfoque: las sombras suaves son degradados
# radiales que pasan de semiopacos a transparentes.
PIEL_SOMBRA = "#6A8195"
MANCHA_FOCA = "#6F879A"
CINTA = TINTA
OSCURO = "#0B2533"   # color de todas las sombras
EJE = 300            # eje de simetría de la foca

# Cuerpo: elipse algo más alta que ancha.
CX, CY, RX, RY = 300, 282, 236, 202


def _paradas(paradas) -> str:
    return "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, c, a in
                   ((p + (1,))[:3] for p in paradas))


def _radial(id_: str, paradas, **atributos) -> str:
    extra = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in atributos.items())
    return f'<radialGradient id="{id_}" {extra}>{_paradas(paradas)}</radialGradient>'


def _lineal(id_: str, paradas, **atributos) -> str:
    extra = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in atributos.items())
    return f'<linearGradient id="{id_}" {extra}>{_paradas(paradas)}</linearGradient>'


ESPACIO = {"gradientUnits": "userSpaceOnUse"}


def _defs_foca() -> str:
    u = ESPACIO
    return "<defs>" + "".join([
        _lineal("fondo", [(0, HIELO_200), (1, HIELO_400)], x1=0, y1=0, x2=0, y2=1),
        _lineal("lente", [(0, "#FFFFFF"), (1, "#9ED6EC")], x1=0, y1=0, x2=1, y2=1),
        _radial("piel", [(0, "#C2D1DB"), (0.45, "#98ADBC"), (0.82, "#7A92A5"), (1, "#5F778B")],
                cx=300, cy=282, r=262, fx=205, fy=165, **u),
        _radial("vientre", [(0, "#E6EEF3"), (0.7, "#C3D2DC"), (1, "#AEC0CC")],
                cx=300, cy=372, r=175, fx=282, fy=330, **u),
        _lineal("cola", [(0, "#8EA4B4"), (0.6, "#6F879A"), (1, "#566E82")], x1=520, y1=60, x2=560, y2=330, **u),
        _lineal("brazo_i", [(0, "#B3C4D0"), (0.55, "#90A6B5"), (1, "#6E8699")], x1=90, y1=320, x2=210, y2=470, **u),
        _lineal("brazo_d", [(0, "#A3B6C3"), (0.55, "#8299AA"), (1, "#61798D")], x1=510, y1=320, x2=390, y2=470, **u),
        _radial("mano", [(0, "#DCE5EB"), (0.6, "#B4C5D0"), (1, "#8DA3B3")],
                cx=290, cy=300, r=120, fx=262, fy=270, **u),
        _lineal("dedo_i", [(0, "#D6E1E8"), (1, "#A9BCC8")], x1=0, y1=0, x2=0, y2=1),
        _lineal("dedo_d", [(0, "#C7D5DF"), (1, "#97ACBB")], x1=0, y1=0, x2=0, y2=1),
        _radial("morro", [(0, "#F6F9FB"), (0.7, "#DAE4EB"), (1, "#C2D0DA")],
                cx=300, cy=270, r=78, fx=284, fy=252, **u),
        _radial("nariz", [(0, "#3A6A82"), (0.55, "#173F52"), (1, "#0A2633")],
                cx=300, cy=255, r=26, fx=292, fy=245, **u),
        _lineal("cinta", [(0, "#24576F"), (0.5, TINTA), (1, "#0A2A39")], x1=0, y1=150, x2=0, y2=198, **u),
        _lineal("corbata", [(0, "#7FCDEB"), (1, HIELO_600)], x1=270, y1=380, x2=300, y2=470, **u),
        _lineal("corbata_osc", [(0, "#46A0C8"), (1, "#2E7DA3")], x1=300, y1=380, x2=330, y2=470, **u),
        _lineal("nudo", [(0, "#5DB6DD"), (1, "#2F7FA6")], x1=286, y1=346, x2=314, y2=384, **u),
        _lineal("cuello", [(0, "#FFFFFF"), (1, "#D3DFE7")], x1=0, y1=0, x2=0, y2=1),
        _lineal("hielo", [(0, "#FFFFFF"), (0.6, "#EEF8FC"), (1, "#CDEAF6")], x1=0, y1=458, x2=0, y2=512, **u),
        _radial("sombra", [(0, OSCURO, 0.42), (0.55, OSCURO, 0.26), (1, OSCURO, 0)]),
        _radial("sombra_suave", [(0, OSCURO, 0.22), (1, OSCURO, 0)]),
        _radial("brillo", [(0, "#FFFFFF", 0.62), (0.6, "#FFFFFF", 0.22), (1, "#FFFFFF", 0)]),
    ]) + "</defs>"


def _trazado(inicio, curvas, espejo=False):
    """Path SVG de curvas cúbicas; con espejo=True se refleja respecto al eje."""
    def p(x, y):
        return f"{(2 * EJE - x) if espejo else x:.0f},{y:.0f}"
    partes = [f"M{p(*inicio)}"]
    for c1, c2, fin in curvas:
        partes.append(f"C{p(*c1)} {p(*c2)} {p(*fin)}")
    return " ".join(partes) + " Z"


def _arco(cx, cy, rx, ry, desde, hasta) -> str:
    """Arco de elipse entre dos ángulos (grados, 0 = derecha, sentido horario)."""
    import math
    a, b = math.radians(desde), math.radians(hasta)
    x1, y1 = cx + rx * math.cos(a), cy + ry * math.sin(a)
    x2, y2 = cx + rx * math.cos(b), cy + ry * math.sin(b)
    grande = 1 if (hasta - desde) % 360 > 180 else 0
    return f"M{x1:.1f},{y1:.1f} A{rx},{ry} 0 {grande} 1 {x2:.1f},{y2:.1f}"


# Cola: nace detrás del hombro derecho y sube, con la aleta abierta en V arriba.
COLA = ((455, 330), [
    ((480, 280), (515, 222), (540, 186)),     # borde izquierdo del tallo
    ((520, 150), (498, 100), (496, 50)),      # lóbulo izquierdo hasta la punta
    ((532, 66), (566, 108), (575, 150)),      # vuelta a la muesca
    ((598, 124), (626, 106), (654, 104)),     # lóbulo derecho hasta la punta
    ((642, 138), (614, 178), (588, 198)),     # vuelta al tallo
    ((576, 250), (548, 320), (500, 370)),     # borde derecho del tallo
    ((480, 366), (460, 352), (455, 330)),
])
MORRO_FORMA = ((300, 250), [
    ((280, 235), (234, 239), (234, 273)),
    ((234, 305), (272, 315), (300, 303)),
    ((328, 315), (366, 305), (366, 273)),
    ((366, 239), (320, 235), (300, 250)),
])
NARIZ = ((280, 251), [
    ((280, 236), (320, 236), (320, 251)),
    ((320, 263), (308, 271), (300, 273)),
    ((292, 271), (280, 263), (280, 251)),
])
# Ceja izquierda: más gruesa por dentro, como frunciendo el ceño.
CEJA_IZQ = ((212, 103), [
    ((232, 90), (262, 96), (284, 114)),
    ((289, 119), (285, 128), (276, 126)),
    ((254, 117), (234, 112), (217, 114)),
    ((206, 114), (204, 107), (212, 103)),
])
# Antebrazo izquierdo: el codo apoyado abajo, fuera del cuerpo, y sube en
# diagonal hasta las manos (el derecho es su reflejo).
BRAZO_IZQ = ((238, 294), [
    ((170, 298), (98, 350), (72, 410)),       # borde exterior bajando al codo
    ((58, 446), (80, 476), (114, 474)),       # codo
    ((152, 470), (210, 402), (248, 354)),     # borde interior subiendo a la muñeca
    ((254, 336), (250, 308), (238, 294)),
])
# Sombra del antebrazo (franja bajo el borde interior).
SOMBRA_BRAZO_IZQ = ((114, 474), [
    ((152, 470), (210, 402), (248, 354)),
    ((240, 362), (198, 414), (152, 448)),
    ((134, 461), (121, 468), (114, 474)),
])
# Brillo del antebrazo (franja junto al borde exterior).
BRILLO_BRAZO_IZQ = ((226, 302), [
    ((172, 308), (112, 352), (88, 404)),
    ((100, 372), (150, 330), (226, 302)),
])
# Pulgar izquierdo (delante de los dedos), apuntando hacia arriba.
PULGAR_IZQ = ((276, 352), [
    ((270, 332), (274, 308), (288, 302)),
    ((299, 299), (302, 314), (299, 328)),
    ((297, 340), (294, 350), (290, 356)),
    ((285, 359), (279, 357), (276, 352)),
])
# Palmas (dorsos) bajo los dedos.
MASA_MANOS = ((214, 300), [
    ((214, 282), (240, 276), (300, 276)),
    ((360, 276), (386, 282), (386, 300)),
    ((388, 340), (364, 368), (300, 370)),
    ((236, 368), (212, 340), (214, 300)),
])


def _manos_entrelazadas() -> str:
    """Dedos entrelazados (alternando mano izquierda y derecha) y pulgares delante."""
    dedos_i, dedos_d = [], []
    for i in range(8):
        cx = 230 + i * 20
        extremo = i in (0, 7)
        arriba = 266 + 0.22 * ((cx - EJE) / 10) ** 2 + (6 if extremo else 0)
        giro = (cx - EJE) * 0.1
        ancho = 20 if extremo else 23
        dedo = (f'<g transform="rotate({giro:.1f} {cx:.1f} {arriba + 20:.1f})">'
                f'<rect x="{cx - ancho / 2:.1f}" y="{arriba:.1f}" width="{ancho}" height="38" rx="{ancho / 2:.1f}" '
                f'fill="url(#dedo_{"i" if i % 2 == 0 else "d"})" stroke="#7F97A8" stroke-width="1.8"/>'
                f'<ellipse cx="{cx - 2:.1f}" cy="{arriba + 8:.1f}" rx="5" ry="3" fill="#FFFFFF" opacity="0.4"/>'
                f'</g>')
        (dedos_i if i % 2 == 0 else dedos_d).append(dedo)
    pulgares = "".join(
        f'<path d="{_trazado(*PULGAR_IZQ, espejo=e)}"/>' for e in (False, True))
    unas = "".join(f'<ellipse cx="{x}" cy="310" rx="4.5" ry="4" fill="#FFFFFF" opacity="0.45"/>' for x in (291, 309))
    return f"""
  <ellipse cx="{EJE}" cy="272" rx="82" ry="14" fill="url(#sombra_suave)"/>
  <path d="{_trazado(*MASA_MANOS)}" fill="url(#mano)" stroke="#7F97A8" stroke-width="2.5"/>
  {''.join(dedos_i)}{''.join(dedos_d)}
  <ellipse cx="{EJE}" cy="336" rx="34" ry="26" fill="url(#sombra_suave)"/>
  <g fill="url(#mano)" stroke="#7F97A8" stroke-width="2.2" stroke-linejoin="round">{pulgares}</g>
  {unas}"""


def _manchas_foca() -> str:
    datos = [(150, 190, 15, 10, -20), (206, 118, 10, 7, 15), (410, 132, 13, 9, 20), (470, 236, 10, 7, -10),
             (110, 292, 11, 8, 30), (486, 330, 9, 6, 0), (360, 96, 8, 6, 10), (120, 372, 9, 6, 0)]
    return "".join(f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" transform="rotate({g} {x} {y})"/>'
                   for x, y, rx, ry, g in datos)


def _borde(y: float) -> float:
    """x del borde izquierdo de la cabeza (elipse del cuerpo) a la altura y, un poco hacia dentro."""
    import math
    return CX - RX * math.sqrt(max(0.0, 1 - ((y - CY) / RY) ** 2)) + 3


def _cinta(arriba: float = 166, abajo: float = 196, curva: float = 18) -> str:
    """Cinta de las gafas de buceo, de lado a lado de la cabeza, curvada como ella."""
    izq_a, izq_b = _borde(arriba), _borde(abajo)
    der_a, der_b = 2 * CX - izq_a, 2 * CX - izq_b
    return (f"M{izq_a:.0f},{arriba} C200,{arriba - curva} 400,{arriba - curva} {der_a:.0f},{arriba}"
            f" L{der_b:.0f},{abajo} C400,{abajo - curva} 200,{abajo - curva} {izq_b:.0f},{abajo} Z")


def _gafas_foca(cx1: float, cx2: float, cy: float, r: float, marco: float) -> str:
    """Gafas con reflejo (no se ven los ojos), sombra sobre la cara y brillo en la montura."""
    interior = r - marco / 2
    reflejos = "".join(_franja(cx, cy, interior, -r * 0.42, -r * 0.12) + _franja(cx, cy, interior, r * 0.02, r * 0.14)
                       for cx in (cx1, cx2))
    medio = (cx1 + cx2) / 2
    sombras = "".join(f'<ellipse cx="{cx + 5}" cy="{cy + 10}" rx="{r + 14}" ry="{r + 12}" fill="url(#sombra)"/>'
                      for cx in (cx1, cx2))
    brillos = "".join(f'<path d="{_arco(cx, cy, r, r, 195, 255)}"/>' for cx in (cx1, cx2))
    return f"""
  {sombras}
  <g>
    <circle cx="{cx1}" cy="{cy}" r="{r}" fill="url(#lente)"/>
    <circle cx="{cx2}" cy="{cy}" r="{r}" fill="url(#lente)"/>
    <ellipse cx="{cx1 + 8}" cy="{cy + 18}" rx="{r * 0.62}" ry="{r * 0.4}" fill="#7FB9D2" opacity="0.35"/>
    <ellipse cx="{cx2 + 8}" cy="{cy + 18}" rx="{r * 0.62}" ry="{r * 0.4}" fill="#7FB9D2" opacity="0.35"/>
    <g opacity="0.95">{reflejos}</g>
    <g fill="none" stroke="{TINTA}" stroke-width="{marco}" stroke-linecap="round">
      <circle cx="{cx1}" cy="{cy}" r="{r}"/>
      <circle cx="{cx2}" cy="{cy}" r="{r}"/>
      <path d="M{cx1 + r - 4},{cy - 6} Q{medio},{cy - r * 0.35} {cx2 - r + 4},{cy - 6}"/>
    </g>
    <g fill="none" stroke="#4F87A1" stroke-width="3.5" stroke-linecap="round">{brillos}</g>
  </g>"""


def _foca(cola: bool = True, ancho_hielo: float = 340) -> str:
    """Elementos de la foca (sin <svg>): gafas de buceo, corbata y manos entrelazadas
    tapando la boca. Sin cola y con un témpano más estrecho cabe en el icono."""
    brazos = (f'<path d="{_trazado(*BRAZO_IZQ)}" fill="url(#brazo_i)"/>'
              f'<path d="{_trazado(*BRAZO_IZQ, espejo=True)}" fill="url(#brazo_d)"/>')
    sombras_brazos = "".join(f'<path d="{_trazado(*SOMBRA_BRAZO_IZQ, espejo=e)}"/>' for e in (False, True))
    brillos_brazos = (f'<path d="{_trazado(*BRILLO_BRAZO_IZQ)}" opacity="0.32"/>'
                      f'<path d="{_trazado(*BRILLO_BRAZO_IZQ, espejo=True)}" opacity="0.14"/>')
    cejas_ = "".join(f'<path d="{_trazado(*CEJA_IZQ, espejo=e)}"/>' for e in (False, True))
    bigotes = "".join(f'<circle cx="{x if not e else 2 * EJE - x}" cy="{y}" r="3.6"/>'
                      for x, y in ((252, 262), (262, 276), (248, 284)) for e in (False, True))
    return f"""
  <ellipse cx="{EJE}" cy="491" rx="{ancho_hielo}" ry="30" fill="#A6D6EA"/>
  <ellipse cx="{EJE}" cy="484" rx="{ancho_hielo - 2}" ry="27" fill="url(#hielo)"/>
  <ellipse cx="{EJE - ancho_hielo * 0.68:.0f}" cy="478" rx="{ancho_hielo * 0.14:.0f}" ry="4" fill="#FFFFFF" opacity="0.9"/>
  <ellipse cx="{EJE}" cy="484" rx="262" ry="20" fill="url(#sombra)"/>
  <ellipse cx="96" cy="478" rx="56" ry="10" fill="url(#sombra)"/>
  <ellipse cx="504" cy="478" rx="56" ry="10" fill="url(#sombra)"/>

  {_cola() if cola else ""}

  <ellipse cx="{CX}" cy="{CY}" rx="{RX}" ry="{RY}" fill="url(#piel)"/>
  <path d="{_arco(CX, CY, RX - 7, RY - 7, -48, 38)}" fill="none" stroke="#CDEFFC" stroke-width="6"
        stroke-linecap="round" opacity="0.45"/>
  <ellipse cx="300" cy="380" rx="160" ry="98" fill="url(#vientre)"/>
  <g fill="{MANCHA_FOCA}" opacity="0.55">{_manchas_foca()}</g>
  <ellipse cx="200" cy="150" rx="74" ry="34" transform="rotate(-34 200 150)" fill="url(#brillo)"/>

  <path d="{_cinta()}" transform="translate(0,8)" fill="{OSCURO}" opacity="0.16"/>
  <path d="{_cinta()}" fill="url(#cinta)"/>
  <path d="M{_borde(172) + 8:.0f},172 C200,155 400,155 {2 * CX - _borde(172) - 8:.0f},172" fill="none"
        stroke="#4F87A1" stroke-width="3" stroke-linecap="round" opacity="0.8"/>
  <g transform="translate(3,6)" fill="{OSCURO}" opacity="0.15">{cejas_}</g>
  <g fill="{TINTA}">{cejas_}</g>
  {_gafas_foca(245, 355, 184, 50, 13)}

  <path d="{_trazado(*MORRO_FORMA)}" transform="translate(2,6)" fill="{OSCURO}" opacity="0.12"/>
  <path d="{_trazado(*MORRO_FORMA)}" fill="url(#morro)"/>
  <g fill="{MANCHA_FOCA}" opacity="0.8">{bigotes}</g>
  <path d="{_trazado(*NARIZ)}" fill="url(#nariz)"/>
  <ellipse cx="291" cy="245" rx="7" ry="3.6" fill="#FFFFFF" opacity="0.8"/>

  <g stroke-linejoin="round">
    <path d="M284,352 L248,342 L265,384 Z" fill="url(#cuello)" stroke="#C9D7E0" stroke-width="2"/>
    <path d="M316,352 L352,342 L335,384 Z" fill="url(#cuello)" stroke="#C9D7E0" stroke-width="2"/>
    <path d="M290,378 L310,378 L331,446 L300,474 L269,446 Z" fill="url(#corbata)"/>
    <path d="M300,378 L310,378 L331,446 L300,474 Z" fill="url(#corbata_osc)"/>
    <path d="M294,392 L299,392 L288,446 L283,442 Z" fill="#FFFFFF" opacity="0.3"/>
    <path d="M280,350 C288,343 312,343 320,350 L311,381 C305,386 295,386 289,381 Z" fill="url(#nudo)"/>
    <path d="M286,352 C292,348 302,348 306,351 L300,362 Z" fill="#FFFFFF" opacity="0.3"/>
  </g>
  <ellipse cx="{EJE}" cy="366" rx="118" ry="30" fill="url(#sombra)"/>

  {brazos}
  <g fill="{OSCURO}" opacity="0.22">{sombras_brazos}</g>
  <g fill="#FFFFFF">{brillos_brazos}</g>
  {_manos_entrelazadas()}"""


def _cola() -> str:
    return f"""
  <path d="{_trazado(*COLA)}" fill="url(#cola)"/>
  <g fill="none" stroke="#A7BBC8" stroke-width="5" stroke-linecap="round" opacity="0.55">
    <path d="M548,170 Q530,128 514,84"/><path d="M590,174 Q614,146 638,124"/>
  </g>
  <path d="M500,66 C512,90 522,118 532,150" fill="none" stroke="#FFFFFF" stroke-width="4"
        stroke-linecap="round" opacity="0.35"/>
  <ellipse cx="528" cy="262" rx="34" ry="70" fill="url(#sombra)"/>"""


def foca_analizando() -> str:
    """La mascota completa (pantalla «Acerca de»), con el lienzo centrado en su eje."""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="-80 20 760 510">{_defs_foca()}{_foca()}
</svg>
"""


# Placa del icono: la foca sin cola, centrada y ampliada.
ESCALA_ICONO = 0.86
# Hasta este tamaño (px) se usa la cara simplificada: el cuerpo entero no se lee.
ICONO_PEQUENO = 24


def _placa(contorno: float = 18) -> str:
    return f"""
  <rect x="16" y="16" width="480" height="480" rx="110" fill="url(#fondo)"/>
  <rect x="16" y="16" width="480" height="480" rx="110" fill="none" stroke="{TINTA}" stroke-width="{contorno}"/>
  <rect x="34" y="30" width="444" height="200" rx="96" fill="#FFFFFF" opacity="0.18"/>"""


def _placa_icono() -> str:
    dx = 256 - EJE * ESCALA_ICONO
    dy = 62 - 80 * ESCALA_ICONO
    return (_placa() + f'<g transform="translate({dx:.1f},{dy:.1f}) scale({ESCALA_ICONO})">'
            f'{_foca(cola=False, ancho_hielo=250)}</g>')


def _placa_pequena() -> str:
    """Solo la cabeza: cinta, gafas gruesas, cejas y nariz, para 16-24 px."""
    s = 0.95
    cejas_ = "".join(f'<path d="{_trazado(*CEJA_IZQ, espejo=e)}"/>' for e in (False, True))
    return _placa(28) + f"""
  <g transform="translate({256 - EJE * s:.1f},{270 - CY * s:.1f}) scale({s})">
    <ellipse cx="{CX}" cy="{CY}" rx="{RX}" ry="{RY}" fill="url(#piel)"/>
    <path d="{_cinta(160, 204, 18)}" fill="url(#cinta)"/>
    <g fill="{TINTA}" transform="translate(0,-6)">{cejas_}</g>
    {_gafas_foca(240, 360, 184, 58, 22)}
    <path d="{_trazado(*MORRO_FORMA)}" transform="translate(0,14)" fill="url(#morro)"/>
    <path d="{_trazado(*NARIZ)}" transform="translate(300,268) scale(1.5) translate(-300,-254)" fill="{TINTA}"/>
  </g>"""


def icono(pequeno: bool = False) -> str:
    placa = _placa_pequena() if pequeno else _placa_icono()
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">{_defs_foca()}{placa}\n</svg>\n'


def logotipo():
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 300">{_defs_foca()}
  <g transform="translate(20,22) scale(0.502)">{_placa_icono()}</g>
  <text x="300" y="196" font-family="Segoe UI Black, Arial Black, sans-serif" font-weight="900"
        font-style="italic" font-size="168" fill="{TINTA}" letter-spacing="-4">Kapito</text>
  <text x="306" y="250" font-family="Segoe UI, Arial, sans-serif" font-weight="600" font-size="34"
        fill="{HIELO_600}" letter-spacing="2">LEE CVs · PARA HI IBERIA</text>
</svg>
"""


def _png(svg: str, ancho: int) -> bytes:
    """Rasteriza un SVG (texto) a PNG con fondo transparente."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    render = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    caja = render.viewBoxF()
    alto = round(ancho * caja.height() / caja.width())
    imagen = QImage(ancho, alto, QImage.Format.Format_ARGB32_Premultiplied)
    imagen.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    render.render(pintor, QRectF(0, 0, ancho, alto))
    pintor.end()
    datos = QByteArray()
    buffer = QBuffer(datos)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    imagen.save(buffer, "PNG")
    return bytes(datos)


def escribir_ico(imagenes: list[tuple[int, bytes]], ruta: Path) -> None:
    """Fichero .ico con varias resoluciones (entradas PNG, válidas desde Windows Vista)."""
    cabecera = struct.pack("<HHH", 0, 1, len(imagenes))
    posicion = len(cabecera) + 16 * len(imagenes)
    entradas, datos = b"", b""
    for tam, png in imagenes:
        lado = 0 if tam >= 256 else tam     # 0 significa 256 en el formato ICO
        entradas += struct.pack("<BBBBHHII", lado, lado, 0, 0, 1, 32, len(png), posicion + len(datos))
        datos += png
    ruta.write_bytes(cabecera + entradas + datos)


def main() -> int:
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 (necesaria para pintar)
    BRANDING.mkdir(parents=True, exist_ok=True)
    RECURSOS.mkdir(parents=True, exist_ok=True)
    svg_icono, svg_foca = icono(), foca_analizando()
    (BRANDING / "kapito_icono.svg").write_text(svg_icono, encoding="utf-8")
    (BRANDING / "kapito_foca.svg").write_text(svg_foca, encoding="utf-8")
    (BRANDING / "kapito_logotipo.svg").write_text(logotipo(), encoding="utf-8")

    svg_pequeno = icono(pequeno=True)
    (BRANDING / "kapito_icono_pequeno.svg").write_text(svg_pequeno, encoding="utf-8")
    imagenes = [(tam, _png(svg_pequeno if tam <= ICONO_PEQUENO else svg_icono, tam)) for tam in TAMANOS_ICONO]
    escribir_ico(imagenes, BRANDING / "kapito.ico")
    for tam, png in imagenes:
        (RECURSOS / f"kapito_{tam}.png").write_bytes(png)
    (RECURSOS / "kapito_foca.png").write_bytes(_png(svg_foca, 360))
    print(f"Marca generada en {BRANDING.relative_to(RAIZ)} y {RECURSOS.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
