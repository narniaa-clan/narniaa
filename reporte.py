"""Genera el reporte HTML del registro de ataques.

Una pestaña por tipo (Guerras, Liga de Guerras y Capital) y otra, Faltas, que cuenta
cuántas veces no atacó cada jugador.
"""
import html
from collections import defaultdict
from datetime import datetime, timezone

DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


# ----------------------------------------------------------------------------
# Formato
# ----------------------------------------------------------------------------

def e(x):
    return html.escape("" if x is None else str(x))


def num(x, dec=0):
    if x is None:
        return "–"
    texto = f"{x:,.{dec}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(x, dec=0):
    return "–" if x is None else num(x, dec) + "%"


def a_fecha(valor):
    if not valor:
        return None
    try:
        return datetime.strptime(valor, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=timezone.utc).astimezone()
    except ValueError:
        return None


def dia(valor, hora=False):
    d = a_fecha(valor)
    if not d:
        return ""
    texto = f"{DIAS[d.weekday()]} {d:%d/%m}"
    return texto + f" {d:%H:%M}" if hora else texto


def ya_paso(valor):
    d = a_fecha(valor)
    return bool(d and d < datetime.now().astimezone())


def nombre_temporada(t):
    try:
        anio, mes = t.split("-")
        return f"{MESES[int(mes) - 1].capitalize()} {anio}"
    except (AttributeError, ValueError, IndexError):
        return t or "Sin temporada"


def estrellas(n, total=3):
    n = n or 0
    return f'<span class="est" title="{n} estrella(s)">' + "<b>★</b>" * n + "<i>★</i>" * (total - n) + "</span>"


def th(nivel):
    return f'<span class="th">TH{nivel}</span>' if nivel else ""


def chips(items, clase=""):
    return '<div class="chips">' + "".join(f'<span class="chip {clase}">{i}</span>' for i in items) + "</div>"


def barra(valor, maximo, clase=""):
    ancho = 0 if not maximo else max(2, round(100 * (valor or 0) / maximo))
    return f'<span class="barra {clase}"><i style="width:{ancho}%"></i></span>'


def vacio(texto):
    return f'<div class="vacio">{texto}</div>'


# ----------------------------------------------------------------------------
# Guerras (normales y de liga)
# ----------------------------------------------------------------------------

def estado_guerra(g):
    """Devuelve (texto, clase css) del estado o resultado de la guerra."""
    if g["estado"] == "preparation" and not ya_paso(g["inicio"]):
        return "Preparación", "prep"
    if g["estado"] in ("preparation", "inWar") and not ya_paso(g["fin"]):
        return "En curso", "curso"
    a = (g["estrellas"] or 0, g["destruccion"] or 0)
    b = (g["estrellas_rival"] or 0, g["destruccion_rival"] or 0)
    parcial = g["estado"] != "warEnded"
    if a > b:
        texto, clase = "Victoria", "gana"
    elif a < b:
        texto, clase = "Derrota", "pierde"
    else:
        texto, clase = "Empate", "empate"
    return (texto + " (datos parciales)" if parcial else texto), clase


def terminada(g):
    return g["estado"] == "warEnded" or ya_paso(g["fin"])


def celda_ataque(a):
    return (f'<div class="atq">{estrellas(a["estrellas"])}<span class="pc">{pct(a["destruccion"])}</span>'
            f'<div class="contra">a {e(a["defensor_pos"])}. {e(a["defensor_nombre"])} {th(a["defensor_th"])}</div></div>')


