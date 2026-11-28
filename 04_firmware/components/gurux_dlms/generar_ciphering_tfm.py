"""Genera ciphering_tfm.c: copia de ciphering.c de GuruxDLMS.c con el AES-GCM delegado en mbedTLS.

Uso (desde la raíz del repositorio):
    python 04_firmware/components/gurux_dlms/generar_ciphering_tfm.py
    git diff --no-index 04_firmware/external/GuruxDLMS.c/development/src/ciphering.c ^
        04_firmware/components/gurux_dlms/ciphering_tfm.c > 04_firmware/components/gurux_dlms/ciphering_tfm.patch
Volver a ejecutarlo si se actualiza el submódulo de Gurux y comprobar después las pruebas.
"""
from pathlib import Path

raiz = Path(__file__).resolve().parents[2]   # 04_firmware
original = (raiz / "external/GuruxDLMS.c/development/src/ciphering.c").read_text(encoding="utf-8")

inicio = original.index("static int gxgcm_getTag(")
fin = original.index("void cip_init(ciphering* target)")

nueva = r'''/*
 * TFM: etiqueta GCM calculada con mbedTLS (parche de ciphering.c, ver components/gurux_dlms/README).
 * La función original calculaba GHASH bit a bit por software: con el AES de bloque por hardware,
 * cifrar 256 B costaba unos 3 ms, frente a 0,15 ms de mbedTLS. Se calcula la misma etiqueta
 * estándar de GCM (truncada a 12 B), con IV = system title || invocation counter y como datos
 * autenticados el byte de control de seguridad y la clave de autenticación (y, en modo solo
 * autenticación, también el mensaje). En los otros modos, el mensaje ya está cifrado, así que se
 * autentica como texto cifrado (modo DECRYPT de mbedTLS, que calcula GHASH sobre la entrada).
 * Requiere DLMS_USE_AES_HARDWARE_SECURITY_MODULE: así Gurux pasa la clave sin expandir.
 */
static int gxgcm_getTag(
    const DLMS_SECURITY security,
    const DLMS_AES aes,
    DLMS_COUNT_TYPE type,
    const unsigned char* systemTitle,
    const uint32_t frameCounter,
    unsigned char* authenticationKey,
    const unsigned char tag,
    gxByteBuffer* value,
    gxByteBuffer* aTag,
    unsigned char* key)
{
    int ret;
    unsigned char keySize = AUTHENTICATION_KEY_SIZE(aes);
    unsigned char iv[12];
    unsigned char hash[16];
    uint32_t length = bb_available(value);
    unsigned char* data = value->data + value->position;
    memcpy(iv, systemTitle, 8);
    PUT32(iv + 8, frameCounter);
    mbedtls_gcm_context gcm;
    mbedtls_gcm_init(&gcm);
    ret = mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, key, keySize * 8);
    if (ret == 0)
    {
        if (security == DLMS_SECURITY_AUTHENTICATION)
        {
            //Authenticated data: security control byte || authentication key || plain text.
            unsigned char* aad = (unsigned char*)gxmalloc(1 + keySize + length);
            if (aad == NULL)
            {
                ret = -1;
            }
            else
            {
                aad[0] = tag;
                memcpy(aad + 1, authenticationKey, keySize);
                memcpy(aad + 1 + keySize, data, length);
                //ESP-IDF (MBEDTLS_GCM_ALT) rechaza punteros nulos aunque la longitud sea 0
                //(MBEDTLS_ERR_GCM_BAD_INPUT): se pasan búferes válidos sin datos.
                unsigned char none[1];
                ret = mbedtls_gcm_crypt_and_tag(&gcm, MBEDTLS_GCM_ENCRYPT, 0, iv, sizeof(iv),
                    aad, 1 + keySize + length, none, none, sizeof(hash), hash);
                gxfree(aad);
            }
        }
        else
        {
            //Authenticated data: security control byte || authentication key; cipher text: the message.
            unsigned char aad[33];
            unsigned char* scratch = (unsigned char*)gxmalloc(length != 0 ? length : 1);
            if (scratch == NULL)
            {
                ret = -1;
            }
            else
            {
                aad[0] = tag;
                memcpy(aad + 1, authenticationKey, keySize);
                ret = mbedtls_gcm_crypt_and_tag(&gcm, MBEDTLS_GCM_DECRYPT, length, iv, sizeof(iv),
                    aad, 1 + keySize, data, scratch, sizeof(hash), hash);
                gxfree(scratch);
            }
        }
    }
    mbedtls_gcm_free(&gcm);
    if (ret != 0)
    {
        return DLMS_ERROR_CODE_HARDWARE_FAULT;
    }
    if (type == DLMS_COUNT_TYPE_TAG)
    {
        aTag->size = 0;
    }
    return bb_set(aTag, hash, 12);
}

'''

