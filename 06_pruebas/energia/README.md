# Medida de energía con el INA219

Montaje para medir el consumo del contador 1 con un INA219 y calcular la energía por operación (métrica de P3). El módulo que se usa es el de Soldered: los dos CJMCU-219 probados antes se descartaron (ver «Verificación del INA219 de Soldered»). La energía de E1 está medida desde el 26/11/2026 (ver «Energía por operación de E1»), así que ya no hace falta la opción B de estimarla con el tiempo y la hoja de datos.

Montaje definitivo en la protoboard: `esquema_protoboard_montaje.png` y la foto `../../01_memoria/figuras/fig_foto_montaje.jpg`. Los esquemas de este apartado son de la fase de diseño.

![Esquema de conexión](esquema_ina219_medidor.png)

El esquema se regenera con `.venv\Scripts\python 06_pruebas\energia\esquema_medidor.py`. El esquema anterior, con el sensor alimentado y leído por la propia placa medida, queda en `esquema_ina219.png` (`esquema_ina219.py`).

## Idea del montaje

Intervienen tres placas ESP32-S3-DevKitC-1 del mismo lote. Cada una va a un puerto USB del ordenador y solo por su conector **«UART»**.

| Placa | Función | COM · número de serie | IP |
|---|---|---|---|
| A · contador 1 | La que se mide | COM3 · SERIE_USB_PLACA_A | 192.0.2.10 |
| B · contador 2 | Segundo contador (E4, defensa) | COM4 · SERIE_USB_PLACA_B | 192.0.2.11 |
| C · medidor | Lee el INA219 y envía las medidas | COM5 · SERIE_USB_PLACA_C | no usa Wi-Fi |

- **Dónde se mide:** el INA219 mide la corriente por la caída de tensión en una resistencia de 0,1 Ω (el *shunt*). La resistencia se coloca en la línea **VBUS** del cable USB de la placa A.
- **Cómo se abre VBUS:** con dos placas adaptadoras USB-C. La 1 recibe el cable del ordenador y la 2 se enchufa directamente en la placa A. Entre sus cabeceras se unen GND, D+, D− y CC con cables Dupont, y VBUS pasa por el INA219. No hay que cortar nada, y la placa A sigue grabándose y comunicándose por COM3.
- **Quién lee el sensor:** la placa C. Lo alimenta desde su 3V3 y lo lee por I2C, así que ni el sensor ni su lectura cargan a la placa A, que es la que se mide.
- **Sincronización:** un cable de GPIO7 de A a GPIO10 de C (hasta el 25/11/2026, GPIO4 a GPIO4). A lo pone a 1 durante cada ráfaga de operaciones y C integra la energía solo en ese intervalo. Una GND común acompaña a la señal.

La guía de la placa indica tres formas de alimentarla, excluyentes entre sí: por los puertos USB, por el pin 5V o por el pin 3V3. En ninguna placa se conecta nada al pin 5V ni al puerto «USB» (el USB nativo).

## Material

| Pieza | Para qué | Notas |
|---|---|---|
| Módulo CJMCU-219 (INA219) | Sensor de corriente y tensión por I2C | *Shunt* R100 (0,1 Ω). Comprobar si lleva resistencias de *pull-up* en SDA y SCL (suelen ser de 10 kΩ); si no, el ESP32-S3 activa las internas. |
| 2 placas adaptadoras USB-C macho-hembra con pines soldados, paso de 2,54 mm | Abrir VBUS sin cortar nada | Se usa el conector hembra de una y el macho de la otra. Las de paso de 2 mm no sirven con cables Dupont. |
| Cables Dupont hembra-hembra | Unir las cabeceras de los adaptadores y las conexiones del INA219 y de la placa C | Unos 11. Cortos, de unos 20 cm: por D+ y D− pasan los datos USB. |
| Cable USB-A a USB-C (o C a C) | Ordenador → adaptador 1 | — |

## Conexiones

**Entre las cabeceras de los dos adaptadores:**

