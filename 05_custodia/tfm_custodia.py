r"""Línea de comandos de la custodia distribuida de la KEK (diseño en 05_custodia/README.md).

Uso (desde la raíz del repositorio):
    .venv\Scripts\python 05_custodia\tfm_custodia.py iniciar            # PSK y datos de 5 custodios (local)
    .venv\Scripts\python 05_custodia\tfm_custodia.py cifrar-almacen     # cifra el almacén de custodios ya creados
    .venv\Scripts\python 05_custodia\tfm_custodia.py custodios          # arranca los 5 custodios (Ctrl+C para parar)
    .venv\Scripts\python 05_custodia\tfm_custodia.py repartir           # traspaso inicial: la KEK pasa a los custodios
    .venv\Scripts\python 05_custodia\tfm_custodia.py renovar [--kek]    # renovación con 3 de 5 custodios
    .venv\Scripts\python 05_custodia\tfm_custodia.py renovar-participaciones   # misma KEK, participaciones nuevas
    .venv\Scripts\python 05_custodia\tfm_custodia.py estado
    .venv\Scripts\python 05_custodia\tfm_custodia.py --placa contador2 repartir   # otro contador del banco
"""

import argparse
import csv
import json
import secrets
import sys
import time
from pathlib import Path

from custodia import custodio as mod_custodio

# El servicio de renovación usa la librería del contador (gurux-dlms); se importa solo en las órdenes
# que lo necesitan, para que el contenedor de un custodio solo dependa de PyCryptodome.
DATOS = Path(__file__).resolve().parent / "datos"


def _servicio(args):
    from custodia.renovacion import ServicioRenovacion
    return ServicioRenovacion(args.datos)


def _claves_headend():
    from custodia.renovacion import claves_headend
    return claves_headend


def cmd_iniciar(args):
    servicio = Path(args.datos) / "servicio"
    if (servicio / "custodios.json").exists() and not args.forzar:
        print(f"Ya hay custodios en {servicio}. Usar --forzar para regenerarlos (se pierden sus participaciones).")
        return 1
    (servicio / "psk").mkdir(parents=True, exist_ok=True)
    custodios = []
    for n in range(1, args.n + 1):
        cid, psk = f"c{n}", secrets.token_hex(32)
        directorio = Path(args.datos) / "custodios" / cid
        directorio.mkdir(parents=True, exist_ok=True)
        (directorio / "psk.key").write_text(psk)
        for viejo in ("participaciones.json", "participaciones.cif"):
            (directorio / viejo).unlink(missing_ok=True)
        _clave_almacen(args.datos, cid).unlink(missing_ok=True)
        mod_custodio.nueva_clave_almacen(_clave_almacen(args.datos, cid))
        (servicio / "psk" / f"{cid}.key").write_text(psk)
        custodios.append({"id": cid, "url": f"http://{args.anfitrion}:{args.puerto_base + n - 1}"})
    (servicio / "custodios.json").write_text(json.dumps(custodios, indent=2))
    (servicio / "registro.json").unlink(missing_ok=True)
    print(f"{args.n} custodios creados en {Path(args.datos)} (PSK y clave del almacén de 256 bits por custodio).")
    return 0


def _clave_almacen(datos, cid):
    """Clave del almacén de un custodio local: fuera de su directorio de datos."""
    return Path(datos) / "claves_almacen" / f"{cid}.key"


def _custodio_local(datos, cid):
    clave = mod_custodio.leer_clave_almacen(_clave_almacen(datos, cid))
    return mod_custodio.Custodio(cid, Path(datos) / "custodios" / cid, clave)


def cmd_cifrar_almacen(args):
    """Crea las claves del almacén que falten y cifra los participaciones.json del formato anterior."""
    lista = json.loads((Path(args.datos) / "servicio" / "custodios.json").read_text())
    for c in lista:
        cid = c["id"]
        directorio = Path(args.datos) / "custodios" / cid
        ruta = _clave_almacen(args.datos, cid)
        if not ruta.exists():
            if (directorio / "participaciones.cif").exists():
                print(f"{cid}: tiene almacén cifrado pero falta {ruta}; no se puede leer.")
                return 1
            mod_custodio.nueva_clave_almacen(ruta)
        migrado = (directorio / "participaciones.json").exists()
        contadores = len(_custodio_local(args.datos, cid)._cargar())
        print(f"{cid}: almacén cifrado ({contadores} contadores){', migrado desde participaciones.json' if migrado else ''}.")
    return 0