def tarjeta_guerra(db, g, nombre_clan, etiqueta, abierta):
    texto, clase = estado_guerra(g)
    apm = g["ataques_por_miembro"] or 1
    miembros = db.execute("SELECT * FROM miembros_guerra WHERE guerra_id = ? ORDER BY posicion", (g["id"],)).fetchall()
    ataques = db.execute("SELECT * FROM ataques_guerra WHERE guerra_id = ? ORDER BY orden", (g["id"],)).fetchall()
    nuestros = defaultdict(list)
    for a in ataques:
        if a["lado"] == "ataque":
            nuestros[a["atacante_tag"]].append(a)
    defensas = [a for a in ataques if a["lado"] == "defensa"]
    fin = terminada(g)
    en_prep = clase == "prep"

    if en_prep:
        cuando = f"Empieza {dia(g['inicio'], True)}"
    elif fin:
        cuando = f"Terminó {dia(g['fin'], True)}"
    else:
        cuando = f"Termina {dia(g['fin'], True)}"

    partes = [f"""<details class="tarjeta"{' open' if abierta else ''}>
<summary>
  <div class="cab-arriba"><span class="badge {clase}">{texto}</span><span class="etq">{e(etiqueta)}</span>
    <span class="tenue">{e(dia(g['inicio']))}</span></div>
  <div class="marcador">
    <div class="eq nos"><span class="nom">{e(nombre_clan)}</span>
      <span class="pts">{g['estrellas'] or 0}<small>★</small></span><span class="dest">{pct(g['destruccion'], 1)}</span></div>
    <span class="vs">vs</span>
    <div class="eq"><span class="nom">{e(g['rival_nombre'])}</span>
      <span class="pts">{g['estrellas_rival'] or 0}<small>★</small></span><span class="dest">{pct(g['destruccion_rival'], 1)}</span></div>
  </div>
</summary>
<div class="cuerpo">"""]

    usados = sum(m["ataques"] for m in miembros)
    posibles = apm * len(miembros)
    partes.append(f'<p class="info">{g["tamano"]} contra {g["tamano"]} · {apm} ataque{"s" if apm > 1 else ""} por jugador · {cuando}</p>')
    if not en_prep:
        partes.append(f'<div class="progreso"><span>Ataques usados: <b>{usados} de {posibles}</b></span>{barra(usados, posibles)}</div>')

    faltan = [m for m in miembros if m["ataques"] < apm]
    if faltan and not en_prep:
        titulo = "No atacaron" if fin else "Les falta atacar"
        partes.append(f'<h4 class="{"rojo" if fin else ""}">{titulo} ({len(faltan)})</h4>')
        partes.append(chips([f'{m["posicion"]}. {e(m["nombre"])}' + (f' <small>{m["ataques"]}/{apm}</small>' if apm > 1 else "")
                             for m in faltan], "rojo" if fin else "amarillo"))

    if miembros and not en_prep:
        cab = "".join(f"<th>Ataque {i + 1}</th>" if apm > 1 else "<th>Ataque</th>" for i in range(apm))
        filas = []
        for m in miembros:
            sus = nuestros.get(m["tag"], [])[:apm]
            celdas = [celda_ataque(a) for a in sus]
            vacia = '<span class="no-atq">No atacó</span>' if fin else '<span class="pend">Pendiente</span>'
            celdas += [vacia] * (apm - len(sus))
            total = sum(a["estrellas"] for a in sus)
            filas.append(f'<tr><td class="n tenue">{m["posicion"]}</td><td><b>{e(m["nombre"])}</b> {th(m["ayuntamiento"])}</td>'
                         + "".join(f"<td>{c}</td>" for c in celdas) + f'<td class="n"><b>{total}</b>★</td></tr>')
        partes.append('<h4>Ataques de cada jugador</h4><div class="scroll"><table class="atqs"><thead><tr>'
                      f'<th class="n">#</th><th>Jugador</th>{cab}<th class="n">Total</th></tr></thead><tbody>'
                      + "".join(filas) + "</tbody></table></div>")
    elif en_prep:
        partes.append(vacio("La guerra todavía no empezó. Los ataques aparecen acá apenas empiece."))

    if defensas:
        filas = "".join(
            f'<tr><td>{e(a["atacante_pos"])}. {e(a["atacante_nombre"])} {th(a["atacante_th"])}</td>'
            f'<td>{e(a["defensor_pos"])}. {e(a["defensor_nombre"])} {th(a["defensor_th"])}</td>'
            f'<td>{estrellas(a["estrellas"])}</td><td class="n">{pct(a["destruccion"])}</td></tr>' for a in defensas)
        partes.append(f'<details class="interno"><summary>Cómo nos atacó el rival ({len(defensas)} ataques)</summary>'
                      '<div class="scroll"><table><thead><tr><th>Atacante rival</th><th>Nuestro jugador</th>'
                      f'<th>Estrellas</th><th class="n">%</th></tr></thead><tbody>{filas}</tbody></table></div></details>')
    partes.append("</div></details>")
    return "".join(partes)


