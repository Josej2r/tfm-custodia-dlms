r"""Interfaz gráfica del prototipo (Streamlit): contador DLMS/COSEM y custodia distribuida de la KEK.

Pensada para la demostración de la defensa. Se apoya en las mismas librerías que las líneas
de comandos (06_pruebas/contador y 05_custodia/custodia): no duplica lógica. Cada bloque lleva
una ayuda breve (icono «?» al pasar el ratón) y una explicación más larga («Qué hace»).

Uso, desde la raíz del repositorio y con el entorno del proyecto:
    .venv\Scripts\streamlit run 06_pruebas\interfaz\app.py
El tema visual está en .streamlit/config.toml (raíz del repositorio).
"""

import json
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
sys.path.insert(0, str(RAIZ / "05_custodia"))

from contador import OBJETOS, Contador, ErrorAcceso  # noqa: E402
from contador import claves  # noqa: E402
from contador import firmware  # noqa: E402
from contador.formato import describir  # noqa: E402
from contador.placa import PLACAS  # noqa: E402

COMPOSE = RAIZ / "05_custodia" / "docker-compose.yml"
RESULTADOS_DIR = RAIZ / "07_resultados"
PYTHON = sys.executable
COLOR_SERIE = "#2a78d6"            # una sola serie: primer color de la paleta categórica
CIFRADO = {0: "AES-128-GCM (Suite 0)", 2: "AES-256-GCM (Suite 2)"}

st.set_page_config(page_title="Custodia de claves DLMS/COSEM", page_icon=":material/key:", layout="wide")
st.markdown("""
<style>
  .block-container {padding-top: 2.2rem; max-width: 1400px;}
  .cabecera {padding: 0.2rem 0 0.4rem 0; margin-bottom: 0.8rem; border-bottom: 1px solid #dde3ea;}
  .cabecera h1 {font-size: 1.7rem; margin: 0; padding: 0;}
  .cabecera p {color: #5b6472; margin: 0.2rem 0 0 0; font-size: 0.95rem;}
  div[data-testid="stMetricValue"] {font-size: 1.45rem;}
  section[data-testid="stSidebar"] h3 {font-size: 1rem; margin-top: 0.6rem;}
</style>
""", unsafe_allow_html=True)


# ------------------------------------------------------------------ utilidades
def que_hace(texto, titulo="Más información"):
    """Botón con una explicación larga, para quien no conoce el prototipo."""
    with st.popover(titulo, type="tertiary"):
        st.markdown(texto)


def bloque(titulo, ayuda, icono=None):
    """Cabecera de bloque con su explicación en un desplegable a la derecha."""
    c1, c2 = st.columns([5, 1], vertical_alignment="bottom")
    c1.subheader(titulo)
    with c2:
        que_hace(ayuda)


@st.cache_data(ttl=60, show_spinner="Comprobando la suite del contador...")
def suite_en_ejecucion(ip):
    return firmware.detectar_suite(ip)


def ejecutar_con_salida(orden, titulo):
    """Ejecuta un proceso mostrando su salida en vivo; devuelve el código de salida."""
    lineas = []
    proceso = None
    if callable(orden):
        fuente = orden()
    else:
        proceso = subprocess.Popen(orden, cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   encoding="utf-8", errors="replace")
        fuente = (linea.rstrip() for linea in proceso.stdout)
    rc = None
    with st.status(f"{titulo} en curso...", expanded=True) as estado:
        caja = st.empty()
        for linea in fuente:
            if proceso is None and linea.startswith("rc="):
                rc = int(linea[3:])
                continue
            lineas.extend(linea.split("\r"))                 # las barras de progreso reescriben la línea con \r
            caja.code("\n".join(lineas[-25:]) or "...", language=None)
        if rc is None:
            rc = proceso.wait()
        estado.update(label=f"{titulo}: {'terminado' if rc == 0 else f'falló (código {rc})'}",
                      state="complete" if rc == 0 else "error", expanded=rc != 0)
    st.cache_data.clear()
    return rc


def ultimo(patron):
    archivos = sorted(RESULTADOS_DIR.glob(patron))
    return archivos[-1] if archivos else None


def servicio():
    from custodia.renovacion import ServicioRenovacion
    return ServicioRenovacion()


@st.cache_data(ttl=15, show_spinner=False)
def estado_contador(ip):
    try:
        with Contador(16, ip) as c:
            return {"responde": True, "ldn": bytes(c.leer("ldn")).decode(), "reloj": str(c.leer("reloj")),
                    "ic": c.leer("ic")}
    except Exception as ex:  # noqa: BLE001
        return {"responde": False, "error": str(ex)}


@st.cache_data(ttl=10, show_spinner=False)
def estado_custodios():
    try:
        s = servicio()
    except FileNotFoundError:
        return {"configurada": False}
    activos = {}
    for cid, cliente in s.clientes.items():
        try:
            cliente._http("/salud")
            activos[cid] = True
        except Exception:  # noqa: BLE001
            activos[cid] = False
    return {"configurada": True, "activos": activos, "registro": s.registro()}