| Adaptador 1 (ordenador) | Adaptador 2 (placa A) |
|---|---|
| GND | GND |
| D+ | D+ |
| D− | D− |
| A5 (CC1) | A5 (CC1) |
| VCC → **VIN+** del INA219 | **VIN−** del INA219 → VCC |

**INA219 y sincronización:**

La serigrafía de la placa da el **número de GPIO**, no la posición en la tira: SDA va al pin marcado «5», que es el 5.º de J1, pero la marca de C va al marcado «10», que es el 16.º. El 13/11/2026 SDA estuvo en un pin equivocado y el sensor no respondía.

Montaje de la protoboard (`esquema_protoboard_montaje.png`, desde el 25/11/2026). El INA219 de Soldered se conecta con su cable easyC, cuyos extremos son Dupont hembra: en la protoboard se pincha antes un pin macho.

| Desde (serigrafía · posición) | Hacia |
|---|---|
| Placa C «3V3» · J1 pin 1 (fila 42) | INA219 VCC (cable rojo) |
| Línea central − (masa común de A y C) | INA219 GND (cable negro) |
| Placa C «5» (GPIO5) · J1 pin 5 (fila 46) | INA219 SDA (cable azul) |
| Placa C «6» (GPIO6) · J1 pin 6 (fila 47) | INA219 SCL (cable amarillo) |
| Placa A «7» (GPIO7) · J1 pin 7 (fila 57) | Placa C «10» (GPIO10) · J1 pin 16 (fila 57) |
| Placa A «G» · J1 pin 22 y placa C «G» · J1 pin 22 | Línea central − |

Antes de este montaje, el INA219 iba en SDA GPIO8 (J1 pin 12) y SCL GPIO9 (J1 pin 15), y la marca en GPIO4 de las dos placas. Con esos pines se hicieron las pruebas del 13 y el 19/11/2026.

## Pines de cada elemento

**ESP32-S3-DevKitC-1 v1.1** (las tres placas; `03_normas/hardware/ESP32-S3-DevKitC-1_v1.1_user_guide.html`, tablas J1 y J3; comprobado el 19/11/2026). Con el USB hacia abajo, J1 es la tira que empieza por 3V3.

| Señal | Serigrafía | Posición |
|---|---|---|
| 3,3 V | 3V3 | J1 pines 1 y 2 |
| GPIO5 (SDA, placa C) | 5 | J1 pin 5 |
| GPIO6 (SCL, placa C) | 6 | J1 pin 6 |
| GPIO7 (marca de la ráfaga, placa A) | 7 | J1 pin 7 |
| GPIO10 (marca de la ráfaga, placa C) | 10 | J1 pin 16 |
| GPIO4, GPIO8, GPIO9 (pines anteriores) | 4, 8, 9 | J1 pines 4, 12 y 15 |
| 5 V (no se usa: alimentar por aquí y por USB a la vez no está permitido) | 5V | J1 pin 21 |
| GND | G | J1 pin 22; J3 pines 1, 21 y 22 |
| LED RGB WS2812 | — | GPIO48 en estas placas (la guía dice GPIO38) |

**CJMCU-219** (módulos ya probados): fila de pines VCC, GND, SCL, SDA, VIN−, VIN+ y bornera de tornillo con VIN+ y VIN− (son los mismos puntos que los pines). Shunt R100 (0,1 Ω), pull-ups de unos 10 kΩ (medidas el 13/11/2026), dirección 0x40. El orden físico de la fila cambia entre fabricantes: guiarse por la serigrafía.

