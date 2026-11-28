"""Servicio de renovación: reparto inicial de la KEK y renovación de claves con K custodios.

Datos del servicio (05_custodia/datos/servicio/, fuera de Git):
    custodios.json   [{"id", "url"}]
    psk/<id>.key     clave pre-compartida con cada custodio
    registro.json    por contador: versión de la KEK, K, N, custodios y valor de comprobación

Relación con el resto: pide las participaciones a los custodios (cliente_custodio.py), reparte
y reconstruye con reparto.py y abre la sesión DLMS/COSEM con el contador con la librería
06_pruebas/contador (Contador.key_transfer), actualizando el archivo de claves del head-end
(contador/claves.py). Lo usan tfm_custodia.py, la interfaz y los scripts medir_e2_dinamico.py,
medir_e3.py, medir_e4.py, medir_e2_larga.py y escenario*.py.
"""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from . import reparto
from .cliente_custodio import ClienteCustodio, CustodioNoDisponible

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
from contador import Contador  # noqa: E402  (librería del contador, 06_pruebas)
from contador import claves as claves_headend  # noqa: E402
from contador.placa import contador_de_ip  # noqa: E402

DATOS = Path(os.environ.get("TFM_CUSTODIA_DATOS", RAIZ / "05_custodia" / "datos"))


def _ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def id_custodia(ldn, suite=0):
    """Identificador de la KEK en la custodia: el LDN para la Suite 0 y «LDN-s2» para la de la Suite 2.

    Un mismo contador tiene una KEK por suite (cada una en su espacio de la NVS), así que sus
    participaciones y su entrada del registro van por separado.
    """
    return ldn if suite == 0 else f"{ldn}-s2"