def ranking_guerras(db, guerras, nombres):
    ids = [g["id"] for g in guerras if g["estado"] != "preparation" or ya_paso(g["inicio"])]
    if not ids:
        return ""
    marcas = ",".join("?" * len(ids))
    fin = {g["id"]: terminada(g) for g in guerras}
    apm = {g["id"]: g["ataques_por_miembro"] or 1 for g in guerras}
    jugadores = {}
    for m in db.execute(f"SELECT * FROM miembros_guerra WHERE guerra_id IN ({marcas})", ids):
        j = jugadores.setdefault(m["tag"], {"nombre": m["nombre"], "guerras": 0, "hechos": 0, "posibles": 0,
                                            "estrellas": 0, "triples": 0, "dest": 0.0})
        j["guerras"] += 1
        j["hechos"] += m["ataques"]
        j["posibles"] += apm[m["guerra_id"]] if fin[m["guerra_id"]] else m["ataques"]
    for a in db.execute(f"SELECT * FROM ataques_guerra WHERE lado = 'ataque' AND guerra_id IN ({marcas})", ids):
        j = jugadores.get(a["atacante_tag"])
        if j:
            j["estrellas"] += a["estrellas"]
            j["triples"] += a["estrellas"] == 3
            j["dest"] += a["destruccion"] or 0
    if not jugadores:
        return ""
    orden = sorted(jugadores.items(), key=lambda kv: (-kv[1]["estrellas"], -kv[1]["triples"], kv[1]["nombre"] or ""))
    filas = []
    for pos, (tag, j) in enumerate(orden, 1):
        prom = j["estrellas"] / j["hechos"] if j["hechos"] else None
        dest = j["dest"] / j["hechos"] if j["hechos"] else None
        falto = j["posibles"] - j["hechos"]
        nombre = e(nombres.get(tag) or j["nombre"])
        if tag not in nombres:
            nombre += ' <span class="tenue">(ya no está)</span>'
        filas.append(f'<tr><td class="n tenue">{pos}</td><td><b>{nombre}</b></td><td class="n">{j["guerras"]}</td>'
                     f'<td class="n">{j["hechos"]} de {j["posibles"]}'
                     + (f' <span class="rojo">({falto} sin usar)</span>' if falto else "") + "</td>"
                     f'<td class="n"><b>{j["estrellas"]}</b>★</td><td class="n">{j["triples"]}</td>'
                     f'<td class="n">{num(prom, 1) if prom is not None else "–"}</td><td class="n">{pct(dest)}</td></tr>')
    return ('<div class="scroll"><table class="rank"><thead><tr><th class="n">#</th><th>Jugador</th>'
            '<th class="n">Guerras</th><th class="n">Ataques usados</th><th class="n">Estrellas</th>'
            '<th class="n" title="Ataques de 3 estrellas">Triples</th><th class="n">Estrellas por ataque</th>'
            '<th class="n">Destrucción media</th></tr></thead><tbody>' + "".join(filas) + "</tbody></table></div>")


def balance(guerras):
    g = p = em = 0
    for x in guerras:
        if not terminada(x):
            continue
        texto, clase = estado_guerra(x)
        g += clase == "gana"
        p += clase == "pierde"
        em += clase == "empate"
    return g, p, em


def resumen_balance(guerras):
    g, p, em = balance(guerras)
    estrellas_tot = sum(x["estrellas"] or 0 for x in guerras)
    return (f'<div class="kpis"><div class="kpi"><span>Ganadas</span><b class="verde">{g}</b></div>'
            f'<div class="kpi"><span>Perdidas</span><b class="rojo">{p}</b></div>'
            f'<div class="kpi"><span>Empatadas</span><b>{em}</b></div>'
            f'<div class="kpi"><span>Estrellas del clan</span><b>{estrellas_tot}</b></div></div>')


def panel_guerras(db, nombre_clan, nombres):
    guerras = db.execute("SELECT * FROM guerras WHERE tipo = 'normal' ORDER BY inicio_preparacion DESC").fetchall()
    if not guerras:
        return vacio("Todavía no hay guerras registradas. Se guardan solas a medida que el clan juega.")
    actual, anteriores = guerras[0], guerras[1:]
    partes = [f'<h2>{"Guerra actual" if not terminada(actual) else "Última guerra"}</h2>',
              tarjeta_guerra(db, actual, nombre_clan, "Guerra", True)]
    if anteriores:
        partes.append(f"<h2>Guerras anteriores</h2>")
        partes += [tarjeta_guerra(db, g, nombre_clan, "Guerra", False) for g in anteriores]
    partes.append("<h2>Balance</h2>" + resumen_balance(guerras))
    rank = ranking_guerras(db, guerras, nombres)
    if rank:
        partes.append('<h2>Ranking de jugadores</h2><p class="ayuda">Suma de todas las guerras registradas. '
                      '«Sin usar» son ataques que no se hicieron en guerras ya terminadas.</p>' + rank)
    return "".join(partes)


def panel_liga(db, nombre_clan, nombres):
    guerras = db.execute("SELECT * FROM guerras WHERE tipo = 'liga' ORDER BY temporada_cwl DESC, inicio_preparacion").fetchall()
    if not guerras:
        return vacio("Todavía no hay guerras de liga registradas. La Liga de Guerras de Clanes empieza los primeros "
                     "días de cada mes; si el clan se anota, se registra sola.")
    por_temporada = defaultdict(list)
    for g in guerras:
        por_temporada[g["temporada_cwl"]].append(g)
    partes = []
    for i, (temporada, lista) in enumerate(por_temporada.items()):
        partes.append(f'<h2>Liga de {e(nombre_temporada(temporada))}</h2>')
        partes.append(resumen_balance(lista))
        en_curso = [k for k, g in enumerate(lista) if not terminada(g)]
        abrir = en_curso[0] if en_curso else len(lista) - 1
        for k, g in enumerate(lista):
            partes.append(tarjeta_guerra(db, g, nombre_clan, f"Día {k + 1}", i == 0 and k == abrir))
        rank = ranking_guerras(db, lista, nombres)
        if rank:
            partes.append(f'<h3>Ranking de la liga de {e(nombre_temporada(temporada))}</h3>' + rank)
    return "".join(partes)