def contenedores():
    """{custodio: estado} de los contenedores Docker, o {} si Docker no está disponible."""
    try:
        salida = subprocess.run(["docker", "compose", "-f", str(COMPOSE), "ps", "-a", "--format", "json"],
                                capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    estados = {}
    for linea in salida.splitlines():
        try:
            c = json.loads(linea)
        except json.JSONDecodeError:
            continue
        estados[c.get("Service")] = c.get("State")
    return estados


def docker_compose(*argumentos):
    subprocess.run(["docker", "compose", "-f", str(COMPOSE), *argumentos], capture_output=True, timeout=60)
    st.cache_data.clear()


def historico():
    archivos = sorted(RESULTADOS_DIR.glob("*custodia*.csv")) + sorted(RESULTADOS_DIR.glob("*renovaciones_interfaz*.csv"))
    tablas = []
    for a in archivos:
        try:
            t = pd.read_csv(a)
            t.insert(0, "archivo", a.stem)
            tablas.append(t)
        except (pd.errors.ParserError, ValueError):
            continue
    return pd.concat(tablas, ignore_index=True) if tablas else pd.DataFrame()


def guardar_metricas(m):
    archivo = RESULTADOS_DIR / f"{date.today().isoformat()}_renovaciones_interfaz.csv"
    fila = pd.DataFrame([{k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in m.items()}])
    fila.to_csv(archivo, mode="a", header=not archivo.exists(), index=False)


# -------------------------------------------------------------- barra lateral
with st.sidebar:
    st.markdown("## Prototipo del TFM")
    st.caption("Contador DLMS/COSEM sobre ESP32-S3 y custodia K-de-N de la clave maestra (KEK)")
    if st.button("Actualizar estado", width="stretch",
                 help="Vuelve a consultar el contador y los custodios. El estado se guarda unos segundos para no "
                      "abrir una sesión DLMS con cada clic."):
        st.cache_data.clear()

    st.markdown("### Contador")
    nombres_contador = [n for n, d in PLACAS.items() if d["ip"]]
    CONTADOR = st.selectbox("Contador", nombres_contador, format_func=lambda n: f"{n} · {PLACAS[n]['ip']}",
                            help="Placa del banco de pruebas con la que trabajan todas las pestañas. Cada una tiene su "
                                 "IP, sus claves y su firmware. El contador 1 es el principal.")
    IP = PLACAS[CONTADOR]["ip"]
    ec = estado_contador(IP)
    if ec["responde"]:
        st.markdown(f"`{ec['ldn']}` responde")
        detectada = suite_en_ejecucion(IP)
    else:
        st.error("El contador no responde")
        detectada = None
    if detectada is None:
        SUITE = st.radio("Suite del cliente 4", (0, 2), horizontal=True,
                         help="No se ha podido detectar la suite del firmware: elige la que tiene grabada la placa.")
    else:
        SUITE = detectada
        st.markdown(f"Firmware en ejecución: Suite {SUITE} ({CIFRADO[SUITE].split(' ')[0]})")
    st.caption("La suite se detecta abriendo una asociación del cliente 4 con cada suite: el contador rechaza la "
               "equivocada sin cambiar su estado.")

    st.markdown("### Custodia")
    eu = estado_custodios()
    if eu["configurada"]:
        disponibles = sum(eu["activos"].values())
        k = next(iter(eu["registro"].values()), {}).get("k", 3)
        if disponibles >= k:
            st.markdown(f"Custodios disponibles: {disponibles} de {len(eu['activos'])}")
        else:
            st.error(f"Custodios disponibles: {disponibles} de {len(eu['activos'])} (hacen falta {k})")
    else:
        st.warning("Custodia sin configurar (tfm_custodia.py iniciar)")
    st.caption(f"KEK de la Suite {SUITE} ({16 if SUITE == 0 else 32} B): "
               + ("repartida entre los custodios; ningún equipo la guarda completa."
                  if claves.modo_custodia(claves.archivo_de(SUITE, CONTADOR)) else "en el archivo local (sin custodia)."))
ARCHIVO_CLAVES = claves.archivo_de(SUITE, CONTADOR)

st.markdown(f"""
<div class="cabecera">
  <h1>Confidencialidad resiliente en contadores DLMS/COSEM</h1>
  <p>Banco de pruebas del TFM · {CONTADOR} ({IP}) con {CIFRADO[SUITE]} · claves maestras repartidas entre
  custodios con el esquema de Shamir</p>
</div>
""", unsafe_allow_html=True)

(pestana_contador, pestana_custodios, pestana_renovacion, pestana_firmware, pestana_experimentos) = st.tabs([
    "Contador", "Custodios", "Renovación de claves",
    "Firmware", "Experimentos"])

# ----------------------------------------------------------------- contador
with pestana_contador:
    bloque("Estado del contador", f"""
El contador es un servidor DLMS/COSEM que se ejecuta en la placa ESP32-S3 y atiende por TCP (perfil *wrapper*).

- **Logical Device Name (LDN):** nombre único del dispositivo lógico; incluye los 5 últimos octetos de la MAC.
- **Reloj:** hora UTC del contador, sincronizada por NTP.
- **Invocation counter:** contador de mensajes que el contador espera del cliente 4. Forma parte del vector de
  inicialización de AES-GCM y se guarda en memoria no volátil para no repetirlo nunca tras un reinicio.

Estos datos se leen con el **cliente público (16)**, que no se autentica ni cifra.
""", "")
    if ec["responde"]:
        with st.container():
            c1, c2, c3 = st.columns(3)
            c1.metric("Logical Device Name", ec["ldn"], help="Identificador del dispositivo lógico (atributo 2 del objeto 0.0.42.0.0.255).")
            c2.metric("Reloj (UTC)", ec["reloj"], help="Objeto Clock (0.0.1.0.0.255), sincronizado por NTP.")
            c3.metric("Invocation counter del cliente 4", ec["ic"],
                      help="Siguiente valor que el contador acepta del head-end. Un mensaje con un valor anterior se "
                           "rechaza: es la protección frente a la repetición de mensajes.")
            huellas = {n: claves.huella(v) for n, v in claves.cargar(ARCHIVO_CLAVES).items() if n in ("ek", "ak") and v}
            st.caption(f"Huellas de las claves globales en uso: EK `{huellas.get('ek')}` · "
                       f"AK `{huellas.get('ak')}` (4 primeros bytes del SHA-256; las claves nunca se muestran)")
    else:
        st.error(f"No se puede conectar con el contador: {ec.get('error')}")

    bloque("Leer un objeto", f"""
Abre una **sesión DLMS/COSEM** con el cliente elegido, lee un atributo y libera la asociación.

- **Cliente 16 (público):** sin autenticación ni cifrado. Solo ve el LDN, la asignación de direcciones, el reloj
  y el invocation counter; el resto lo rechaza con `read-write-denied`.
- **Cliente 4 (head-end):** se autentica con HIGH_GMAC y cifra y autentica cada mensaje con {CIFRADO[SUITE]}.
  Ve todos los objetos, incluidos los datos de consumo.

Probar a leer la potencia con el cliente 16 muestra el control de acceso del contador.
""", "")
    with st.container():
        nombres = {f"{o.nombre} · {o.ln} · {o.descripcion}": o.nombre for o in OBJETOS}
        col_a, col_b, col_c = st.columns([3, 1, 1])
        eleccion = col_a.selectbox("Objeto", list(nombres), index=list(nombres.values()).index("potencia"),
                                   help="Objetos COSEM del contador: nombre corto, código OBIS y descripción.")
        cliente = col_b.radio("Cliente", (16, 4), horizontal=True,
                              help="16: público, sin cifrar. 4: head-end, autenticado y cifrado.")
        atributo = col_c.number_input("Atributo", min_value=1, max_value=20, value=2,
                                      help="Atributo de la clase COSEM. El 2 suele ser el valor; el 1, el código OBIS.")
        if st.button("Leer", type="primary"):
            try:
                with Contador(cliente, IP, suite=SUITE) as c:
                    valor = c.leer(nombres[eleccion], int(atributo))
                    duracion, enviados, recibidos = c.ultima_duracion_s * 1000, c.bytes_enviados, c.bytes_recibidos
                definicion = next(o for o in OBJETOS if o.nombre == nombres[eleccion])
                descripcion = describir(valor, int(definicion.clase), int(atributo))
                if isinstance(descripcion, list):
                    st.success(f"**{len(descripcion)} elementos**")
                    st.dataframe(pd.DataFrame({"valor": descripcion}), width="stretch", hide_index=True)
                else:
                    st.success(f"**{descripcion}**")
                st.caption(f"{duracion:.1f} ms · tramas de la sesión: {enviados} B enviados, {recibidos} B recibidos"
                           + (f" · cifrado con {CIFRADO[SUITE]}" if cliente == 4 else " · sin cifrar"))
            except ErrorAcceso as ex:
                st.error(f"El contador rechaza la lectura: **{ex.nombre}** (código {ex.codigo})")
            except Exception as ex:  # noqa: BLE001
                st.error(f"Error: {ex}")

    bloque("Curva de carga", """
Perfil de carga **1.0.99.1.0.255**: una fila por periodo con la hora, la energía activa importada A+ y la
potencia. Es el dato más sensible del contador, porque permite inferir los hábitos de los ocupantes, y por eso
solo la lee el cliente 4, cifrada.

- **Todas:** lee el búfer completo (hasta las filas máximas configuradas en el firmware).
- **Últimas N (por entrada):** acceso selectivo por número de fila.
- **Últimos minutos (por rango):** acceso selectivo por intervalo de tiempo.

Los valores proceden de un perfil de consumo doméstico **simulado**: la placa no mide energía.
""", "")
    with st.container():
        cc1, cc2 = st.columns([3, 1])
        modo = cc1.radio("Qué filas leer", ("todas", "últimas N (por entrada)", "últimos minutos (por rango)"),
                         horizontal=True, help="Los dos accesos selectivos los define IEC 62056-6-2 para Profile generic.")
        cliente_curva = cc2.radio("Cliente", (4, 16), horizontal=True, key="cliente_curva",
                                  help="La curva es un dato de consumo: solo la lee el cliente 4, cifrada. Con el "
                                       "cliente 16 el contador la rechaza (read-write-denied), que es lo que se quiere "
                                       "comprobar.")
        n = st.number_input("N filas / minutos", min_value=1, max_value=2000, value=10) if modo != "todas" else None
        if st.button("Leer la curva"):
            try:
                with Contador(cliente_curva, IP, suite=SUITE) as c:
                    en_uso = c.leer("curva", 7)
                    inicio = pd.Timestamp.now()
                    if modo.startswith("últimas") and en_uso:
                        filas = c.leer_perfil(primera=max(1, en_uso - int(n) + 1), cuantas=int(n))
                    elif modo.startswith("últimos"):
                        ahora = datetime.now(timezone.utc)
                        filas = c.leer_perfil(desde=ahora - timedelta(minutes=int(n)), hasta=ahora)
                    else:
                        filas = c.leer_perfil()
                    duracion = (pd.Timestamp.now() - inicio).total_seconds() * 1000
                    recibidos = c.bytes_recibidos
                st.session_state["curva"] = (filas, en_uso, duracion, recibidos, modo)
            except ErrorAcceso as ex:
                st.session_state.pop("curva", None)          # no dejar a la vista una lectura anterior
                st.error(f"El contador rechaza la lectura con el cliente {cliente_curva}: **{ex.nombre}** "
                         f"(código {ex.codigo})")
            except Exception as ex:  # noqa: BLE001
                st.session_state.pop("curva", None)
                st.error(f"Error: {ex}")
        if "curva" in st.session_state:
            filas, en_uso, duracion, recibidos, modo_leido = st.session_state["curva"]
            if not filas:
                st.info(f"Ninguna fila en esa selección ({en_uso} filas en la curva).")
            else:
                tabla = pd.DataFrame({"hora (UTC)": [pd.Timestamp(f[0].value) for f in filas],
                                      "energía A+ (Wh)": [f[1] for f in filas],
                                      "potencia (W)": [f[2] for f in filas]})
                st.caption(f"{len(filas)} de {en_uso} filas · modo «{modo_leido}» · {duracion:.0f} ms · "
                           f"{recibidos} B recibidos en la sesión (cifrados con {CIFRADO[SUITE]})")
                grafica = (alt.Chart(tabla)
                           .mark_line(color=COLOR_SERIE, strokeWidth=2, point=alt.OverlayMarkDef(color=COLOR_SERIE, size=40))
                           .encode(x=alt.X("hora (UTC):T", title="Hora (UTC)", scale=alt.Scale(type="utc"),
                                           axis=alt.Axis(labelAngle=0, format="%H:%M")),
                                   y=alt.Y("potencia (W):Q", title="Potencia (W)"),
                                   tooltip=[alt.Tooltip("hora (UTC):T", format="%H:%M:%S"),
                                            alt.Tooltip("potencia (W):Q"), alt.Tooltip("energía A+ (Wh):Q")])
                           .properties(height=260))
                st.altair_chart(grafica, width="stretch")
                st.dataframe(tabla, width="stretch", hide_index=True)

# ---------------------------------------------------------------- custodios
with pestana_custodios:
    bloque("Custodios de la clave maestra", """
La **clave maestra (KEK)** de cada contador es la que protege la renovación de las demás claves. En el modelo
centralizado la guarda el sistema central; aquí se reparte con el **esquema de Shamir (K de N)**:

- cada custodio guarda una **participación** distinta;
- con **K** participaciones cualesquiera se reconstruye la KEK;
- con **K − 1** o menos no se obtiene ninguna información sobre ella (propiedad matemática del esquema).

Cada custodio solo entrega su participación al servicio de renovación autenticado con su clave pre-compartida
(HMAC-SHA-256 y AES-256-GCM, sin criptografía de clave pública).

En disco, cada custodio guarda sus participaciones **cifradas con AES-256-GCM**, con una clave propia que no está
en su directorio de datos: en Docker le llega como secreto, montado aparte del volumen. Una copia del volumen o de
una copia de seguridad no revela las participaciones (en producción, esa clave estaría en un módulo de seguridad
hardware).
""", "")
    if not eu["configurada"]:
        st.warning("Primero: `.venv\\Scripts\\python 05_custodia\\tfm_custodia.py iniciar` y `repartir`.")
    else:
        disponibles = sum(eu["activos"].values())
        estados_docker = contenedores()
        columnas = st.columns(len(eu["activos"]))
        for col, (cid, activo) in zip(columnas, eu["activos"].items()):
            with col, st.container(border=True):  # tarjeta por custodio
                st.markdown(f"**Custodio {cid}**")
                st.badge("responde" if activo else "caído", color="green" if activo else "red")
                if cid in estados_docker:
                    st.caption(f"Docker: {estados_docker[cid]}")
                    if estados_docker[cid] == "running":
                        if st.button("Parar", key=f"parar_{cid}", width="stretch",
                                     help="Detiene el contenedor: simula la caída o el compromiso de un custodio."):
                            docker_compose("stop", cid)
                            st.rerun()
                    elif st.button("Arrancar", key=f"arrancar_{cid}", width="stretch"):
                        docker_compose("start", cid)
                        st.rerun()
                elif activo:
                    st.caption("proceso local")
        if estados_docker:
            if st.button("Reconstruir las imágenes y reiniciar los contenedores",
                         help="docker compose up -d --build: aplica a los custodios los cambios del código de "
                              "05_custodia. Los datos (participaciones y claves pre-compartidas) están fuera de los "
                              "contenedores y se conservan. Mientras se reinician, los custodios no responden unos "
                              "segundos: no lanzar a la vez una renovación."):
                ejecutar_con_salida(["docker", "compose", "-f", str(COMPOSE), "up", "-d", "--build"],
                                    "Reconstrucción de los custodios")
        else:
            st.caption("Los botones de parar, arrancar y reconstruir necesitan los custodios en Docker "
                       "(`docker compose -f 05_custodia/docker-compose.yml up -d`).")

    bloque("Contadores bajo custodia", """
Una entrada por cada clave maestra repartida: la de la Suite 0 de cada contador se identifica por su LDN, y la
de 32 B de la Suite 2 por «LDN-s2».

- **Versión del reparto:** sube con cada rotación de la KEK y con cada renovación de las participaciones.
- **Esquema K de N:** participaciones necesarias de las que hay repartidas.
- **Se puede reconstruir:** si hay al menos K custodios disponibles ahora mismo.
""", "")
    if eu["configurada"]:
        filas = []
        for contador, e in eu["registro"].items():
            filas.append({"contador": contador, "suite": 2 if contador.endswith("-s2") else 0,
                          "versión": e["version"], "esquema": f"{e['k']} de {e['n']}",
                          "último cambio (UTC)": e["fecha"][:16].replace("T", " "),
                          "participaciones renovadas": (e.get("participaciones_renovadas") or "")[:16].replace("T", " "),
                          "se puede reconstruir": "sí" if disponibles >= e["k"] else "no",
                          "sin confirmar": ", ".join(e.get("sin_confirmar", []))})
        st.dataframe(pd.DataFrame(filas), width="stretch", hide_index=True)
        k_min = min((e["k"] for e in eu["registro"].values()), default=3)
        if disponibles < k_min:
            st.error(f"Solo hay {disponibles} custodios disponibles y hacen falta {k_min}: no se puede reconstruir "
                     f"ninguna KEK. Con {k_min - 1} o menos participaciones no se obtiene ninguna información sobre "
                     "ella (propiedad de Shamir).")

# --------------------------------------------------------------- renovación
with pestana_renovacion:
    bloque("Renovación de claves", """
Sustituye las **claves globales** del contador (EK, de cifrado, y AK, de autenticación) por otras nuevas, con el
método estándar `key_transfer` del objeto *Security setup*. Las claves nuevas viajan **envueltas con la KEK**
(AES *key wrap*), así que quien no tenga la KEK no puede cambiarlas.

Con la custodia, el **servicio de renovación**:
1. pide las participaciones a los custodios y reconstruye la KEK;
2. la verifica con su valor de comprobación;
3. envuelve las claves nuevas y **borra la KEK** de la memoria;
4. solo entonces abre la sesión con el contador y ejecuta `key_transfer`.

La **ventana de exposición** es el tiempo durante el que la KEK existe completa en memoria. **Rotar la KEK**
sustituye también la clave maestra (en dos fases, para no perderla si algo falla a medias).

La renovación cambia las claves que el contador guarda en su NVS y las del archivo local del *head-end*.
""", "")
    # Identificador de la KEK en la custodia: el LDN en la Suite 0 y «LDN-s2» en la Suite 2 (32 B, dos bloques).
    ldn_elegido = (ec.get("ldn") or "") + ("" if SUITE == 0 else "-s2")
    en_registro = bool(eu.get("configurada")) and ldn_elegido in eu.get("registro", {})
    con_custodia = en_registro
    if SUITE == 2 and not en_registro:
        with st.container():
            st.warning("El firmware usa la **Suite 2** y su KEK de 32 B aún no está en la custodia. Mientras tanto, "
                       "la renovación se hace con la KEK del archivo local.")
            if st.button("Renovar EK y AK con la KEK local", type="primary",
                         help="key_transfer de EK y AK de 32 B, envueltas con la KEK de la Suite 2 (RFC 3394)."):
                try:
                    with Contador(4, IP, suite=2) as c:
                        c.key_transfer(claves.nuevas_aleatorias(("ek", "ak"), suite=2), motivo="interfaz")
                        duracion = c.ultima_duracion_s * 1000
                    st.success(f"key_transfer aceptado ({duracion:.0f} ms). Nuevas huellas: " + ", ".join(
                        f"{n.upper()} {claves.huella(v)}" for n, v in claves.cargar(ARCHIVO_CLAVES).items() if n in ("ek", "ak")))
                    st.cache_data.clear()
                except Exception as ex:  # noqa: BLE001
                    st.error(f"La renovación no se ha completado: {ex}")
    with st.container():
        col_a, col_b = st.columns(2)
        estrategia = col_a.radio("Cómo se piden las participaciones", ("paralela", "secuencial"), horizontal=True,
                                 help="Paralela: a los N custodios a la vez, y se usan las K primeras que llegan "
                                      "(más rápida si alguno está caído). Secuencial: solo K, de una en una "
                                      "(menos mensajes).")
        rotar = col_b.checkbox("Rotar también la KEK",
                               help="Genera una KEK nueva, la reparte como pendiente, la cambia en el contador y solo "
                                    "entonces la confirma en los custodios. La copia de fábrica deja de servir.")
        if not en_registro and eu.get("configurada") and ec["responde"]:
            st.info(f"La KEK de la Suite {SUITE} de {CONTADOR} ({ldn_elegido}) todavía no está repartida entre los "
                    f"custodios: `tfm_custodia.py --placa {CONTADOR} --suite {SUITE} repartir`.")
        b1, b2 = st.columns(2)
        if b1.button("Renovar claves", type="primary", disabled=not con_custodia, width="stretch",
                     help="Renueva EK y AK en el contador con la KEK reconstruida por los custodios (solo Suite 0)."):
            with st.spinner("Reuniendo participaciones y renovando..."):
                try:
                    m = servicio().renovar(ldn_elegido, rotar_kek=rotar, ip=IP, estrategia=estrategia, suite=SUITE)
                    guardar_metricas(m)
                    st.session_state["ultima"] = m
                    st.cache_data.clear()
                except Exception as ex:  # noqa: BLE001
                    st.session_state.pop("ultima", None)
                    st.error(f"La renovación no se ha completado: {ex}")
        if b2.button("Renovar solo las participaciones", disabled=not en_registro, width="stretch",
                     help="Reparte la misma KEK con un polinomio nuevo: las participaciones antiguas dejan de servir, "
                          "aunque alguien las hubiera robado. No abre ninguna sesión con el contador."):
            with st.spinner("Reconstruyendo la KEK y repartiéndola de nuevo..."):
                try:
                    st.session_state["participaciones"] = servicio().renovar_participaciones(ldn_elegido, estrategia=estrategia)
                    st.cache_data.clear()
                except Exception as ex:  # noqa: BLE001
                    st.session_state.pop("participaciones", None)
                    st.error(f"La renovación de participaciones no se ha completado: {ex}")

    m = st.session_state.get("ultima")
    if m:
        st.subheader("Última renovación")
        with st.container():
            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric("Ventana de exposición de la KEK", f"{m['ventana_exposicion_kek_ms']:.1f} ms",
                      help="Desde que se reconstruye la KEK hasta que se borra, antes de abrir la sesión DLMS.")
            k2.metric("Participaciones", f"{m['obtener_participaciones_ms']:.0f} ms",
                      help="Tiempo de pedir y recibir las participaciones de los custodios.")
            k3.metric("key_transfer (sesión DLMS)", f"{m['key_transfer_ms']:.0f} ms",
                      help="Asociación, key_transfer y liberación con el contador por la red inalámbrica.")
            k4.metric("Total", f"{m['total_ms']:.0f} ms")
            k5.metric("Mensajes con custodios", f"{m['mensajes']} ({m['bytes']} B)",
                      help="Peticiones HTTP entre el servicio y los custodios, y bytes intercambiados.")
            st.caption(f"KEK versión {m['version_kek']} · participaciones usadas {m['indices_usados']} · "
                       f"sospechosas {m['sospechosos'] or 'ninguna'} · custodios sin respuesta {list(m['fallos']) or 'ninguno'}")
    p = st.session_state.get("participaciones")
    if p:
        st.subheader("Última renovación de participaciones")
        with st.container():
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Ventana de exposición de la KEK", f"{p['ventana_exposicion_kek_ms']:.1f} ms")
            k2.metric("Reparto nuevo enviado", f"{p['enviar_participaciones_ms']:.0f} ms",
                      help="Envío de las participaciones nuevas, en dos fases: pendientes y confirmadas.")
            k3.metric("Total", f"{p['total_ms']:.0f} ms")
            k4.metric("Mensajes con custodios", f"{p['mensajes']} ({p['bytes']} B)")
            st.caption(f"Versión del reparto {p['version_reparto']}. El contador no interviene: su KEK no cambia.")

    bloque("Histórico de renovaciones", """
Todas las renovaciones registradas en `07_resultados/` (las de la línea de comandos y las de esta interfaz).
Las primeras corresponden al diseño inicial, que borraba la KEK **después** de la sesión DLMS: su ventana de
exposición incluía la comunicación inalámbrica. Al reordenar el flujo, la ventana bajó a menos de 2 ms.
""", "")
    h = historico()
    if h.empty:
        st.caption("Todavía no hay renovaciones registradas en 07_resultados.")
    else:
        h = h.reset_index(drop=True)
        h["renovación"] = h.index + 1
        ayuda = [alt.Tooltip("renovación:O", title="Renovación"),
                 alt.Tooltip("ventana_exposicion_kek_ms:Q", title="Ventana de la KEK (ms)", format=".1f"),
                 alt.Tooltip("total_ms:Q", title="Total (ms)", format=".0f")]
        if "estrategia" in h.columns:
            ayuda.append(alt.Tooltip("estrategia:N", title="Estrategia"))
        grafica = (alt.Chart(h)
                   .mark_bar(color=COLOR_SERIE, cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                   .encode(x=alt.X("renovación:O", title="Renovación", axis=alt.Axis(labelAngle=0)),
                           y=alt.Y("ventana_exposicion_kek_ms:Q", title="Ventana de exposición de la KEK (ms)"),
                           tooltip=ayuda)
                   .properties(height=300))
        st.altair_chart(grafica, width="stretch")
        columnas = [c for c in ("archivo", "estrategia", "rotar_kek", "version_kek", "obtener_participaciones_ms",
                                "key_transfer_ms", "ventana_exposicion_kek_ms", "total_ms", "mensajes", "bytes")
                    if c in h.columns]
        with st.expander("Ver la tabla completa"):
            st.dataframe(h[columnas].round(1), width="stretch", hide_index=True)

# ----------------------------------------------------------------- firmware
with pestana_firmware:
    bloque("Configuración del firmware", """
Muestra y cambia las opciones del menú **«Contador TFM»** del `sdkconfig` (la configuración de compilación de
ESP-IDF). Las claves y la contraseña de la Wi-Fi **no se leen ni se muestran**.

**Cómo se aplica un cambio:**
1. Cambia las opciones: un aviso muestra las que aún no están guardadas.
2. **Compilar y grabar en la placa:** guarda los cambios en el `sdkconfig` (con una copia previa en
   `06_pruebas/claves/`, fuera de Git porque contiene claves), compila con ESP-IDF y graba la placa de
   este contador, que se reinicia. **Compilar** hace lo mismo sin tocar la placa.

Solo se graba la **aplicación** (`idf.py app-flash`). La partición **NVS no se borra**: guarda las claves
renovadas y los invocation counters, y borrarla haría repetir vectores de inicialización de AES-GCM.

**Cambiar de suite** no pierde claves: cada suite guarda las suyas en su propio espacio de la NVS.
""", "")
    actual = firmware.leer_config(CONTADOR)
    compilada = firmware.config_compilada(CONTADOR)
    st.caption(f"Firmware de **{CONTADOR}** (placa con número de serie {PLACAS[CONTADOR]['serie']}).")
    descripciones = {n: d for n, _, d in firmware.OPCIONES}
    with st.container():
        st.dataframe(pd.DataFrame([{"opción": f"CONFIG_{n}", "descripción": descripciones[n],
                                    "sdkconfig": str(actual.get(n)), "última compilación": str(compilada.get(n, "—"))}
                                   for n in descripciones]), width="stretch", hide_index=True)
        if compilada:
            st.caption(f"Última compilación: {compilada['fecha']:%d/%m/%Y %H:%M}. La suite que ejecuta la placa se "
                       f"detecta por DLMS: Suite {detectada if detectada is not None else '?'}.")
        if detectada is not None and actual["TFM_SUITE"] != detectada:
            st.warning(f"El sdkconfig tiene la Suite {actual['TFM_SUITE']} y la placa ejecuta la Suite {detectada}: "
                       "falta compilar y grabar.")

    with st.container():
        st.markdown("**Opciones**")
        clave = lambda nombre: f"fw_{nombre}_{CONTADOR}"      # noqa: E731  (valores propios de cada contador)
        f1, f2, f3 = st.columns(3)
        suite_nueva = f1.radio("Suite", (0, 2), index=(0, 2).index(actual["TFM_SUITE"] or 0), horizontal=True,
                               key=clave("suite"),
                               help="Suite 0: AES-GCM-128, caso principal del trabajo. Suite 2: AES-GCM-256 usando solo "
                                    "sus mecanismos simétricos. El cliente de esta interfaz se adapta solo a la que "
                                    "detecte en la placa.")
        pila = f2.number_input("Pila de la tarea DLMS (B)", 4096, 16384, actual["TFM_PILA_DLMS"] or 6144, step=512,
                               key=clave("pila"),
                               help="Con 4096 B la tarea llegó a usar el 85 % en E2; 6144 B dejan margen a costa de "
                                    "2 KB de RAM interna.")
        periodo = f3.number_input("Periodo de la curva de carga (s)", 10, 3600, actual["TFM_CURVA_PERIODO_S"] or 60,
                                  key=clave("periodo"),
                                  help="Cada cuántos segundos se añade una fila a la curva. Un contador real usa 15 min "
                                       "o 1 h; en las pruebas, 60 s para ver datos enseguida.")
        g1, g2, g3 = st.columns(3)
        e1 = g1.checkbox("E1 al arrancar (latencia de AES-GCM)", actual["TFM_E1"], key=clave("e1"),
                         help="Al arrancar, antes de la Wi-Fi, cifra 256 B miles de veces con cada variante y envía "
                              "los tiempos por el puerto serie. Alarga el arranque: desactivar después de medir.")
        reps = g2.number_input("Repeticiones de E1", 30, 50000, actual["TFM_E1_REPETICIONES"] or 10000, step=1000,
                               key=clave("reps"), disabled=not e1,
                               help="Repeticiones por variante (mbedTLS y Gurux, con claves de 128 y 256 bits).")
        e2 = g3.checkbox("E2 (heap y pila por el puerto serie)", actual["TFM_E2"], key=clave("e2"),
                         help="Envía el heap libre y la pila no usada al arrancar y al cerrar cada sesión. "
                              "No cambia el comportamiento DLMS.")
        cambios = {"TFM_SUITE": suite_nueva, "TFM_PILA_DLMS": pila, "TFM_CURVA_PERIODO_S": periodo,
                   "TFM_E1": e1, "TFM_E2": e2}
        if e1:
            cambios["TFM_E1_REPETICIONES"] = reps
        pendientes = {k: v for k, v in cambios.items() if actual.get(k) != v}
        if pendientes:
            st.warning("Cambios sin guardar: " + ", ".join(f"{descripciones[k]} → {v}" for k, v in pendientes.items())
                       + ". Se guardan al pulsar cualquiera de los botones de abajo.")

    def guardar_pendientes():
        """Escribe en el sdkconfig los cambios pendientes, si los hay (antes de compilar)."""
        print(f"[firmware] {datetime.now():%H:%M:%S} {CONTADOR}: elegido {cambios} · sdkconfig "
              f"{ {k: actual.get(k) for k in cambios} } · pendientes {pendientes}", flush=True)
        if pendientes:
            copia = firmware.escribir_config(pendientes, CONTADOR)
            st.success(f"sdkconfig de {CONTADOR} actualizado (copia previa: {copia.name}).")

    c0, c1, c2 = st.columns(3)
    if c0.button("Guardar sin compilar", width="stretch", disabled=not pendientes,
                 help="Solo escribe los cambios en el sdkconfig; la placa sigue con su firmware actual."):
        guardar_pendientes()
        st.rerun()
    if c1.button("Compilar", width="stretch",
                 help="Guarda los cambios pendientes y compila: comprueba que la configuración es válida sin tocar la placa."):
        guardar_pendientes()
        ejecutar_con_salida(lambda: firmware.compilar_y_grabar(CONTADOR, grabar=False), "Compilación")
    if c2.button("Compilar y grabar en la placa", type="primary", width="stretch",
                 help="Guarda los cambios pendientes, compila y graba la aplicación en la placa de este contador (la "
                      "NVS se conserva). No usar mientras otra prueba esté hablando con el contador."):
        guardar_pendientes()
        if ejecutar_con_salida(lambda: firmware.compilar_y_grabar(CONTADOR), "Compilación y grabación") == 0:
            st.info("La placa se reinicia con el firmware nuevo y tarda unos segundos en volver a la red. "
                    "Pulsa «Actualizar estado» para detectar la suite.")

# -------------------------------------------------------------- experimentos
with pestana_experimentos:
    st.caption("Cada experimento guarda sus resultados en `07_resultados/`. Los que usan la placa "
               "necesitan el firmware con la opción correspondiente (pestaña «Firmware») y no deben ejecutarse a la "
               "vez que otra prueba: el contador atiende una sesión cada vez.")
    script = lambda nombre, *args: [PYTHON, str(RAIZ / "06_pruebas" / nombre), *args]  # noqa: E731
    config = firmware.leer_config(CONTADOR)

    bloque("E1 · Latencia del cifrado en el contador", """
Mide cuánto tarda el contador en cifrar 256 B con **AES-GCM-128 y AES-GCM-256**, por dos vías: mbedTLS directo
y la función de Gurux que cifra las APDU reales. Cada operación se mide con el contador de ciclos de la CPU.

El botón lanza `06_pruebas/medir_e1.py`, que reinicia la placa y recoge las medidas por el puerto serie. Necesita
el firmware con E1 activado y tarda unos minutos con 10 000 repeticiones. Da la mediana y la media con sus
intervalos de confianza, y gráficos Q-Q para comprobar la normalidad.
""", "")
    if st.button("Ejecutar E1", disabled=not config["TFM_E1"],
                 help="Desactivado: activa E1 en la pestaña «Firmware» y graba." if not config["TFM_E1"] else None):
        ejecutar_con_salida(script("medir_e1.py", "--contador", CONTADOR), "E1")
    r = ultimo("*_e1_resumen.csv")
    if r:
        st.caption(f"Últimos resultados · {r.name}")
        st.dataframe(pd.read_csv(r), width="stretch", hide_index=True)
        qq = ultimo("*_e1_qq.png")
        if qq:
            with st.expander("Gráficos Q-Q (comprobación de normalidad)"):
                st.image(str(qq))

    bloque("E2 · Memoria del firmware", """
Compara la memoria que necesita el contador con la **Suite 0** y con la **Suite 2**.

- **Parte estática:** compila el firmware con cada suite en `04_firmware/build_e2/` y compara flash y RAM
  estática (`idf.py size`). No toca la placa ni el `sdkconfig`.
- **Parte dinámica:** con E2 activado, abre sesiones de lectura y de renovación y registra el heap libre y la
  pila no usada de cada tarea. En la Suite 0 la renovación pasa por los custodios (los arranca el script).
- **Prueba larga:** lo mismo durante horas, una lectura por minuto y una renovación cada 30 min, para ver si
  el heap se estabiliza cuando la curva de carga se llena o si hay una fuga.
""", "")
    e2a, e2b, e2c = st.columns(3)
    if e2a.button("Parte estática", width="stretch",
                  help="Compila las dos suites (varios minutos). No necesita la placa."):
        orden = (f". '{firmware.PERFIL_IDF}' *> $null; & '{PYTHON}' '{RAIZ / '06_pruebas' / 'medir_e2.py'}'; "
                 "exit $LASTEXITCODE")
        ejecutar_con_salida(["powershell", "-NoProfile", "-Command", orden], "E2 estático")
    if e2b.button(f"Parte dinámica (Suite {SUITE})", width="stretch",
                  disabled=not config["TFM_E2"], help="Necesita el firmware con E2 activado."):
        ejecutar_con_salida(script("medir_e2_dinamico.py", "--suite", str(SUITE), "--contador", CONTADOR), "E2 dinámico")
    horas = e2c.number_input("Horas de la prueba larga", 0.1, 24.0, 3.0, step=0.5,
                             help="El PC no debe suspenderse durante la prueba.")
    if e2c.button("Prueba larga (Suite 0)", width="stretch",
                  disabled=not config["TFM_E2"] or SUITE != 0,
                  help="Bloquea la interfaz mientras dura. Para pruebas de varias horas, mejor desde la línea de comandos."):
        ejecutar_con_salida(script("medir_e2_larga.py", "--horas", str(horas), "--contador", CONTADOR), "E2 prueba larga")
    for patron, titulo in (("*_e2_estatico.csv", "Memoria estática por suite"),
                           ("*_e2_dinamico.csv", "Memoria en ejecución por sesión")):
        r = ultimo(patron)
        if r:
            st.caption(f"{titulo} · {r.name}")
            st.dataframe(pd.read_csv(r), width="stretch", hide_index=True, height=240)
    larga = ultimo("*_e2_larga.png")
    if larga:
        st.caption(f"Prueba larga · {larga.name}")
        st.image(str(larga))

    bloque("E3 · Tamaño de las APDU", f"""
Captura con Wireshark (`dumpcap`) una **lectura completa** y un **key_transfer** con la Suite {SUITE}, y anota el
tamaño de cada APDU.

En las APDU cifradas (`glo-*`) calcula además el tamaño **en claro** y lo comprueba descifrándolas con el
histórico de claves. La diferencia es el sobrecoste de la protección: byte de control de seguridad, contador de
invocaciones y etiqueta GCM de 12 B.

Para comparar las suites, se ejecuta con la Suite 0, se cambia a la Suite 2 en la pestaña «Firmware» y se vuelve
a ejecutar. El key_transfer de la prueba renueva de verdad EK y AK.
""", "")
    if st.button(f"Ejecutar E3 (Suite {SUITE})",
                 help="Necesita Wireshark instalado y el contador en la red."):
        ejecutar_con_salida(script("medir_e3.py", "--suite", str(SUITE), "--contador", CONTADOR), "E3")
    r = ultimo("*_e3_apdu.csv")
    if r:
        d = pd.read_csv(r)
        tabla = (d.groupby(["suite", "escenario", "tipo"])
                 .agg(apdus=("apdu_B", "size"), media_B=("apdu_B", "mean"), sobrecoste_medio_B=("sobrecoste_B", "mean"))
                 .round(1).reset_index())
        st.caption(f"Resumen por tipo de APDU · {r.name}")
        st.dataframe(tabla, width="stretch", hide_index=True)
