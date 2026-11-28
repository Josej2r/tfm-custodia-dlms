"""Línea de comandos del contador TFM.

Ejemplos (desde la raíz del repositorio, con el entorno del proyecto):
    .venv\\Scripts\\python 06_pruebas\\tfm.py catalogo
    .venv\\Scripts\\python 06_pruebas\\tfm.py leer reloj
    .venv\\Scripts\\python 06_pruebas\\tfm.py leer potencia --cliente 4
    .venv\\Scripts\\python 06_pruebas\\tfm.py objetos --cliente 16
    .venv\\Scripts\\python 06_pruebas\\tfm.py claves generar
    .venv\\Scripts\\python 06_pruebas\\tfm.py claves sdkconfig
    .venv\\Scripts\\python 06_pruebas\\tfm.py --suite 2 claves generar   # claves de 256 bits de la Suite 2
    .venv\\Scripts\\python 06_pruebas\\tfm.py renovar-lab        # key_transfer de EK y AK con la copia de laboratorio de la KEK
    .venv\\Scripts\\python 06_pruebas\\tfm.py renovar-lab --kek  # también la KEK (solo fuera del modo custodia)
    .venv\\Scripts\\python 06_pruebas\\tfm.py --contador contador2 leer ldn   # otro contador (IP y claves propias)
"""

import argparse
import sys

from . import claves
from .conexion import IP_CONTADOR, PUERTO_DLMS, Contador, ErrorAcceso
from .objetos import OBJETOS, buscar_objeto
from .placa import PLACAS
from .formato import como_texto


def cmd_catalogo(_args):
    for o in OBJETOS:
        print(f"{o.nombre:20} {o.ln:18} {'público ' if o.publico else 'cliente 4'}  {o.descripcion}")


def cmd_leer(args):
    with Contador(args.cliente, args.ip, args.puerto, suite=args.suite) as c:
        try:
            if args.bruto:
                codigo, datos = c.leer_bruto(args.objeto, args.atributo)
                print(f"resultado {codigo}  {len(datos)} B: {datos.hex(' ')}")
            else:
                clase = int(buscar_objeto(args.objeto).clase)
                print(como_texto(c.leer(args.objeto, args.atributo), clase, args.atributo))
        except ErrorAcceso as ex:
            print(f"Rechazado por el contador: {ex}")
            return 1
        print(f"({c.ultima_duracion_s * 1000:.1f} ms; tramas: {c.bytes_enviados} B enviados, {c.bytes_recibidos} B recibidos)")
    return 0


def cmd_objetos(args):
    with Contador(args.cliente, args.ip, args.puerto, suite=args.suite) as c:
        for clase, ln in c.objetos_visibles():
            print(f"{ln:18} {clase}")


def cmd_renovar_lab(args):
    kek = None
    archivo = claves.archivo_de(args.suite, args.contador)
    if claves.modo_custodia(archivo):
        if args.kek:
            print("En modo custodia la KEK se rota con el servicio de renovación: "
                  ".venv\\Scripts\\python 05_custodia\\tfm_custodia.py renovar --kek")
            return 1
        kek = claves.kek_laboratorio(claves.kek_laboratorio_de(args.contador))
        print("Modo custodia: se usa la copia de LABORATORIO de la KEK (no existiría en producción).\n"
              "La renovación real, con los custodios, es: .venv\\Scripts\\python 05_custodia\\tfm_custodia.py renovar")
    tipos = ("ek", "ak", "kek") if args.kek else ("ek", "ak")
    antes = {t: claves.huella(v) for t, v in claves.cargar(archivo).items() if t in tipos and v is not None}
    with Contador(4, args.ip, args.puerto, suite=args.suite) as c:
        try:
            c.key_transfer(claves.nuevas_aleatorias(tipos, args.suite), motivo=args.motivo, kek=kek)
        except ErrorAcceso as ex:
            print(f"Rechazado por el contador: {ex}")
            return 1
        print(f"key_transfer aceptado ({c.ultima_duracion_s * 1000:.1f} ms).")
    despues = {t: claves.huella(v) for t, v in claves.cargar(archivo).items() if t in tipos and v is not None}
    for t in despues:
        print(f"  {t.upper():3}: {antes[t]} -> {despues[t]}")
    return 0


def _escenario(nombre, c):
    """Operaciones de cada escenario de captura (mismas lecturas con y sin cifrado)."""
    if nombre in ("lectura-publica", "lectura-suite0"):
        c.leer("reloj")
        c.leer("ldn")
        c.objetos_visibles()
    if nombre == "lectura-suite0":
        c.leer("potencia")
    if nombre == "key-transfer":
        c.key_transfer(claves.nuevas_aleatorias(("ek", "ak"), c.suite), motivo="captura key_transfer")