# ----------------------------------------------------------------------------
# Capital
# ----------------------------------------------------------------------------

def detalle_capital(db, t, nombres):
    jugadores = db.execute("SELECT * FROM ataques_capital WHERE inicio = ? ORDER BY oro DESC", (t["inicio"],)).fetchall()
    if not jugadores:
        return vacio("El juego solo da el detalle por jugador del fin de semana más reciente, y este no se alcanzó "
                     "a guardar. Desde ahora se guarda cada uno.")
    maximo = max(j["oro"] or 0 for j in jugadores)
    filas = "".join(
        f'<tr><td class="n tenue">{k}</td><td><b>{e(nombres.get(j["tag"]) or j["nombre"])}</b></td>'
        f'<td class="n">{j["ataques"]} de {(j["limite"] or 0) + (j["bonus"] or 0)}</td>'
        f'<td><div class="oro-celda">{barra(j["oro"], maximo, "oro")}<span class="n">{num(j["oro"])}</span></div></td></tr>'
        for k, j in enumerate(jugadores, 1))
    partes = ['<div class="scroll"><table class="rank"><thead><tr><th class="n">#</th><th>Jugador</th>'
              '<th class="n">Ataques</th><th>Oro saqueado</th></tr></thead><tbody>' + filas + "</tbody></table></div>"]
    no = db.execute("""SELECT nombre FROM miembros_en_incursion
                       WHERE inicio = ? AND tag NOT IN (SELECT tag FROM ataques_capital WHERE inicio = ?)
                       ORDER BY nombre COLLATE NOCASE""", (t["inicio"], t["inicio"])).fetchall()
    foto = db.execute("SELECT 1 FROM miembros_en_incursion WHERE inicio = ? LIMIT 1", (t["inicio"],)).fetchone()
    en_curso = t["estado"] == "ongoing"
    if no:
        partes.insert(0, f'<h4 class="{"" if en_curso else "rojo"}">{"Todavía no atacaron" if en_curso else "No atacaron"} ({len(no)})</h4>'
                      + chips([e(n["nombre"]) for n in no], "amarillo" if en_curso else "rojo"))
    elif not foto:
        partes.insert(0, '<p class="ayuda">Quién no atacó se sabe solo de los fines de semana en que el programa '
                         'estuvo corriendo mientras duraban.</p>')
    return "".join(partes)


def panel_capital(db, nombres):
    temporadas = db.execute("SELECT * FROM incursiones ORDER BY inicio DESC").fetchall()
    if not temporadas:
        return vacio("Todavía no hay incursiones registradas.")
    t = temporadas[0]
    en_curso = t["estado"] == "ongoing"
    partes = [f'<h2>{"Fin de semana en curso" if en_curso else "Último fin de semana"}</h2>',
              f'<p class="info">{e(dia(t["inicio"]))} al {e(dia(t["fin"]))}'
              + (f' · termina {e(dia(t["fin"], True))}' if en_curso else "") + "</p>",
              f'<div class="kpis"><div class="kpi"><span>Oro saqueado</span><b>{num(t["oro_total"])}</b></div>'
              f'<div class="kpi"><span>Ataques</span><b>{num(t["ataques_totales"])}</b></div>'
              f'<div class="kpi"><span>Incursiones completadas</span><b>{num(t["incursiones_completadas"])}</b></div>'
              f'<div class="kpi"><span>Distritos destruidos</span><b>{num(t["distritos_destruidos"])}</b></div>'
              f'<div class="kpi"><span>Medallas</span><b>{num((t["medallas_ataque"] or 0) + (t["medallas_defensa"] or 0))}</b></div></div>',
              '<div class="tarjeta plana">' + detalle_capital(db, t, nombres) + "</div>"]

    if len(temporadas) > 1:
        maximo = max(x["oro_total"] or 0 for x in temporadas)
        filas = "".join(
            f'<tr><td>{e(dia(x["inicio"]))} al {e(dia(x["fin"]))}</td>'
            f'<td><div class="oro-celda">{barra(x["oro_total"], maximo, "oro")}<span class="n">{num(x["oro_total"])}</span></div></td>'
            f'<td class="n">{num(x["ataques_totales"])}</td><td class="n">{num(x["incursiones_completadas"])}</td>'
            f'<td class="n">{num(x["distritos_destruidos"])}</td>'
            f'<td class="n">{num((x["medallas_ataque"] or 0) + (x["medallas_defensa"] or 0))}</td></tr>' for x in temporadas)
        partes.append('<h2>Historial de fines de semana</h2><div class="scroll"><table><thead><tr><th>Fin de semana</th>'
                      '<th>Oro saqueado</th><th class="n">Ataques</th><th class="n">Incursiones</th>'
                      '<th class="n">Distritos</th><th class="n">Medallas</th></tr></thead><tbody>' + filas + "</tbody></table></div>")
        con_detalle = [x for x in temporadas[1:]
                       if db.execute("SELECT 1 FROM ataques_capital WHERE inicio = ? LIMIT 1", (x["inicio"],)).fetchone()]
        for x in con_detalle:
            partes.append(f'<details class="tarjeta"><summary><div class="cab-arriba"><span class="etq">Capital</span>'
                          f'<b>{e(dia(x["inicio"]))} al {e(dia(x["fin"]))}</b>'
                          f'<span class="tenue">{num(x["oro_total"])} de oro</span></div></summary>'
                          f'<div class="cuerpo">{detalle_capital(db, x, nombres)}</div></details>')

    fines = db.execute("SELECT COUNT(DISTINCT inicio) FROM ataques_capital").fetchone()[0]
    if fines > 1:
        filas = db.execute("""SELECT tag, nombre, COUNT(*) AS fines, SUM(ataques) AS ataques, SUM(oro) AS oro
                              FROM ataques_capital GROUP BY tag ORDER BY oro DESC""").fetchall()
        cuerpo = "".join(
            f'<tr><td class="n tenue">{k}</td><td><b>{e(nombres.get(r["tag"]) or r["nombre"])}</b>'
            + ("" if r["tag"] in nombres else ' <span class="tenue">(ya no está)</span>') + "</td>"
            f'<td class="n">{r["fines"]}</td><td class="n">{r["ataques"]}</td><td class="n"><b>{num(r["oro"])}</b></td>'
            f'<td class="n">{num(r["oro"] / r["ataques"]) if r["ataques"] else "–"}</td></tr>'
            for k, r in enumerate(filas, 1))
        partes.append(f'<h2>Ranking de jugadores</h2><p class="ayuda">Suma de los {fines} fines de semana con detalle guardado.</p>'
                      '<div class="scroll"><table class="rank"><thead><tr><th class="n">#</th><th>Jugador</th>'
                      '<th class="n">Fines de semana</th><th class="n">Ataques</th><th class="n">Oro total</th>'
                      '<th class="n">Oro por ataque</th></tr></thead><tbody>' + cuerpo + "</tbody></table></div>")
    return "".join(partes)