cabecera = '''/*
 * TFM: copia de GuruxDLMS.c/development/src/ciphering.c (v9.0.2608.1701, licencia GPL v2) con dos
 * cambios: el AES-GCM calculado con mbedTLS y cip_decryptKey() con claves de 256 bits (Suite 2).
 * Se compila en lugar del original cuando CONFIG_TFM_GCM_MBEDTLS está activada. Diferencias
 * exactas: ciphering_tfm.patch.
 */
#ifndef DLMS_USE_AES_HARDWARE_SECURITY_MODULE
#error "ciphering_tfm.c necesita DLMS_USE_AES_HARDWARE_SECURITY_MODULE (CONFIG_TFM_AES_HARDWARE)"
#endif
#include "mbedtls/gcm.h"
#include "gxmem.h"
'''
ayudante = r"""
/*
 * TFM: cifrado y descifrado GCM completos con mbedTLS para los modos con cifrado (en una sola
 * llamada: sin el CTR bloque a bloque de Gurux ni un segundo recorrido para la etiqueta). Al
 * descifrar, mbedTLS comprueba la etiqueta en tiempo constante (el original usaba memcmp).
 */
static int tfm_gcmCrypt(
    const DLMS_SECURITY security,
    const DLMS_AES aes,
    const unsigned char tag,
    const unsigned char* systemTitle,
    const uint32_t frameCounter,
    unsigned char* authenticationKey,
    unsigned char* key,
    gxByteBuffer* input,
    unsigned char encrypt)
{
    int ret;
    unsigned char keySize = AUTHENTICATION_KEY_SIZE(aes);
    unsigned char iv[12];
    unsigned char aad[33];
    unsigned char gcmTag[16];
    uint32_t length = bb_available(input);
    unsigned char* data = input->data + input->position;
    memcpy(iv, systemTitle, 8);
    PUT32(iv + 8, frameCounter);
    aad[0] = tag;
    memcpy(aad + 1, authenticationKey, keySize);
    if (security == DLMS_SECURITY_AUTHENTICATION_ENCRYPTION && !encrypt)
    {
        if (length < 13)
        {
            return DLMS_ERROR_CODE_INVALID_PARAMETER;
        }
        length -= 12;
    }
    mbedtls_gcm_context gcm;
    mbedtls_gcm_init(&gcm);
    ret = mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, key, keySize * 8);
    if (ret == 0)
    {
        if (security == DLMS_SECURITY_ENCRYPTION)
        {
            //Only ciphering: the GCM key stream (counter from 2) without tag.
            ret = mbedtls_gcm_crypt_and_tag(&gcm, encrypt ? MBEDTLS_GCM_ENCRYPT : MBEDTLS_GCM_DECRYPT,
                length, iv, sizeof(iv), NULL, 0, data, data, sizeof(gcmTag), gcmTag);
        }
        else if (encrypt)
        {
            ret = mbedtls_gcm_crypt_and_tag(&gcm, MBEDTLS_GCM_ENCRYPT, length, iv, sizeof(iv),
                aad, 1 + keySize, data, data, 12, gcmTag);
            if (ret == 0)
            {
                ret = bb_set(input, gcmTag, 12);
            }
        }
        else
        {
            ret = mbedtls_gcm_auth_decrypt(&gcm, length, iv, sizeof(iv), aad, 1 + keySize,
                data + length, 12, data, data);
            if (ret == MBEDTLS_ERR_GCM_AUTH_FAILED)
            {
#ifdef DLMS_NOTIFY_AUTHENTICATION_ERROR
                svr_authenticationError();
#endif //DLMS_NOTIFY_AUTHENTICATION_ERROR
                mbedtls_gcm_free(&gcm);
                return DLMS_ERROR_CODE_INVALID_TAG;
            }
            if (ret == 0)
            {
                input->size -= 12;
            }
        }
    }
    mbedtls_gcm_free(&gcm);
    return ret == 0 ? 0 : DLMS_ERROR_CODE_HARDWARE_FAULT;
}

"""
icrypt = original.index("int cip_crypt(")
icrypt = original.rindex("#ifndef DLMS_IGNORE_MALLOC", 0, icrypt)
a = original.index("        case DLMS_SECURITY_ENCRYPTION:", icrypt)
b = original.index("        default:\n            ret = DLMS_ERROR_CODE_INVALID_PARAMETER;", icrypt)
casos = r"""        case DLMS_SECURITY_ENCRYPTION:
        case DLMS_SECURITY_AUTHENTICATION_ENCRYPTION:
            //TFM: GCM completo con mbedTLS (tfm_gcmCrypt). Al cifrar, el byte de control de
            //seguridad es el de la configuración; al descifrar, el recibido (como el original).
            ret = tfm_gcmCrypt(security, aes, encrypt ? GET_TAG(settings) : tag, systemTitle,
                frameCounter, settings->authenticationKey.data, key->data, input, encrypt);
            break;
"""
resultado = (cabecera + original[:inicio] + nueva + original[fin:icrypt] + ayudante +
             original[icrypt:a] + casos + original[b:])