def cmd_capturar(args):
    from datetime import date
    from .captura import capturar
    cliente = 16 if args.escenario == "lectura-publica" else 4
    sufijo = "" if args.contador == "contador1" else f"_{args.contador}"
    nombre = args.nombre or f"{date.today().isoformat()}_{args.escenario}{sufijo}"
    with capturar(nombre, args.segundos, ip=args.ip) as salida:
        with Contador(cliente, args.ip, args.puerto, suite=args.suite) as c:
            _escenario(args.escenario, c)
    print(f"Captura guardada en {salida}")
    print(f"Análisis: .venv\\Scripts\\python 06_pruebas\\analizar_captura.py {salida}")
    return 0


def cmd_claves(args):
    archivo = claves.archivo_de(args.suite, args.contador)
    if args.accion == "generar":
        if archivo.exists() and not args.forzar:
            print(f"Ya hay claves en {archivo}. Usar --forzar para sustituirlas (las actuales pasan al histórico).")
            return 1
        vigentes = claves.generar(archivo, motivo=args.motivo, suite=args.suite)
        print(f"Claves nuevas de la Suite {args.suite} guardadas en {archivo} ({vigentes['fecha']}).")
        print("Siguiente paso: «tfm.py claves sdkconfig» y copiar las líneas en 04_firmware/sdkconfig.")
    elif args.accion == "sdkconfig":
        print("\n".join(claves.lineas_sdkconfig(archivo)))
    elif args.accion == "huellas":
        for nombre, clave in claves.cargar(archivo).items():
            if nombre in ("ek", "ak", "kek"):
                print(f"{nombre.upper():3}: {claves.huella(clave) if clave else '(repartida entre los custodios)'}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tfm.py", description="Herramientas del contador DLMS/COSEM del TFM.")
    contadores = [n for n, d in PLACAS.items() if d["ip"]]
    parser.add_argument("--contador", choices=contadores, default="contador1",
                        help="contador del banco de pruebas: fija su IP y su archivo de claves (por defecto, contador1)")
    parser.add_argument("--ip", default=None, help="IP del contador (por defecto, la del --contador elegido)")
    parser.add_argument("--puerto", type=int, default=PUERTO_DLMS)
    parser.add_argument("--suite", type=int, choices=(0, 2), default=0,
                        help="suite del cliente 4; debe coincidir con la del firmware (por defecto, 0)")
    sub = parser.add_subparsers(dest="orden", required=True)

    sub.add_parser("catalogo", help="objetos COSEM del contador y quién puede verlos").set_defaults(func=cmd_catalogo)

    p = sub.add_parser("leer", help="lee un atributo de un objeto")
    p.add_argument("objeto", help="nombre corto (ver «catalogo») u OBIS")
    p.add_argument("--atributo", type=int, default=2)
    p.add_argument("--cliente", type=int, choices=(16, 4), default=16)
    p.add_argument("--bruto", action="store_true", help="muestra el código de resultado y los bytes A-XDR")
    p.set_defaults(func=cmd_leer)

    p = sub.add_parser("objetos", help="lista de objetos visibles para un cliente")
    p.add_argument("--cliente", type=int, choices=(16, 4), default=16)
    p.set_defaults(func=cmd_objetos)

    p = sub.add_parser("renovar-lab", help="key_transfer directo, sin custodios (solo laboratorio; "
                                         "la renovación real es «tfm_custodia.py renovar»)")
    p.add_argument("--kek", action="store_true", help="renueva también la KEK")
    p.add_argument("--motivo", default="renovación manual (tfm.py)")
    p.set_defaults(func=cmd_renovar_lab)

    p = sub.add_parser("capturar", help="captura con dumpcap un escenario de tráfico reproducible")
    p.add_argument("escenario", choices=("lectura-publica", "lectura-suite0", "key-transfer"))
    p.add_argument("--nombre", help="nombre del archivo, sin extensión (por defecto: fecha_escenario)")
    p.add_argument("--segundos", type=int, default=10)
    p.set_defaults(func=cmd_capturar)

    p = sub.add_parser("claves", help="claves locales de la suite elegida con --suite (EK, AK, KEK)")
    p.add_argument("accion", choices=("generar", "sdkconfig", "huellas"))
    p.add_argument("--forzar", action="store_true")
    p.add_argument("--motivo", default="claves iniciales de fábrica")
    p.set_defaults(func=cmd_claves)

    args = parser.parse_args(argv)
    args.ip = args.ip or PLACAS[args.contador]["ip"] or IP_CONTADOR
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