**Soldered INA219 breakout** (recibido el 25/11/2026, ref. 333066; [docs.soldered.com/ina219/hardware](https://docs.soldered.com/ina219/hardware/), consultado el 19/11/2026):
- Agujeros del borde GND, VCC, SDA y SCL, y dos conectores easyC (Qwiic) iguales para encadenar sensores. Cable comprobado con el polímetro el 25/11/2026: negro GND, rojo VCC, azul SDA y amarillo SCL. Con el cable no hace falta soldar la tira de pines.
- La corriente medida entra por IN+ y sale por IN− (equivalen a VIN+ y VIN−), en la bornera de resorte: se pulsa la pestaña, se mete el cable pelado 8–10 mm y se suelta. Con la serigrafía al derecho, IN− queda a la izquierda e IN+ a la derecha; en la protoboard el módulo va girado 180° (bornera abajo, IN+ a la izquierda).
- VCC admite 3,3 V y 5 V (lleva regulador); la lógica es de 3,3 V. Se alimenta desde el 3V3 de la placa C.
- Dirección: 0x40 con A0 y A1 abiertos (de fábrica); 0x41 con A0 puenteado, 0x44 con A1 y 0x45 con los dos.
- JP1, cerrado de fábrica, conecta las pull-ups de SDA y SCL a VCC. La página no da su valor; en las fotos aparecen marcadas «103» (10 kΩ). Medirlas al recibirlo.
- Shunt: R100 (0,1 Ω), comprobado en el módulo recibido.

**Placas adaptadoras USB-C** (pendientes): sus cabeceras sacan VBUS (VCC), GND, D+, D− y CC; la serigrafía y el número de pines dependen del modelo. Al recibirlas, apuntar aquí qué pin es cada uno.

- **Dirección I2C 0x40:** A0 y A1 a GND (tabla 1 de la hoja de datos), que es como viene el módulo.
- **Pines elegidos:** GPIO5, GPIO6, GPIO7 y GPIO10 (y los anteriores GPIO4, GPIO8 y GPIO9) no son pines de arranque (*strapping*) y no los usa la PSRAM (IO35–IO37), el USB nativo (IO19–IO20) ni la UART0 (IO43–IO44).
- **VCC de la placa adaptadora:** es VBUS, los 5 V del USB. **VIN+ va al lado del ordenador**; si se invierten VIN+ y VIN−, la corriente sale negativa.
- **Orientación del conector:** la cabecera de los adaptadores solo saca D+ y D− de una cara del conector (la «A»). Si al conectar no aparece COM3, se da la vuelta al conector USB-C del cable en el adaptador 1. La alimentación funciona igual en las dos orientaciones.

## Distribución en la protoboard

**Elegida (20/11/2026, colocación actual del 28/11/2026):** `esquema_protoboard_montaje.png` (genera `esquema_protoboard_montaje.py`), comprobado con la foto del montaje (`01_memoria/figuras/foto_montaje_2026-11-28.jpg`; la del 26/11 es `foto_montaje.jpg`). C y A arriba con la marca en GPIO7 de A → GPIO10 de C (fila 57); B bajo C, en el bloque izquierdo; en el bloque derecho, el adaptador 2 bajo A, el INA219 de Soldered girado 90° (bornera hacia fuera, IN− arriba e IN+ abajo) y el adaptador 1 abajo. Los colores del cable easyC son los reales; sube por el hueco central, junto a B, sin pasar sobre su antena.

**Antenas (28/11/2026):** con el mazo de cables de datos entre los adaptadores sobre la antena de B, B perdía la Wi-Fi (bcn_timeout y reconexiones cada pocos segundos, RSSI −49 dBm frente a −28 dBm de A) y no sincronizaba la hora. Al separar A y B y apartar los cables, quedó estable (un minuto sin desconexiones y 30 de 30 pings). C no activa la radio, así que estar cerca de B no le afecta. Regla: ningún cable sobre la antena de una placa (el extremo del módulo sin componentes). En el plano los cables van en tramos rectos. Para VBUS se usan Dupont macho-hembra cortados (el extremo pelado a la bornera) y para unir las GND de los adaptadores, un Dupont hembra-hembra. Los programas usan ya estos pines (`Kconfig.projbuild` del firmware y del medidor).

Tres propuestas anteriores, del 19/11/2026, para la protoboard EIC-104-1 (dos bloques de 63 filas y tres pares de líneas de alimentación continuas). En todas, cada ESP32 deja libre una sola columna junto a una de sus tiras, así que va un cable por agujero.

| Plano | Disposición | Pines que cambian | Cruces |
|---|---|---|---|
| `esquema_protoboard.png` | A y C abajo; adaptadores e INA219 fuera, bajo el borde | A: marca GPIO21 (J3-18). C: marca GPIO12, SDA GPIO13, SCL GPIO14 | ninguno, pero las piezas quedan fuera de la placa |
| `esquema_protoboard_opcion1.png` | A arriba con el USB hacia el hueco central; adaptadores e INA219 encima | A: marca GPIO21 (J3-18). C: SDA GPIO5, SCL GPIO6 | los dos cables de VBUS cruzan el de la marca |
| `esquema_protoboard_c_arriba.png` | C (girada) y A arriba con sus J1 enfrentadas; INA219 bajo C y adaptadores bajo A, encima de la placa | A: marca GPIO13 (J1-19). C: SDA GPIO5, SCL GPIO6 | ninguno (preferida) |

Los pines nuevos no son de arranque, JTAG, USB, UART0 ni PSRAM (hoja de datos del ESP32-S3, apdo. 2.3.5). Los adaptadores y el INA219 se apoyan sobre agujeros que no se usan y se sujetan con masilla adhesiva reutilizable o velcro adhesivo. Para el VBUS hacia la bornera de palanca del INA219, un Dupont hembra cortado por la mitad y pelado.

## Qué se mide y cómo

- **Qué incluye la medida:** la corriente de toda la placa A a 5 V, es decir, el módulo ESP32-S3, el regulador de 3,3 V, el puente USB-UART CH343 y el LED. La placa no tiene un punto para medir solo el módulo.
- **Cómo se descuentan los consumos fijos:** con una medida diferencial. Se mide la potencia media durante una ráfaga de N operaciones iguales y durante una ráfaga de espera activa (la CPU ocupada sin cifrar) de 1 s. La energía por operación es (P_ráfaga − P_espera) · t_ráfaga / N. Los consumos fijos se cancelan en la resta. Se mide también una ráfaga de reposo (CPU dormida) como consumo base del sistema.
- **Por qué hacen falta ráfagas:** cada conversión de 12 bits del INA219 tarda 532 µs, más que un cifrado (unos 155 µs). No puede ver una operación suelta, pero sí la media de muchas.
- **Configuración del INA219** (`04_firmware/medidor/main/medidor.c`):
  - ganancia del amplificador /2: ±80 mV de fondo de escala, unos 800 mA con 0,1 Ω, suficiente para los picos de la transmisión Wi-Fi;
  - conversión de 12 bits sin promediar (532 µs), en modo continuo de *shunt* y bus: el promedio se hace sobre los cientos de muestras de cada ráfaga;
  - resolución de 10 µV en el *shunt*, equivalente a 0,1 mA.

## Antes de conectar

1. Montar todo con el cable del adaptador 1 **desconectado** del ordenador.
2. Comprobar con un polímetro, en cada adaptador, que el pin D+ de la cabecera conecta con el conector que se va a usar.
3. Comprobar que entre el VCC de los dos adaptadores solo hay continuidad a través del INA219, con unos 0,1 Ω, y que no la hay entre VCC y GND.
4. Conectar y comprobar que la placa A arranca y aparece COM3.
5. Programas: el medidor (placa C) lleva `04_firmware/medidor` (proyecto ESP-IDF propio: `idf.py -C 04_firmware/medidor -p COM5 flash`); el contador, el firmware normal con `CONFIG_TFM_ENERGIA` activada (y `CONFIG_TFM_LED` desactivada al medir). Se lanza con `.venv\Scripts\python 06_pruebas\medir_energia.py`, que reinicia las dos placas, empareja las ráfagas y calcula la energía por operación. Después, desactivar `CONFIG_TFM_ENERGIA`.

## Verificación del INA219 de Soldered (25/11/2026)

Montaje de `esquema_prueba_soldered.png`, ya con los pines definitivos (SDA GPIO5, SCL GPIO6) y el medidor grabado en la placa C: 3V3 de C (J1-2) → IN+ → shunt → IN− → resistencia de 100 Ω → GND. El medidor responde con 100 de 100 lecturas I2C correctas sin el sondeo previo. Lecturas de las líneas MON frente al polímetro:

| Medida | Polímetro | INA219 | Diferencia |
|---|---|---|---|
| Tensión del bus (IN− a GND) | 3,28 V | 3,276–3,280 V | < 0,2 % |
| Corriente (polímetro en serie, en mA) | 32,3 mA | 32,2–32,4 mA | < 0,5 % |

Sin el polímetro en serie, el INA219 da 33,0–33,1 mA (3,28 V / 33 mA ≈ 99 Ω, coherente con la resistencia). Los dos módulos CJMCU-219 anteriores leían un 24 % por debajo en las dos magnitudes. El módulo de Soldered no necesita calibración y es el que se usa para medir la energía de E1.

Con el montaje completo (26/11/2026), al retirar el cable de IN+ la placa A se apaga (desaparece COM3) y el INA219 marca unos 0 mA: toda la alimentación de A pasa por el sensor. La tensión residual de unos 0,64 V que queda en el bus llega por las líneas de datos USB y no da corriente.

## Energía por operación de E1 (26/11/2026)

Campaña con `medir_energia.py`: 30 rondas de 6 ráfagas (reposo, espera activa y las cuatro variantes de cifrado), 5 000 cifrados de 256 bytes por ráfaga, placa A con `CONFIG_TFM_ENERGIA` y el LED desactivado. Las 180 ráfagas se emparejan; la duración medida por C difiere de la de A entre 4 y 12 µs, sin errores I2C ni lecturas descartadas.

| Variante | Energía por cifrado, mediana [IC 95 %] | Tiempo por cifrado | Potencia en la ráfaga |
|---|---|---|---|
| mbedTLS, AES-128 | 6,451 µJ [6,434–6,459] | 154,32 µs | 382,5 mW |
| mbedTLS, AES-256 | 6,557 µJ [6,546–6,578] | 157,62 µs | 382,3 mW |
| Gurux, Suite 0 (AES-128) | 8,788 µJ [8,770–8,807] | 218,26 µs | 381,0 mW |
| Gurux, Suite 2 (AES-256) | 9,229 µJ [9,207–9,239] | 228,36 µs | 381,2 mW |

Potencia de referencia de la placa: 234,2 mW en reposo y 340,7 mW en espera activa, a unos 4,96 V. AES-256 cuesta un 1,6 % más de energía con mbedTLS y un 5,0 % más por la vía de Gurux (0,44 µJ por mensaje), casi lo mismo que aumenta el tiempo. Datos: `07_resultados/2026-11-26_e1_energia.csv` y `2026-11-26_e1_energia_resumen.csv`.

La primera campaña de ese día se emparejó mal: el script leía las líneas del contador desde antes de reiniciarlo y recogió una de la tanda anterior. `medir_energia.py` solo cuenta ahora las ráfagas posteriores al último `EN,INICIO` de A y descarta lo que el medidor registre al reiniciarla.

## Prueba de sincronización (08/11/2026, sin INA219)

Con solo GPIO4 y GND unidos entre A y C, 3 rondas de 6 ráfagas: 18 de 18 emparejadas, y la duración medida por el medidor coincide con la del contador con 4–15 µs de diferencia en ráfagas de 0,8–1,1 s (< 0,002 %). Tiempo por cifrado en las ráfagas: 155,3 / 158,6 µs (mbedTLS 128 / 256) y 216,0 / 226,1 µs (Gurux, Suite 0 / 2), coherentes con E1. Datos: `07_resultados/2026-11-08_e1_energia_sincronizacion.csv`.