# ----------------------------------------------------------------------------
# Faltas: quién no atacó y cuántas veces
# ----------------------------------------------------------------------------

MARCAS = {"si": ("✓", "atacó"), "medio": ("½", "no usó todos sus ataques"), "no": ("✕", "no atacó")}


def asistencia(ataques, disponibles):
    if not ataques:
        return "no"
    return "medio" if ataques < (disponibles or 0) else "si"


def reunir_faltas(db):
    """Asistencia de cada jugador a cada guerra, día de liga y fin de semana de capital.

    Solo cuenta lo que se conoce completo: guerras cuyo final se registró, y fines de semana
    terminados en los que se guardó la lista de miembros. Así nadie suma una falta por datos
    que no se llegaron a ver. Devuelve (jugadores, eventos contados por tipo, guerras omitidas).
    """
    jugadores, contados, omitidas = {}, {"normal": 0, "liga": 0, "capital": 0}, 0

    def anotar(tag, nombre, tipo, estado, detalle):
        j = jugadores.setdefault(tag, {"nombre": nombre, "normal": [], "liga": [], "capital": []})
        j["nombre"] = nombre or j["nombre"]
        j[tipo].append((estado, detalle))

    for g in db.execute("SELECT * FROM guerras ORDER BY inicio").fetchall():
        if g["estado"] != "warEnded":
            omitidas += ya_paso(g["fin"])
            continue
        contados[g["tipo"]] += 1
        apm = g["ataques_por_miembro"] or 1
        for m in db.execute("SELECT * FROM miembros_guerra WHERE guerra_id = ?", (g["id"],)):
            anotar(m["tag"], m["nombre"], g["tipo"], asistencia(m["ataques"], apm),
                   f'{dia(g["inicio"])} vs {g["rival_nombre"]}: {m["ataques"]} de {apm}')

    for t in db.execute("SELECT * FROM incursiones WHERE estado = 'ended' ORDER BY inicio").fetchall():
        miembros = {m["tag"]: m["nombre"] for m in
                    db.execute("SELECT * FROM miembros_en_incursion WHERE inicio = ?", (t["inicio"],))}
        atacaron = {a["tag"]: a for a in db.execute("SELECT * FROM ataques_capital WHERE inicio = ?", (t["inicio"],))}
        if not miembros or not atacaron:
            continue
        contados["capital"] += 1
        for tag in miembros.keys() | atacaron.keys():
            a = atacaron.get(tag)
            hechos = a["ataques"] if a else 0
            limite = (a["limite"] or 0) + (a["bonus"] or 0) if a else 0
            anotar(tag, a["nombre"] if a else miembros[tag], "capital", asistencia(hechos, limite),
                   f'{dia(t["inicio"])}: ' + (f"{hechos} de {limite}" if a else "no atacó"))
    return jugadores, contados, omitidas