resultado = resultado.replace('#include "../include/', '#include "')   # cabeceras desde INCLUDE_DIRS

# cip_decryptKey() del original solo desenvuelve claves de 128 bits con una KEK de 128 bits: la
# comprobación de parámetros exige bb_size(kek) == 16 y la salida se fija en 16 B, aunque la función
# calcula el algoritmo AES para KEK de 32 B. La Suite 2 envuelve claves de 256 bits con una KEK de
# 256 bits (iec62056-6-2, p. 107): solo se admiten las envolturas de una clave de 16 o 32 B
# (24 o 40 B, RFC 3394) y la salida tiene la longitud de la clave envuelta.
desenvoltura = [
    ("    if (kek == NULL || bb_size(kek) != 16 || bb_size(data) != n * 8 ||\n        output == NULL)",
     "    //TFM: KEK de 16 o 32 B y solo envolturas de una clave de 16 o 32 B (24 o 40 B).\n"
     "    if (kek == NULL || bb_size(data) != n * 8 ||\n"
     "        (bb_size(data) != 24 && bb_size(data) != 40) || output == NULL)"),
    ("    output->size = 16;\n",
     "    //TFM: la salida mide lo que la clave envuelta (16 o 32 B), no siempre 16 B.\n"
     "    output->size = bb_size(data) - sizeof(WRAP_IV);\n"),
]
for viejo, nuevo in desenvoltura:
    assert resultado.count(viejo) == 1, viejo
    resultado = resultado.replace(viejo, nuevo)
(raiz / "components/gurux_dlms/ciphering_tfm.c").write_text(resultado, encoding="utf-8", newline="\n")
print("ciphering_tfm.c generado:", len(resultado.splitlines()), "líneas")
