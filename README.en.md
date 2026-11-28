# Distributed key custody for DLMS/COSEM smart meters

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24633105.svg)](https://doi.org/10.5281/zenodo.24633105)

*Versión en español: [README.md](README.md).*

Code, tests and results of the Master's thesis "Quantum-threat-resilient confidentiality in DLMS/COSEM smart
meters through distributed key custody" (José Reyes Romero, Master's Degree in Telecommunication Engineering,
UNIR, 2026-2027). Code comments and documentation are in Spanish.

The work keeps consumption data confidential using symmetric-only cryptography (DLMS/COSEM Suite 0, AES-128, and
Suite 2 without its public-key mechanisms, AES-256) and splits each meter's master key among five custodians with
Shamir's secret sharing (3 of 5). The renewal service reconstructs the key only during a renewal and erases it
before opening the session with the meter, which needs no changes.

## Contents

| Folder | Contents | License |
|---|---|---|
| `04_firmware/` | Meter firmware (ESP32-S3, ESP-IDF 5.5, GuruxDLMS.c, mbedTLS) and energy meter firmware (INA219) | GPL v2 |
| `05_custodia/` | Custodians and renewal service (Python, Docker Compose) and their tests | MIT |
| `06_pruebas/` | DLMS/COSEM client, scripts for experiments E1 to E4 and the compromise scenarios, web interface (Streamlit), tests and energy setup | MIT |
| `07_resultados/` | Experimental data and plots | CC BY 4.0 |

See [LICENSES.md](LICENSES.md) for details.

## What is not published and what you need to provide

For security and privacy, the repository does not include keys, network settings or custodian data. Generate or
configure them before using the test bench:

- **Firmware:** Wi-Fi network, factory keys (EK, AK and KEK) and suite are set with
  `idf.py menuconfig` → "Contador TFM". Never commit the resulting `sdkconfig`.
- **Client:** meter keys go in `06_pruebas/claves/` (see the [example](06_pruebas/claves/README.md)), and board
  data (USB serial number, IP and MAC) in `06_pruebas/contador/placa.py`, which holds placeholders and a comment
  explaining how to obtain them.
- **Custodians:** `python 05_custodia/tfm_custodia.py iniciar` creates the pre-shared keys, the encrypted stores
  and their keys in `05_custodia/datos/`. Never commit that folder either.

The IP addresses (192.0.2.x, RFC 5737) and MAC addresses (02:00:...) shown in the code, documentation and
captures are examples that replace the author's network data. The traffic captures are anonymised (see their
[README](06_pruebas/capturas/README.md)).

## Reproducing the test bench

1. **Python environment:** `python -m venv .venv` and `.venv\Scripts\python -m pip install -r requirements.txt`.
2. **GuruxDLMS.c:** `git submodule update --init`. The submodule is pinned to commit `11a4fefe69b70452e00a8812a05ac97d99237c87`.
3. **Firmware:** with ESP-IDF 5.5, `idf.py -C 04_firmware menuconfig`, `build` and `flash` (see
   `04_firmware/README.md`).
4. **Custodians:** `tfm_custodia.py iniciar`, `docker compose -f 05_custodia/docker-compose.yml up -d --build` and
   `tfm_custodia.py repartir` (see `05_custodia/README.md`).
5. **Tests:** `python -m pytest 05_custodia/tests` (no board needed) and `python -m pytest 06_pruebas/tests`
   (meter on the network; `--placa contador2` for the second one).
6. **Experiments:** `06_pruebas/medir_e1.py`, `medir_e2*.py`, `medir_e3.py`, `medir_e4*.py` and
   `medir_energia.py`. The thesis results are in `07_resultados/`.
7. **Interface:** `streamlit run 06_pruebas/interfaz/app.py`.

## How to cite

Each version is archived in Zenodo. The DOI [10.5281/zenodo.24633105](https://doi.org/10.5281/zenodo.24633105) covers all versions and always
resolves to the latest one; each version also has its own DOI in Zenodo. In APA 7:

> Reyes Romero, J. (2026). *Custodia distribuida de claves para contadores DLMS/COSEM (código del TFM)*
> [Software]. Zenodo. https://doi.org/10.5281/zenodo.24633105

You can also use [CITATION.cff](CITATION.cff) or GitHub's "Cite this repository" button.