def total_faltas(j):
    return sum(estado == "no" for tipo in ("normal", "liga", "capital") for estado, _ in j[tipo])


def celda_faltas(eventos):
    if not eventos:
        return '<span class="tenue">–</span>'
    faltas = sum(estado == "no" for estado, _ in eventos)
    puntos = "".join(f'<i class="marca {estado}" title="{e(detalle)}">{MARCAS[estado][0]}</i>'
                     for estado, detalle in eventos[-10:])
    return (f'<div><b class="{"rojo" if faltas else "verde"}">{faltas}</b> de {len(eventos)}</div>'
            f'<div class="marcas">{puntos}</div>')


def tabla_faltas(lista, tipos):
    titulos = {"normal": "Guerras", "liga": "Liga", "capital": "Capital"}
    filas = "".join(
        f'<tr><td><b>{e(nombre)}</b></td>' + "".join(f"<td>{celda_faltas(j[t])}</td>" for t in tipos)
        + f'<td class="n"><b class="total-faltas {"rojo" if total_faltas(j) else "verde"}">{total_faltas(j)}</b></td></tr>'
        for nombre, j in lista)
    return ('<div class="scroll"><table class="rank"><thead><tr><th>Jugador</th>'
            + "".join(f"<th>{titulos[t]}</th>" for t in tipos)
            + f'<th class="n">Total</th></tr></thead><tbody>{filas}</tbody></table></div>')


def panel_faltas(db, nombres):
    jugadores, contados, omitidas = reunir_faltas(db)
    if not jugadores:
        return vacio("Todavía no terminó ninguna guerra ni fin de semana de capital con datos completos.")
    tipos = [t for t in ("normal", "liga", "capital") if contados[t]]

    def orden(par):
        eventos = sum(len(par[1][t]) for t in tipos)
        return -total_faltas(par[1]), eventos, par[0].lower()

    todos = sorted(((nombres.get(tag) or j["nombre"] or tag, j, tag) for tag, j in jugadores.items()),
                   key=lambda x: orden(x[:2]))
    actuales = [(n, j) for n, j, tag in todos if tag in nombres]
    con = [x for x in actuales if total_faltas(x[1])]
    sin = [x for x in actuales if not total_faltas(x[1])]
    idos = [(n, j) for n, j, tag in todos if tag not in nombres]

    leyenda = "".join(f'<span><i class="marca {k}">{s}</i> {t}</span>' for k, (s, t) in MARCAS.items())
    partes = [
        '<h2>Quién no atacó</h2>',
        '<div class="kpis">'
        f'<div class="kpi"><span>Guerras contadas</span><b>{contados["normal"]}</b></div>'
        + (f'<div class="kpi"><span>Días de liga contados</span><b>{contados["liga"]}</b></div>' if contados["liga"] else "")
        + f'<div class="kpi"><span>Fines de semana contados</span><b>{contados["capital"]}</b></div>'
        f'<div class="kpi"><span>Jugadores con faltas</span><b class="{"rojo" if con else "verde"}">{len(con)}</b></div></div>',
        '<p class="info">«2 de 3» quiere decir que no hizo ningún ataque en 2 de las 3 en que le tocaba. '
        'En guerras solo cuentan las que lo tuvieron en la alineación. '
        'Los cuadritos van de la más vieja a la más nueva (hasta las últimas 10).</p>',
        f'<div class="leyenda">{leyenda}</div>',
    ]
    if omitidas:
        partes.append(f'<p class="info">No se {"cuenta 1 guerra" if omitidas == 1 else f"cuentan {omitidas} guerras"}: '
                      'el final no se llegó a registrar y podría faltar algún ataque.</p>')
    partes.append(tabla_faltas(con, tipos) if con else vacio("Nadie del clan tiene faltas registradas."))
    for titulo, lista in (("Nunca faltaron", sin), ("Ya no están en el clan", idos)):
        if lista:
            partes.append(f'<details class="tarjeta"><summary><div class="cab-arriba"><b>{titulo}</b>'
                          f'<span class="tenue">{len(lista)} jugador{"es" if len(lista) != 1 else ""}</span></div></summary>'
                          f'<div class="cuerpo">{tabla_faltas(lista, tipos)}</div></details>')
    partes.append('<p class="info">En capital puede figurar con falta alguien que entró al clan con el fin de semana '
                  'empezado, o que ya había atacado en otro clan.</p>')
    return "".join(partes)


# ----------------------------------------------------------------------------
# Página
# ----------------------------------------------------------------------------

