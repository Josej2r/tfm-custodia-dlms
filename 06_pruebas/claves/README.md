# Claves del cliente / Client keys

Esta carpeta guarda, fuera de Git, las claves de cada contador que usa el cliente (*head-end*):
`claves_local.json` (contador 1, Suite 0), `claves_local_s2.json` (Suite 2) y `claves_<contador>.json` para los
demás. Se generan con `python 06_pruebas/tfm.py claves generar`, y las mismas claves deben configurarse en el
firmware (`idf.py menuconfig` → «Contador TFM»). El formato está en
[claves_local.ejemplo.json](claves_local.ejemplo.json); los valores son marcadores, no claves reales.
Cuando la clave maestra (KEK) se reparte entre los custodios, desaparece de este archivo.

This folder keeps, outside Git, the per-meter keys used by the client (head-end). They are generated with
`python 06_pruebas/tfm.py claves generar`, and the same keys must be set in the firmware. See the format in the
example file; its values are placeholders, not real keys. Once the master key (KEK) is split among the
custodians, it is removed from this file.
