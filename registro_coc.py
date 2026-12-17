#!/usr/bin/env python3
"""Registro de ataques de Clash of Clans.

Guarda en una base de datos local (registro.db) los ataques de:
  - guerras normales
  - Liga de Guerras de Clanes (CWL)
  - incursiones de la capital del clan

y genera un reporte (salida/reporte.html), planillas para Excel (salida/*.csv)
y una copia del historial en texto (historial.sql).

Configuración: config.json, o las variables de entorno COC_API_KEY, COC_CLAN_TAG
y COC_USAR_PROXY (así corre en GitHub Actions).

Uso:
  py registro_coc.py                 consulta la API, guarda y genera el reporte
  py registro_coc.py --solo-reporte  regenera el reporte sin consultar la API
"""
import csv
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
CONFIG = CARPETA / "config.json"
BASE_DATOS = CARPETA / "registro.db"
HISTORIAL = CARPETA / "historial.sql"
SALIDA = CARPETA / "salida"
LOG = CARPETA / "registro.log"

URL_OFICIAL = "https://api.clashofclans.com/v1"
URL_PROXY = "https://cocproxy.royaleapi.dev/v1"


# ----------------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------------

def log(mensaje):
    linea = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {mensaje}"
    print(linea)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(linea + "\n")
    except OSError:
        pass


def normalizar_tag(tag):
    tag = (tag or "").strip().upper().replace("O", "0")
    if tag and not tag.startswith("#"):
        tag = "#" + tag
    return tag


def enc(tag):
    return urllib.parse.quote(tag, safe="")