CSS = """
:root { --fondo:#eef1f5; --papel:#fff; --texto:#18202e; --tenue:#667085; --borde:#e2e6ec; --suave:#f6f7f9;
  --morado:#5b3fd1; --verde:#15803d; --verde-f:#dcfce7; --rojo:#c81e1e; --rojo-f:#fee2e2;
  --amarillo:#92400e; --amarillo-f:#fef3c7; --azul:#1d4ed8; --azul-f:#dbeafe; --oro:#e0a100; }
* { box-sizing:border-box; }
body { margin:0; font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; background:var(--fondo); color:var(--texto); }
header { background:linear-gradient(135deg,#2a1f5c,#5b3fd1); color:#fff; padding:28px 20px 0; }
.ancho { max-width:1000px; margin:0 auto; }
header h1 { margin:0; font-size:26px; } header p { margin:2px 0 18px; color:#d6d0f5; font-size:14px; }
.pestanas { display:flex; gap:4px; overflow-x:auto; }
.pestanas button { font:inherit; font-weight:600; border:0; cursor:pointer; padding:10px 18px; border-radius:10px 10px 0 0;
  background:rgba(255,255,255,.14); color:#fff; white-space:nowrap; }
.pestanas button.activa { background:var(--fondo); color:var(--texto); }
.pestanas small { opacity:.7; font-weight:500; margin-left:4px; }
main { padding:8px 20px 48px; }
h2 { font-size:19px; margin:28px 0 10px; } h3 { font-size:16px; margin:22px 0 8px; } h4 { font-size:14px; margin:16px 0 6px; }
.tarjeta { background:var(--papel); border:1px solid var(--borde); border-radius:14px; margin:10px 0; box-shadow:0 1px 2px rgba(16,24,40,.04); }
.tarjeta.plana { padding:6px 18px 16px; }
.tarjeta > summary { cursor:pointer; list-style:none; padding:14px 18px; }
.tarjeta > summary::-webkit-details-marker { display:none; }
.tarjeta[open] > summary { border-bottom:1px solid var(--borde); }
.cab-arriba { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.cab-arriba::after { content:"Ver detalle ▾"; margin-left:auto; color:var(--tenue); font-size:13px; }
.tarjeta[open] .cab-arriba::after { content:"Ocultar ▴"; }
.marcador { display:grid; grid-template-columns:1fr auto 1fr; align-items:center; gap:12px; margin-top:10px; }
.eq { display:flex; flex-direction:column; align-items:flex-end; text-align:right; }
.eq.nos { align-items:flex-start; text-align:left; }
.eq .nom { font-weight:700; font-size:15px; }
.eq .pts { font-size:30px; font-weight:800; line-height:1.1; } .eq .pts small { font-size:18px; color:var(--oro); margin-left:2px; }
.eq .dest { color:var(--tenue); font-size:13px; }
.vs { color:var(--tenue); font-weight:700; font-size:13px; }
.cuerpo { padding:4px 18px 18px; }
.badge { font-size:12px; font-weight:700; padding:3px 10px; border-radius:999px; }
.badge.gana { background:var(--verde-f); color:var(--verde); } .badge.pierde { background:var(--rojo-f); color:var(--rojo); }
.badge.empate,.badge.prep { background:var(--suave); color:var(--tenue); border:1px solid var(--borde); }
.badge.curso { background:var(--azul-f); color:var(--azul); }
.etq { font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:.05em; color:var(--morado); }
.info { color:var(--tenue); margin:10px 0; font-size:14px; }
.ayuda { color:var(--tenue); font-size:13px; margin:-4px 0 8px; }
.progreso { display:flex; align-items:center; gap:12px; margin:8px 0 4px; font-size:14px; }
.progreso .barra { flex:1; max-width:320px; }
.barra { display:inline-block; height:8px; background:var(--suave); border:1px solid var(--borde); border-radius:99px; overflow:hidden; vertical-align:middle; }
.barra i { display:block; height:100%; background:var(--morado); border-radius:99px; }
.barra.oro i { background:var(--oro); }
.chips { display:flex; flex-wrap:wrap; gap:6px; }
.chip { font-size:13px; padding:3px 10px; border-radius:999px; background:var(--suave); border:1px solid var(--borde); }
.chip.rojo { background:var(--rojo-f); border-color:#fecaca; color:var(--rojo); }
.chip.amarillo { background:var(--amarillo-f); border-color:#fde68a; color:var(--amarillo); }
.chip small { opacity:.75; }
.scroll { overflow-x:auto; }
table { width:100%; border-collapse:collapse; font-size:14px; background:var(--papel); }
th { text-align:left; font-size:12px; text-transform:uppercase; letter-spacing:.04em; color:var(--tenue); font-weight:600;
  padding:8px 10px; border-bottom:2px solid var(--borde); white-space:nowrap; }
td { padding:8px 10px; border-bottom:1px solid var(--borde); vertical-align:top; }
tbody tr:nth-child(even) td { background:#fafbfc; }
.rank, main > .scroll > table { border:1px solid var(--borde); border-radius:12px; overflow:hidden; }
.n { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
.atq { white-space:nowrap; } .atq .pc { margin-left:6px; font-weight:600; font-variant-numeric:tabular-nums; }
.contra { font-size:12px; color:var(--tenue); }
.est { letter-spacing:1px; } .est b { color:var(--oro); font-weight:400; } .est i { color:#d0d5dd; font-style:normal; }
.th { font-size:11px; font-weight:700; color:var(--tenue); background:var(--suave); border:1px solid var(--borde); border-radius:5px; padding:0 4px; margin-left:2px; }
.no-atq { color:var(--rojo); font-weight:600; font-size:13px; } .pend { color:var(--amarillo); font-size:13px; }
.oro-celda { display:flex; align-items:center; gap:10px; } .oro-celda .barra { flex:1; min-width:60px; max-width:240px; }
.kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:10px; margin:10px 0; }
.kpi { background:var(--papel); border:1px solid var(--borde); border-radius:12px; padding:12px 14px; }
.kpi span { display:block; color:var(--tenue); font-size:13px; } .kpi b { font-size:24px; font-variant-numeric:tabular-nums; }
.verde { color:var(--verde); } .rojo { color:var(--rojo); } .tenue { color:var(--tenue); }
details.interno { margin-top:14px; } details.interno > summary { cursor:pointer; color:var(--morado); font-weight:600; font-size:14px; padding:4px 0; }
.vacio { background:var(--papel); border:1px dashed #cfd4dc; border-radius:12px; padding:22px; color:var(--tenue); text-align:center; margin:10px 0; }
.marcas { display:flex; gap:3px; margin-top:4px; }
.marca { display:inline-flex; align-items:center; justify-content:center; width:18px; height:18px; border-radius:5px;
  font-size:11px; font-weight:700; font-style:normal; }
.marca.si { background:var(--verde-f); color:var(--verde); } .marca.no { background:var(--rojo-f); color:var(--rojo); }
.marca.medio { background:var(--amarillo-f); color:var(--amarillo); }
.leyenda { display:flex; flex-wrap:wrap; gap:6px 16px; font-size:13px; color:var(--tenue); margin:8px 0 12px; }
.total-faltas { font-size:18px; }
.js .panel[hidden] { display:none; }
@media (max-width:600px) { .eq .pts { font-size:24px; } .cab-arriba::after { display:none; } main { padding:4px 12px 40px; }
  #faltas th, #faltas td { padding:8px 5px; } #faltas th { letter-spacing:0; font-size:11px; } #faltas td:first-child { overflow-wrap:anywhere; }
  #faltas .cuerpo { padding:4px 8px 12px; } #faltas .marcas { flex-wrap:wrap; } }
"""