def cmd_custodios(args):
    lista = json.loads((Path(args.datos) / "servicio" / "custodios.json").read_text())
    for c in lista:
        puerto = int(c["url"].rsplit(":", 1)[1])
        mod_custodio.arrancar_en_hilo(_custodio_local(args.datos, c["id"]), puerto)
        print(f"Custodio {c['id']} escuchando en {c['url']}")
    print("Ctrl+C para parar.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        return 0


def cmd_custodio(args):
    """Un solo custodio (uso en Docker: un contenedor por custodio)."""
    clave = mod_custodio.leer_clave_almacen(args.clave_almacen)
    servidor = mod_custodio.servir(mod_custodio.Custodio(args.id, args.directorio, clave), args.puerto, "0.0.0.0")
    print(f"Custodio {args.id} escuchando en el puerto {args.puerto}", flush=True)
    servidor.serve_forever()


def _ip(args):
    from contador.placa import PLACAS
    return PLACAS[args.placa]["ip"]


def _ldn(args):
    if args.contador:
        return args.contador
    from custodia.renovacion import Contador, id_custodia
    with Contador(16, _ip(args)) as c:
        return id_custodia(bytes(c.leer("ldn")).decode(), args.suite)


def cmd_repartir(args):
    servicio = _servicio(args)
    contador = _ldn(args)
    claves_headend = _claves_headend()
    archivo = claves_headend.archivo_de(args.suite, args.placa)
    laboratorio = claves_headend.kek_laboratorio_de(args.placa, args.suite)
    if claves_headend.modo_custodia(archivo):
        print(f"{archivo.name} ya está en modo custodia: no queda KEK que repartir.")
        return 1
    kek = claves_headend.cargar(archivo)["kek"]
    servicio.reparto_inicial(contador, kek, args.k)
    claves_headend.pasar_a_modo_custodia(archivo, laboratorio)   # solo después de que todos los custodios la tienen
    entrada = servicio.registro()[contador]
    print(f"KEK de {contador} repartida: {entrada['k']} de {entrada['n']} custodios, versión {entrada['version']}.")
    print(f"La KEK ya no está en {archivo.name}; copia de laboratorio en {laboratorio.name}.")
    return 0


def cmd_renovar(args):
    servicio = _servicio(args)
    contador = _ldn(args)
    m = servicio.renovar(contador, rotar_kek=args.kek, ip=_ip(args), estrategia=args.estrategia, suite=args.suite)
    print(f"Renovación de {contador} {'con' if args.kek else 'sin'} rotación de la KEK "
          f"(versión {m['version_kek']}, participaciones en modo {m['estrategia']}):")
    print(f"  participaciones de los custodios {m['obtener_participaciones_ms']:7.1f} ms  "
          f"({m['mensajes']} mensajes HTTP, {m['bytes']} B)")
    print(f"  key_transfer en el contador      {m['key_transfer_ms']:7.1f} ms")
    print(f"  ventana de exposición de la KEK  {m['ventana_exposicion_kek_ms']:7.1f} ms")
    print(f"  total                            {m['total_ms']:7.1f} ms")
    print(f"  participaciones usadas {m['indices_usados']}; sospechosas {m['sospechosos'] or 'ninguna'}; "
          f"custodios sin respuesta {list(m['fallos']) or 'ninguno'}")
    _anadir_csv(args.csv, m)
    return 0


def _anadir_csv(ruta, m):
    if not ruta:
        return
    nuevo = not Path(ruta).exists()
    with open(ruta, "a", newline="", encoding="utf-8") as f:
        fila = {k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in m.items()}
        escritor = csv.DictWriter(f, fieldnames=list(fila))
        if nuevo:
            escritor.writeheader()
        escritor.writerow(fila)


def cmd_renovar_participaciones(args):
    servicio = _servicio(args)
    contador = _ldn(args)
    m = servicio.renovar_participaciones(contador, estrategia=args.estrategia)
    print(f"Participaciones de {contador} renovadas con la misma KEK (reparto versión {m['version_reparto']}; "
          f"las anteriores ya no sirven):")
    print(f"  participaciones de los custodios {m['obtener_participaciones_ms']:7.1f} ms")
    print(f"  ventana de exposición de la KEK  {m['ventana_exposicion_kek_ms']:7.1f} ms")
    print(f"  envío de las nuevas              {m['enviar_participaciones_ms']:7.1f} ms")
    print(f"  total                            {m['total_ms']:7.1f} ms  ({m['mensajes']} mensajes HTTP, {m['bytes']} B)")
    _anadir_csv(args.csv, m)
    return 0


def cmd_estado(args):
    servicio = _servicio(args)
    for contador, e in servicio.registro().items():
        renovadas = f", participaciones renovadas {e['participaciones_renovadas']}" if "participaciones_renovadas" in e else ""
        print(f"{contador}: reparto versión {e['version']}, {e['k']} de {e['n']} ({', '.join(e['custodios'])}), "
              f"{e['fecha']}{renovadas}")
    for cid, cliente in servicio.clientes.items():
        try:
            cliente._http("/salud")
            estado = "responde"
        except Exception as ex:  # noqa: BLE001
            estado = f"NO responde ({ex})"
        print(f"  custodio {cid} {cliente.url}: {estado}")
    ch = _claves_headend()
    archivo = ch.archivo_de(args.suite, args.placa)
    print(f"{args.placa}: {archivo.name} en modo custodia: {ch.modo_custodia(archivo) if archivo.exists() else 'sin claves'}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tfm_custodia.py", description="Custodia distribuida de la KEK (Shamir K-de-N).")
    parser.add_argument("--datos", default=str(DATOS), help="directorio de datos (por defecto 05_custodia/datos)")
    parser.add_argument("--placa", choices=("contador1", "contador2"), default="contador1",
                        help="contador del banco de pruebas: su IP y su archivo de claves (por defecto, contador1)")
    parser.add_argument("--suite", type=int, choices=(0, 2), default=0,
                        help="KEK de la suite: 0 (16 B, por defecto) o 2 (32 B, en la custodia como «LDN-s2»)")
    sub = parser.add_subparsers(dest="orden", required=True)

    p = sub.add_parser("iniciar", help="crea las PSK y los directorios de N custodios locales")
    p.add_argument("--n", type=int, default=5)
    p.add_argument("--puerto-base", type=int, default=8701)
    p.add_argument("--anfitrion", default="127.0.0.1")
    p.add_argument("--forzar", action="store_true")
    p.set_defaults(func=cmd_iniciar)

    sub.add_parser("custodios", help="arranca todos los custodios en este proceso").set_defaults(func=cmd_custodios)

    p = sub.add_parser("custodio", help="arranca un solo custodio (Docker)")
    p.add_argument("--id", required=True)
    p.add_argument("--directorio", required=True)
    p.add_argument("--puerto", type=int, default=8700)
    p.add_argument("--clave-almacen", default="/run/secrets/almacen.key",
                   help="archivo con la clave del almacén (por defecto, el secreto de Docker)")
    p.set_defaults(func=cmd_custodio)

    sub.add_parser("cifrar-almacen", help="crea las claves del almacén que falten y cifra las participaciones "
                   "del formato anterior").set_defaults(func=cmd_cifrar_almacen)

    for nombre, ayuda, funcion in (("repartir", "reparte la KEK actual entre los custodios", cmd_repartir),
                                   ("renovar", "renueva las claves del contador con K custodios", cmd_renovar),
                                   ("renovar-participaciones", "reparte la misma KEK con participaciones nuevas, "
                                    "sin tocar el contador", cmd_renovar_participaciones)):
        p = sub.add_parser(nombre, help=ayuda)
        p.add_argument("--contador", help="LDN del contador (por defecto, el que responda en la red)")
        if nombre == "repartir":
            p.add_argument("--k", type=int, default=3)
        else:
            if nombre == "renovar":
                p.add_argument("--kek", action="store_true", help="rota también la KEK")
            p.add_argument("--estrategia", choices=("paralela", "secuencial"), default="paralela",
                           help="cómo se piden las participaciones (comparación en P3)")
            p.add_argument("--csv", help="añade las métricas a un CSV")
        p.set_defaults(func=funcion)

    sub.add_parser("estado", help="registro de contadores y estado de los custodios").set_defaults(func=cmd_estado)

    args = parser.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