class ServicioRenovacion:
    def __init__(self, datos=DATOS):
        self.dir = Path(datos) / "servicio"
        self._registro = self.dir / "registro.json"
        self.clientes = {}
        for c in json.loads((self.dir / "custodios.json").read_text(encoding="utf-8")):
            psk = bytes.fromhex((self.dir / "psk" / f"{c['id']}.key").read_text().strip())
            self.clientes[c["id"]] = ClienteCustodio(c["id"], c["url"], psk)

    # ------------------------------------------------------------------ registro
    def registro(self):
        return json.loads(self._registro.read_text(encoding="utf-8")) if self._registro.exists() else {}

    def _guardar_registro(self, contador, entrada):
        todo = self.registro()
        todo[contador] = entrada
        self._registro.write_text(json.dumps(todo, indent=2), encoding="utf-8")

    def _confirmar_en_todos(self, contador, entrada, version_nueva, vc_nuevo, **extra):
        """Confirma el reparto nuevo en todos los custodios y pasa el registro a la versión nueva.

        Una vez enviadas todas las participaciones pendientes, el registro se actualiza aunque falle
        alguna confirmación: las que fallen se reintentan y, si siguen fallando, quedan anotadas en
        «sin_confirmar» (esos custodios conservan la participación como pendiente y se pueden
        confirmar después). Si confirman menos de K, se avisa con un error.
        """
        sin_confirmar = []
        for cid in entrada["custodios"]:
            for intento in range(3):
                try:
                    self.clientes[cid].confirmar(contador, version_nueva)
                    break
                except CustodioNoDisponible:
                    if intento == 2:
                        sin_confirmar.append(cid)
                    else:
                        time.sleep(0.5)
        nueva = {**entrada, "version": version_nueva, "vc": vc_nuevo.hex(), "fecha": _ahora(), **extra}
        nueva.pop("sin_confirmar", None)
        if sin_confirmar:
            nueva["sin_confirmar"] = sin_confirmar
        self._guardar_registro(contador, nueva)
        if len(entrada["custodios"]) - len(sin_confirmar) < entrada["k"]:
            raise RuntimeError(f"reparto v{version_nueva}: solo lo confirmaron "
                               f"{len(entrada['custodios']) - len(sin_confirmar)} custodios (hacen falta "
                               f"{entrada['k']}); confirmar {sin_confirmar} antes de la próxima operación")

    def _reiniciar_metricas(self):
        for c in self.clientes.values():
            c.mensajes = c.bytes = 0

    def _metricas_comunicacion(self):
        return {"mensajes": sum(c.mensajes for c in self.clientes.values()),
                "bytes": sum(c.bytes for c in self.clientes.values())}

    # ------------------------------------------------------------------- reparto
    def _repartir(self, contador, kek, version, k, ids):
        """Envía una participación pendiente a cada custodio; si alguno falla, descarta en todos."""
        partes = reparto.repartir(kek, k, len(ids))
        self._enviar_partes(contador, version, ids, partes)
        return reparto.valor_comprobacion(kek, contador, version)

    def _enviar_partes(self, contador, version, ids, partes):
        """Guarda las participaciones como pendientes en los custodios; si alguno falla, descarta en todos."""
        entregados = []
        try:
            for cid, (indice, parte) in zip(ids, partes):
                self.clientes[cid].guardar(contador, version, indice, parte)
                entregados.append(cid)
        except CustodioNoDisponible:
            for cid in entregados:
                self.clientes[cid].descartar(contador, version)
            raise

    def reparto_inicial(self, contador, kek, k=3):
        """Traspaso fabricante → operador: la KEK inicial se reparte y deja de guardarse en claro."""
        if contador in self.registro():
            raise RuntimeError(f"{contador} ya está bajo custodia")
        ids = list(self.clientes)
        vc = self._repartir(contador, kek, 1, k, ids)
        for cid in ids:                       # la KEK ya está en el contador: se confirma enseguida
            self.clientes[cid].confirmar(contador, 1)
        self._guardar_registro(contador, {"version": 1, "k": k, "n": len(ids), "custodios": ids,
                                          "vc": vc.hex(), "fecha": _ahora()})

    def renovar_participaciones(self, contador, estrategia="paralela"):
        """Reparte la misma KEK con un polinomio nuevo, sin tocar el contador (shamir1979, p. 613).

        Las participaciones anteriores dejan de servir: al confirmar, cada custodio sustituye la
        vigente por la nueva, y las de dos repartos distintos no reconstruyen la KEK. Así un
        adversario que comprometa custodios de uno en uno tiene que reunir K dentro del mismo
        periodo entre renovaciones (herzberg1995, p. 340). La versión del registro identifica el
        reparto, no la KEK: cambia tanto al rotar la KEK como al renovar las participaciones.
        Devuelve las métricas de la operación.
        """
        self._reiniciar_metricas()
        entrada = self.registro()[contador]
        version_nueva = entrada["version"] + 1
        t0 = time.perf_counter()
        kek, detalle = self.obtener_kek(contador, estrategia)
        t_reconstruida = time.perf_counter()
        # Las participaciones nuevas y su valor de comprobación se calculan en local, y la KEK se
        # borra ANTES de enviarlas: la ventana de exposición no incluye la red.
        try:
            partes = reparto.repartir(kek, entrada["k"], len(entrada["custodios"]))
            vc_nuevo = reparto.valor_comprobacion(kek, contador, version_nueva)
        finally:
            reparto.borrar(kek)
            t_borrada = time.perf_counter()
        self._enviar_partes(contador, version_nueva, entrada["custodios"], partes)
        t_enviadas = time.perf_counter()
        self._confirmar_en_todos(contador, entrada, version_nueva, vc_nuevo, participaciones_renovadas=_ahora())
        return {
            "contador": contador,
            "estrategia": estrategia,
            "version_reparto": version_nueva,
            "obtener_participaciones_ms": (t_reconstruida - t0) * 1000,
            "ventana_exposicion_kek_ms": (t_borrada - t_reconstruida) * 1000,
            "enviar_participaciones_ms": (t_enviadas - t_borrada) * 1000,
            "total_ms": (time.perf_counter() - t0) * 1000,
            **self._metricas_comunicacion(),
            **detalle,
        }

    # --------------------------------------------------------------- renovación
    def obtener_kek(self, contador, estrategia="paralela"):
        """Reúne participaciones hasta reconstruir y verificar la KEK. Devuelve (kek, detalle).

        estrategia «secuencial»: pide solo K, de una en una (mínimo de mensajes; lenta si hay
        custodios caídos). «paralela»: pide a los N a la vez y usa las K primeras válidas
        (latencia del K-ésimo custodio más rápido; más mensajes). Se comparan en P3.
        """
        entrada = self.registro()[contador]
        if estrategia == "paralela":
            return self._obtener_kek_paralela(contador, entrada)
        k, version, vc = entrada["k"], entrada["version"], bytes.fromhex(entrada["vc"])
        participaciones, fallos = [], {}
        pendientes = list(entrada["custodios"])
        objetivo = k                          # se piden solo K; si la combinación falla, una más
        while True:
            while pendientes and len(participaciones) < objetivo:
                cid = pendientes.pop(0)
                try:
                    participaciones.append(self.clientes[cid].obtener(contador, version))
                except CustodioNoDisponible as ex:
                    fallos[cid] = str(ex)
            if len(participaciones) < objetivo:
                break                         # no quedan custodios que aporten participaciones nuevas
            try:
                kek, usados, sospechosos = reparto.reconstruir_verificada(participaciones, k, vc, contador, version)
                return kek, {"indices_usados": usados, "sospechosos": sospechosos, "fallos": fallos}
            except ValueError:
                objetivo = len(participaciones) + 1
        raise RuntimeError(f"no se pudo reconstruir la KEK de {contador}: "
                           f"{len(participaciones)} participaciones, fallos {fallos}")

    def _obtener_kek_paralela(self, contador, entrada):
        k, version, vc = entrada["k"], entrada["version"], bytes.fromhex(entrada["vc"])
        participaciones, fallos = [], {}
        ejecutor = ThreadPoolExecutor(max_workers=len(entrada["custodios"]))
        futuros = {ejecutor.submit(self.clientes[cid].obtener, contador, version): cid
                   for cid in entrada["custodios"]}
        try:
            for futuro in as_completed(futuros):
                cid = futuros[futuro]
                try:
                    participaciones.append(futuro.result())
                except CustodioNoDisponible as ex:
                    fallos[cid] = str(ex)
                    continue
                if len(participaciones) < k:
                    continue
                try:
                    kek, usados, sospechosos = reparto.reconstruir_verificada(participaciones, k, vc, contador, version)
                except ValueError:
                    continue                  # alguna participación es falsa: se espera a otra
                pendientes = [futuros[f] for f in futuros if not f.done()]
                return kek, {"indices_usados": usados, "sospechosos": sospechosos, "fallos": fallos,
                             "sin_esperar": pendientes}
        finally:
            # No se espera a los custodios lentos o caídos (sus respuestas se descartan).
            ejecutor.shutdown(wait=False, cancel_futures=True)
        raise RuntimeError(f"no se pudo reconstruir la KEK de {contador}: "
                           f"{len(participaciones)} participaciones, fallos {fallos}")

    def renovar(self, contador, rotar_kek=False, ip=None, sesion=None, estrategia="paralela", suite=0):
        """Renueva EK y AK (y la KEK si rotar_kek) del contador. Devuelve las métricas de la operación.

        contador: identificador en la custodia (id_custodia: el LDN, con «-s2» para la KEK de la Suite 2).
        sesion: función que abre la sesión DLMS con el cliente 4 (por defecto, la placa real con
        la librería del contador); las pruebas sin placa pasan un contador simulado.
        """
        placa_real = sesion is None
        if placa_real:
            sesion = (lambda: Contador(4, suite=suite)) if ip is None else (lambda: Contador(4, ip=ip, suite=suite))
        self._reiniciar_metricas()
        entrada = self.registro()[contador]
        nuevas = claves_headend.nuevas_aleatorias(("ek", "ak", "kek") if rotar_kek else ("ek", "ak"), suite)
        version_nueva = entrada["version"] + 1
        t0 = time.perf_counter()
        kek, detalle = self.obtener_kek(contador, estrategia)
        t_reconstruida = time.perf_counter()
        # La KEK solo hace falta para envolver las claves nuevas, que es un cálculo local:
        # se borra ANTES de abrir la sesión DLMS (la ventana de exposición no incluye la red).
        try:
            envueltas = Contador.envolver(nuevas, kek)
        finally:
            reparto.borrar(kek)
            t_borrada = time.perf_counter()
        try:
            if rotar_kek:
                # Las participaciones de la KEK nueva quedan pendientes ANTES de cambiarla en el contador.
                vc_nuevo = self._repartir(contador, nuevas["kek"], version_nueva, entrada["k"], entrada["custodios"])
            t_key_transfer = time.perf_counter()
            with sesion() as c:
                c.key_transfer(nuevas, motivo="servicio de renovación" + (" (con KEK)" if rotar_kek else ""),
                               envueltas=envueltas)
            t_fin_kt = time.perf_counter()
        except Exception:
            if rotar_kek:
                for cid in entrada["custodios"]:
                    try:
                        self.clientes[cid].descartar(contador, version_nueva)
                    except CustodioNoDisponible:
                        pass
            raise
        if rotar_kek:
            # El contador ya usa la KEK nueva: el registro pasa a la versión nueva pase lo que pase.
            self._confirmar_en_todos(contador, entrada, version_nueva, vc_nuevo)
            # Solo con la placa real: una rotación simulada no debe tocar la copia de laboratorio.
            laboratorio = claves_headend.kek_laboratorio_de(contador_de_ip(ip) if ip else "contador1", suite)
            if placa_real and laboratorio.exists():
                claves_headend.actualizar_kek_laboratorio(nuevas["kek"], f"rotación v{version_nueva} (servicio de renovación)",
                                                          laboratorio)
        return {
            "contador": contador,
            "rotar_kek": rotar_kek,
            "estrategia": estrategia,
            "version_kek": version_nueva if rotar_kek else entrada["version"],
            "obtener_participaciones_ms": (t_reconstruida - t0) * 1000,
            "key_transfer_ms": (t_fin_kt - t_key_transfer) * 1000,
            "ventana_exposicion_kek_ms": (t_borrada - t_reconstruida) * 1000,
            "total_ms": (time.perf_counter() - t0) * 1000,
            **self._metricas_comunicacion(),
            **detalle,
        }