JS = """
document.documentElement.classList.add('js');
const botones = document.querySelectorAll('.pestanas button');
function mostrar(id) {
  if (!document.getElementById(id)) id = botones[0].dataset.panel;
  document.querySelectorAll('.panel').forEach(p => p.hidden = p.id !== id);
  botones.forEach(b => b.classList.toggle('activa', b.dataset.panel === id));
  history.replaceState(null, '', '#' + id);
}
botones.forEach(b => b.addEventListener('click', () => mostrar(b.dataset.panel)));
window.addEventListener('hashchange', () => mostrar(location.hash.slice(1)));
mostrar(location.hash.slice(1));
"""


def generar(db):
    clan = db.execute("SELECT * FROM clan LIMIT 1").fetchone()
    nombre_clan = clan["nombre"] if clan else "Mi clan"
    nombres = {r["tag"]: r["nombre"] for r in db.execute("SELECT tag, nombre FROM miembros_clan WHERE en_clan = 1")}
    n_guerras = db.execute("SELECT COUNT(*) FROM guerras WHERE tipo = 'normal'").fetchone()[0]
    n_liga = db.execute("SELECT COUNT(*) FROM guerras WHERE tipo = 'liga'").fetchone()[0]
    n_capital = db.execute("SELECT COUNT(*) FROM incursiones").fetchone()[0]
    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Registro de ataques · {e(nombre_clan)}</title><style>{CSS}</style></head><body>
<header><div class="ancho">
<h1>{e(nombre_clan)}</h1>
<p>{e(clan['tag'] if clan else '')} · {len(nombres)} miembros · <span id="actualizado">actualizado el {datetime.now():%d/%m/%Y a las %H:%M}</span></p>
<nav class="pestanas">
  <button data-panel="guerras">⚔️ Guerras<small>{n_guerras}</small></button>
  <button data-panel="liga">🏆 Liga de Guerras<small>{n_liga}</small></button>
  <button data-panel="capital">🏰 Capital<small>{n_capital}</small></button>
  <button data-panel="faltas">🚫 Faltas</button>
</nav></div></header>
<main class="ancho">
<section class="panel" id="guerras">{panel_guerras(db, nombre_clan, nombres)}</section>
<section class="panel" id="liga">{panel_liga(db, nombre_clan, nombres)}</section>
<section class="panel" id="capital">{panel_capital(db, nombres)}</section>
<section class="panel" id="faltas">{panel_faltas(db, nombres)}</section>
</main>
<script>{JS}</script>
</body></html>"""
