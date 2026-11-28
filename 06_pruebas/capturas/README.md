# Capturas de tráfico (anonimizadas) / Traffic captures (anonymised)

Capturas del tráfico DLMS/COSEM entre el cliente y el contador de laboratorio, y del canal entre el servicio de
renovación y los custodios (127.0.0.1). Se usan en el experimento E3 (tamaño de las APDU) y en los escenarios de
compromiso.

**Están anonimizadas:** las direcciones IP y MAC de la red del autor se han sustituido por direcciones de
documentación (192.0.2.x, RFC 5737) y locales (02:00:...), con las sumas de comprobación recalculadas, y se han
quitado los metadatos del equipo de captura (sistema, hardware, interfaz y filtro). El contenido DLMS no se ha
modificado: incluye el *system title* del contador de laboratorio, que se deriva de la MAC de la placa, porque
cambiarlo invalidaría la autenticación GCM de los mensajes. Las APDU cifradas no se pueden descifrar sin las claves
del laboratorio, que no se publican.

**Anonymised:** the IP and MAC addresses of the author's network were replaced by documentation (192.0.2.x,
RFC 5737) and locally administered (02:00:...) addresses, with recomputed checksums, and the capture host metadata
(OS, hardware, interface and filter) was removed. The DLMS payload is unchanged: it includes the laboratory
meter's system title, derived from the board's MAC, because changing it would break the GCM authentication. The
encrypted APDUs cannot be decrypted without the laboratory keys, which are not published.
