# Custodia distribuida de claves para contadores DLMS/COSEM

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24633105.svg)](https://doi.org/10.5281/zenodo.24633105)

*English version: [README.en.md](README.en.md).*

Código, pruebas y resultados del Trabajo Fin de Máster «Confidencialidad resiliente a la amenaza cuántica en
contadores inteligentes DLMS/COSEM mediante custodia distribuida de claves» (José Reyes Romero, Máster
Universitario en Ingeniería de Telecomunicación, UNIR, 2026-2027).

El trabajo mantiene la confidencialidad de los datos de consumo con criptografía solo simétrica (DLMS/COSEM
Suite 0, AES-128, y Suite 2 sin sus mecanismos de clave pública, AES-256) y reparte la clave maestra de cada
contador entre cinco custodios con el esquema de Shamir (3 de 5). El servicio de renovación reconstruye la clave
solo durante la renovación y la borra antes de abrir la sesión con el contador, que no necesita ningún cambio.

## Contenido

| Carpeta | Qué contiene | Licencia |
|---|---|---|
| `04_firmware/` | Firmware del contador (ESP32-S3, ESP-IDF 5.5, GuruxDLMS.c, mbedTLS) y del medidor de energía (INA219) | GPL v2 |
| `05_custodia/` | Custodios y servicio de renovación (Python, Docker Compose) y sus pruebas | MIT |
| `06_pruebas/` | Cliente DLMS/COSEM, scripts de los experimentos E1 a E4 y de los escenarios, interfaz web (Streamlit), pruebas y montaje de energía | MIT |
| `07_resultados/` | Datos y gráficas de los experimentos | CC BY 4.0 |

Ver [LICENSES.md](LICENSES.md) para el detalle de las licencias.

## Qué no se publica y qué hay que poner

Por seguridad y privacidad, el repositorio no incluye las claves, la configuración de la red ni los datos de los
custodios. Hay que generarlos o configurarlos antes de usar el banco de pruebas:

- **Firmware:** la red Wi-Fi, las claves de fábrica (EK, AK y KEK) y la suite se configuran con
  `idf.py menuconfig` → «Contador TFM». El archivo resultante, `sdkconfig`, no debe subirse nunca.
- **Cliente:** las claves del contador van en `06_pruebas/claves/` (ver el [ejemplo](06_pruebas/claves/README.md)),
  y los datos de las placas (número de serie USB, IP y MAC), en `06_pruebas/contador/placa.py`, que lleva
  marcadores y un comentario que explica cómo obtenerlos.
- **Custodios:** `python 05_custodia/tfm_custodia.py iniciar` crea en `05_custodia/datos/` las claves
  pre-compartidas, los almacenes cifrados y sus claves. Esa carpeta tampoco se sube.

Las IP (192.0.2.x, RFC 5737) y las MAC (02:00:...) que aparecen en el código, la documentación y las capturas son
de ejemplo: sustituyen a las de la red del autor. Las capturas de tráfico están anonimizadas (ver su
[README](06_pruebas/capturas/README.md)).

## Reproducir el banco de pruebas

1. **Entorno Python:** `python -m venv .venv` y `.venv\Scripts\python -m pip install -r requirements.txt`.
2. **GuruxDLMS.c:** `git submodule update --init`. El submódulo está fijado en el commit `11a4fefe69b70452e00a8812a05ac97d99237c87`.
3. **Firmware:** con ESP-IDF 5.5, `idf.py -C 04_firmware menuconfig`, `build` y `flash` (ver
   `04_firmware/README.md`).
4. **Custodios:** `tfm_custodia.py iniciar`, `docker compose -f 05_custodia/docker-compose.yml up -d --build` y
   `tfm_custodia.py repartir` (ver `05_custodia/README.md`).
5. **Pruebas:** `python -m pytest 05_custodia/tests` (sin placa) y `python -m pytest 06_pruebas/tests` (con el
   contador en la red; `--placa contador2` para el segundo).
6. **Experimentos:** `06_pruebas/medir_e1.py`, `medir_e2*.py`, `medir_e3.py`, `medir_e4*.py` y `medir_energia.py`.
   Los resultados del trabajo están en `07_resultados/`.
7. **Interfaz:** `streamlit run 06_pruebas/interfaz/app.py`.

## Cómo citar

Cada versión está archivada en Zenodo. El DOI [10.5281/zenodo.24633105](https://doi.org/10.5281/zenodo.24633105) agrupa todas las versiones y
remite siempre a la más reciente; cada versión tiene además su propio DOI en Zenodo. En APA 7:

> Reyes Romero, J. (2026). *Custodia distribuida de claves para contadores DLMS/COSEM (código del TFM)*
> [Software]. Zenodo. https://doi.org/10.5281/zenodo.24633105

También puede usarse [CITATION.cff](CITATION.cff) o el botón «Cite this repository» de GitHub.