def a_fecha(valor):
    """Convierte '20261217T120000.000Z' en datetime con zona horaria UTC."""
    if not valor:
        return None
    try:
        return datetime.strptime(valor, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def fecha_local(valor, con_hora=True):
    d = a_fecha(valor)
    if not d:
        return ""
    d = d.astimezone()
    return d.strftime("%d/%m/%Y %H:%M" if con_hora else "%d/%m/%Y")


def ahora():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.000Z")


# ----------------------------------------------------------------------------
# Configuración
# ----------------------------------------------------------------------------

def cargar_config():
    # En GitHub Actions la configuración llega por variables de entorno.
    if os.environ.get("COC_API_KEY"):
        return {
            "api_key": os.environ["COC_API_KEY"],
            "clan_tag": normalizar_tag(os.environ.get("COC_CLAN_TAG")),
            "usar_proxy": os.environ.get("COC_USAR_PROXY", "").lower() in ("1", "true", "si", "sí"),
        }
    if not CONFIG.exists():
        CONFIG.write_text(json.dumps({
            "api_key": "PEGA_AQUI_TU_CLAVE",
            "clan_tag": "#TAGDETUCLAN",
            "usar_proxy": False,
        }, indent=2), encoding="utf-8")
        log(f"Creé {CONFIG.name}. Ábrelo, completa tu clave y el tag del clan, y vuelve a ejecutar.")
        sys.exit(1)
    cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    cfg["clan_tag"] = normalizar_tag(cfg.get("clan_tag"))
    return cfg


def validar_config(cfg):
    clave = (cfg.get("api_key") or "").strip()
    if not clave or clave.startswith("PEGA_AQUI"):
        log("Falta la clave de la API en config.json (campo api_key).")
        sys.exit(1)
    if not cfg["clan_tag"] or "TAGDETUCLAN" in cfg["clan_tag"]:
        log("Falta el tag del clan en config.json (campo clan_tag).")
        sys.exit(1)


# ----------------------------------------------------------------------------
# API
# ----------------------------------------------------------------------------

class ErrorApi(Exception):
    def __init__(self, estado, motivo, mensaje):
        super().__init__(f"HTTP {estado} {motivo} {mensaje}".strip())
        self.estado = estado
        self.motivo = motivo or ""
        self.mensaje = mensaje or ""

    def explicacion(self):
        if self.estado == 403 and "invalidIp" in self.motivo:
            return ("La clave no acepta la IP desde la que te conectas. Crea una clave nueva con tu IP actual "
                    "o activa usar_proxy en config.json (mira LEEME.md).")
        if self.estado == 403 and "private" in self.mensaje.lower():
            return "El registro de guerra del clan es privado. Hazlo público en el juego (ajustes del clan)."
        if self.estado == 403:
            return ("Acceso denegado: la clave de la API no es válida. Revisa que la copiaste completa "
                    "en config.json y que no la borraste en developer.clashofclans.com.")
        if self.estado == 404:
            return "No encontrado (revisa el tag del clan)."
        if self.estado == 429:
            return "Demasiadas consultas seguidas. Espera un rato y vuelve a intentar."
        if self.estado == 503:
            return "El juego está en mantenimiento. Se intentará en la próxima ejecución."
        return str(self)


class Api:
    def __init__(self, clave, usar_proxy=False):
        self.clave = clave.strip()
        self.base = URL_PROXY if usar_proxy else URL_OFICIAL

    def get(self, ruta):
        req = urllib.request.Request(self.base + ruta, headers={
            "Authorization": f"Bearer {self.clave}",
            "Accept": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                cuerpo = json.load(e)
            except Exception:
                cuerpo = {}
            raise ErrorApi(e.code, cuerpo.get("reason", ""), cuerpo.get("message", "")) from None
        except urllib.error.URLError as e:
            raise ErrorApi(0, "sinConexion", f"No se pudo conectar: {e.reason}") from None


# ----------------------------------------------------------------------------
# Base de datos
# ----------------------------------------------------------------------------

ESQUEMA = """
CREATE TABLE IF NOT EXISTS clan (
  tag TEXT PRIMARY KEY, nombre TEXT, actualizado TEXT
);
CREATE TABLE IF NOT EXISTS miembros_clan (
  tag TEXT PRIMARY KEY, nombre TEXT, rol TEXT, ayuntamiento INTEGER,
  en_clan INTEGER, visto TEXT
);
CREATE TABLE IF NOT EXISTS guerras (
  id TEXT PRIMARY KEY, tipo TEXT, estado TEXT,
  inicio_preparacion TEXT, inicio TEXT, fin TEXT,
  tamano INTEGER, ataques_por_miembro INTEGER,
  rival_tag TEXT, rival_nombre TEXT,
  estrellas INTEGER, destruccion REAL, estrellas_rival INTEGER, destruccion_rival REAL,
  temporada_cwl TEXT, actualizado TEXT
);
CREATE TABLE IF NOT EXISTS miembros_guerra (
  guerra_id TEXT, tag TEXT, nombre TEXT, ayuntamiento INTEGER, posicion INTEGER, ataques INTEGER,
  PRIMARY KEY (guerra_id, tag)
);
CREATE TABLE IF NOT EXISTS ataques_guerra (
  guerra_id TEXT, orden INTEGER, lado TEXT,
  atacante_tag TEXT, atacante_nombre TEXT, atacante_th INTEGER, atacante_pos INTEGER,
  defensor_tag TEXT, defensor_nombre TEXT, defensor_th INTEGER, defensor_pos INTEGER,
  estrellas INTEGER, destruccion REAL, duracion INTEGER,
  PRIMARY KEY (guerra_id, orden)
);
CREATE TABLE IF NOT EXISTS incursiones (
  inicio TEXT PRIMARY KEY, fin TEXT, estado TEXT,
  oro_total INTEGER, incursiones_completadas INTEGER, ataques_totales INTEGER,
  distritos_destruidos INTEGER, medallas_ataque INTEGER, medallas_defensa INTEGER,
  actualizado TEXT
);
CREATE TABLE IF NOT EXISTS ataques_capital (
  inicio TEXT, tag TEXT, nombre TEXT, ataques INTEGER, limite INTEGER, bonus INTEGER, oro INTEGER,
  PRIMARY KEY (inicio, tag)
);
CREATE TABLE IF NOT EXISTS miembros_en_incursion (
  inicio TEXT, tag TEXT, nombre TEXT,
  PRIMARY KEY (inicio, tag)
);
"""


def abrir_db():
    nueva = not BASE_DATOS.exists()
    db = sqlite3.connect(BASE_DATOS)
    db.row_factory = sqlite3.Row
    db.executescript(ESQUEMA)
    if nueva and HISTORIAL.exists():
        # Sin base de datos pero con historial (por ejemplo en GitHub Actions): la reconstruimos.
        db.executescript(HISTORIAL.read_text(encoding="utf-8"))
        db.commit()
    return db


# ----------------------------------------------------------------------------
# Captura de datos
# ----------------------------------------------------------------------------

def actualizar_clan(api, db, mi_tag):
    datos = api.get(f"/clans/{enc(mi_tag)}")
    db.execute("INSERT OR REPLACE INTO clan VALUES (?,?,?)", (mi_tag, datos.get("name"), ahora()))
    db.execute("UPDATE miembros_clan SET en_clan = 0")
    for m in datos.get("memberList", []):
        db.execute("""INSERT INTO miembros_clan VALUES (?,?,?,?,1,?)
                      ON CONFLICT(tag) DO UPDATE SET nombre=excluded.nombre, rol=excluded.rol,
                      ayuntamiento=excluded.ayuntamiento, en_clan=1, visto=excluded.visto""",
                   (m["tag"], m.get("name"), m.get("role"), m.get("townHallLevel"), ahora()))
    if not datos.get("isWarLogPublic", True):
        log("Aviso: el registro de guerra del clan es privado. Para registrar guerras hay que hacerlo público en el juego.")
    log(f"Clan: {datos.get('name')} ({len(datos.get('memberList', []))} miembros)")
    return datos


def guardar_guerra(db, guerra, id_guerra, tipo, mi_tag, temporada=None):
    """Guarda una guerra (normal o de liga) y todos sus ataques. Devuelve True si se guardó."""
    if guerra.get("state") in (None, "notInWar"):
        return False
    clan, rival = guerra["clan"], guerra["opponent"]
    if clan.get("tag") != mi_tag:
        clan, rival = rival, clan
    if clan.get("tag") != mi_tag:
        return False
    apm = guerra.get("attacksPerMember") or 1

    db.execute("INSERT OR REPLACE INTO guerras VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        id_guerra, tipo, guerra.get("state"),
        guerra.get("preparationStartTime"), guerra.get("startTime"), guerra.get("endTime"),
        guerra.get("teamSize"), apm,
        rival.get("tag"), rival.get("name"),
        clan.get("stars", 0), clan.get("destructionPercentage", 0),
        rival.get("stars", 0), rival.get("destructionPercentage", 0),
        temporada, ahora(),
    ))

    for lado, equipo, otro in (("ataque", clan, rival), ("defensa", rival, clan)):
        del_otro = {m["tag"]: m for m in otro.get("members", [])}
        for m in equipo.get("members", []):
            ataques = m.get("attacks", [])
            if lado == "ataque":
                db.execute("INSERT OR REPLACE INTO miembros_guerra VALUES (?,?,?,?,?,?)", (
                    id_guerra, m["tag"], m.get("name"), m.get("townhallLevel"), m.get("mapPosition"), len(ataques)))
            for a in ataques:
                d = del_otro.get(a.get("defenderTag"), {})
                db.execute("INSERT OR REPLACE INTO ataques_guerra VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    id_guerra, a.get("order"), lado,
                    m["tag"], m.get("name"), m.get("townhallLevel"), m.get("mapPosition"),
                    a.get("defenderTag"), d.get("name"), d.get("townhallLevel"), d.get("mapPosition"),
                    a.get("stars", 0), a.get("destructionPercentage", 0), a.get("duration"),
                ))
    return True


def actualizar_cwl(api, db, mi_tag):
    """Liga de Guerras de Clanes. Devuelve las claves (inicio, rival) para no duplicar en la guerra normal."""
    vistas = set()
    try:
        grupo = api.get(f"/clans/{enc(mi_tag)}/currentwar/leaguegroup")
    except ErrorApi as e:
        if e.estado == 404:
            log("Liga de guerras: el clan no está en liga ahora.")
            return vistas
        raise
    temporada = grupo.get("season")
    guardadas = 0
    for ronda in grupo.get("rounds", []):
        tags = [t for t in ronda.get("warTags", []) if t and t != "#0"]
        if not tags:
            continue
        # Si ya tenemos terminada la guerra de esta ronda, no la volvemos a pedir.
        marcas = ",".join("?" * len(tags))
        fila = db.execute(f"SELECT id, inicio_preparacion, rival_tag, estado FROM guerras WHERE id IN ({marcas})",
                          tags).fetchone()
        if fila and fila["estado"] == "warEnded":
            vistas.add((fila["inicio_preparacion"], fila["rival_tag"]))
            continue
        for wt in tags:
            g = api.get(f"/clanwarleagues/wars/{enc(wt)}")
            if mi_tag not in (g.get("clan", {}).get("tag"), g.get("opponent", {}).get("tag")):
                continue
            if guardar_guerra(db, g, wt, "liga", mi_tag, temporada):
                rival = g["opponent"] if g["clan"]["tag"] == mi_tag else g["clan"]
                vistas.add((g.get("preparationStartTime"), rival.get("tag")))
                guardadas += 1
            break
    log(f"Liga de guerras {temporada}: {guardadas} guerra(s) actualizada(s).")
    return vistas


def actualizar_guerra(api, db, mi_tag, guerras_liga):
    g = api.get(f"/clans/{enc(mi_tag)}/currentwar")
    if g.get("state") in (None, "notInWar"):
        log("Guerra: el clan no está en guerra ahora.")
        return
    rival = g["opponent"] if g.get("clan", {}).get("tag") == mi_tag else g.get("clan", {})
    if (g.get("preparationStartTime"), rival.get("tag")) in guerras_liga:
        return  # es una guerra de liga, ya guardada
    id_guerra = "G" + (g.get("preparationStartTime") or ahora())
    guardar_guerra(db, g, id_guerra, "normal", mi_tag)
    log(f"Guerra contra {rival.get('name')}: estado {g.get('state')}.")


def actualizar_capital(api, db, mi_tag, miembros):
    datos = api.get(f"/clans/{enc(mi_tag)}/capitalraidseasons?limit=10")
    temporadas = datos.get("items", [])
    for i, t in enumerate(temporadas):
        inicio = t.get("startTime")
        db.execute("INSERT OR REPLACE INTO incursiones VALUES (?,?,?,?,?,?,?,?,?,?)", (
            inicio, t.get("endTime"), t.get("state"),
            t.get("capitalTotalLoot"), t.get("raidsCompleted"), t.get("totalAttacks"),
            t.get("enemyDistrictsDestroyed"), t.get("offensiveReward"), t.get("defensiveReward"), ahora(),
        ))
        for m in t.get("members", []):
            db.execute("INSERT OR REPLACE INTO ataques_capital VALUES (?,?,?,?,?,?,?)", (
                inicio, m["tag"], m.get("name"), m.get("attacks", 0), m.get("attackLimit", 0),
                m.get("bonusAttackLimit", 0), m.get("capitalResourcesLooted", 0)))
        # Mientras dura el fin de semana guardamos quiénes están en el clan,
        # para saber después quién no atacó.
        if i == 0 and t.get("state") == "ongoing":
            for m in miembros:
                db.execute("INSERT OR IGNORE INTO miembros_en_incursion VALUES (?,?,?)",
                           (inicio, m["tag"], m.get("name")))
    log(f"Capital: {len(temporadas)} fin(es) de semana de incursiones actualizados.")


def actualizar_todo(cfg, db):
    api = Api(cfg["api_key"], cfg.get("usar_proxy", False))
    mi_tag = cfg["clan_tag"]
    try:
        clan = actualizar_clan(api, db, mi_tag)
    except ErrorApi as e:
        log("Error: " + e.explicacion())
        return False
    db.commit()

    guerras_liga = set()
    pasos = [
        ("liga de guerras", lambda: guerras_liga.update(actualizar_cwl(api, db, mi_tag))),
        ("guerra", lambda: actualizar_guerra(api, db, mi_tag, guerras_liga)),
        ("capital", lambda: actualizar_capital(api, db, mi_tag, clan.get("memberList", []))),
    ]
    ok = True
    for nombre, paso in pasos:
        try:
            paso()
            db.commit()
        except ErrorApi as e:
            db.rollback()
            log(f"Error en {nombre}: " + e.explicacion())
            ok = False
    return ok


# ----------------------------------------------------------------------------
# Reporte HTML (el diseño está en reporte.py)
# ----------------------------------------------------------------------------

def generar_reporte(db):
    import reporte
    SALIDA.mkdir(exist_ok=True)
    (SALIDA / "reporte.html").write_text(reporte.generar(db), encoding="utf-8")


# ----------------------------------------------------------------------------
# Historial en texto (historial.sql)
#
# Es una copia de la base de datos en texto. En GitHub Actions es lo que se
# guarda en el repositorio entre una ejecución y la siguiente. No incluye las
# horas de "última actualización", así solo cambia cuando hay datos nuevos.
# ----------------------------------------------------------------------------

VOLATILES = {"actualizado", "visto"}


def _literal(v):
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def exportar_historial(db):
    lineas = ["-- Historial del registro de ataques. Lo genera registro_coc.py: no editar a mano."]
    tablas = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    for tabla in tablas:
        columnas = [c[1] for c in db.execute(f"PRAGMA table_info({tabla})") if c[1] not in VOLATILES]
        lista = ", ".join(columnas)
        for fila in db.execute(f"SELECT {lista} FROM {tabla} ORDER BY {lista}"):
            valores = ", ".join(_literal(v) for v in fila)
            lineas.append(f"INSERT OR REPLACE INTO {tabla} ({lista}) VALUES ({valores});")
    HISTORIAL.write_text("\n".join(lineas) + "\n", encoding="utf-8", newline="\n")



# ----------------------------------------------------------------------------
# Exportar a Excel (CSV)
# ----------------------------------------------------------------------------

ESTADOS = {"warEnded": "Terminada", "inWar": "En curso", "preparation": "Preparación"}


def coma(x):
    return str(x).replace(".", ",") if isinstance(x, float) else x


def escribir_csv(nombre, cabeceras, filas):
    SALIDA.mkdir(exist_ok=True)
    with (SALIDA / nombre).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(cabeceras)
        for fila in filas:
            w.writerow([coma(x) for x in fila])


def exportar_csv(db):
    filas = db.execute("""
        SELECT g.inicio, g.tipo, g.rival_nombre, g.estado, a.orden, a.lado,
               a.atacante_nombre, a.atacante_tag, a.atacante_th, a.atacante_pos,
               a.defensor_nombre, a.defensor_tag, a.defensor_th, a.defensor_pos,
               a.estrellas, a.destruccion, a.duracion
        FROM ataques_guerra a JOIN guerras g ON g.id = a.guerra_id
        ORDER BY g.inicio, a.orden""").fetchall()
    escribir_csv("ataques_guerra.csv",
                 ["Fecha", "Tipo", "Rival", "Estado guerra", "Orden", "Lado", "Atacante", "Tag atacante",
                  "TH atacante", "Posición atacante", "Defensor", "Tag defensor", "TH defensor",
                  "Posición defensor", "Estrellas", "Destrucción %", "Duración (s)"],
                 [(fecha_local(r[0]), r[1], r[2], ESTADOS.get(r[3], r[3])) + tuple(r)[4:] for r in filas])

    filas = db.execute("""
        SELECT c.inicio, c.nombre, c.tag, c.ataques, c.limite + c.bonus, c.oro
        FROM ataques_capital c ORDER BY c.inicio, c.oro DESC""").fetchall()
    escribir_csv("ataques_capital.csv",
                 ["Fin de semana", "Jugador", "Tag", "Ataques", "Ataques disponibles", "Oro saqueado"],
                 [(fecha_local(r[0], False),) + tuple(r)[1:] for r in filas])


# ----------------------------------------------------------------------------

def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    solo_reporte = "--solo-reporte" in sys.argv[1:]
    db = abrir_db()
    ok = True
    if not solo_reporte:
        cfg = cargar_config()
        validar_config(cfg)
        ok = actualizar_todo(cfg, db)
    generar_reporte(db)
    exportar_csv(db)
    exportar_historial(db)
    log(f"Reporte listo: {SALIDA / 'reporte.html'}")
    db.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
