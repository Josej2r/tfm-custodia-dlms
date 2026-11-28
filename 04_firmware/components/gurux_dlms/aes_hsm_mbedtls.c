/*
 * Cifrado AES de bloque para GuruxDLMS.c con el acelerador del ESP32-S3 (TFM).
 *
 * Con DLMS_USE_AES_HARDWARE_SECURITY_MODULE definida (opción CONFIG_TFM_AES_HARDWARE del menú
 * «Contador TFM»), Gurux no usa su AES por software (gxaes.c) y llama a estas dos funciones para
 * cada bloque de 16 B: el contador del modo CTR y la subclave H de GCM, y el AES del key wrap.
 * Se implementan con mbedTLS, que en el ESP32-S3 usa el acelerador AES (CONFIG_MBEDTLS_HARDWARE_AES).
 * La multiplicación de GHASH de GCM sigue haciéndola Gurux por software: el enganche solo cubre AES.
 *
 * Archivo propio del TFM dentro del componente: no modifica la librería. Licencia GPL v2, como Gurux.
 */
#include <string.h>
#include "mbedtls/aes.h"
#include "ciphering.h"
#include "bytebuffer.h"
#include "errorcodes.h"

#ifdef DLMS_USE_AES_HARDWARE_SECURITY_MODULE

static int aesBlock(int mode, const DLMS_AES aes, gxByteBuffer *data, gxByteBuffer *secret, gxByteBuffer *output)
{
    unsigned char keySize = aes == DLMS_AES_128 ? 16 : 32;
    unsigned char key[32] = {0};
    unsigned char block[16] = {0};
    unsigned char result[16];
    if (secret->size == 0 || secret->size > keySize || data->size == 0 || data->size > 16)
    {
        return DLMS_ERROR_CODE_INVALID_PARAMETER;
    }
    memcpy(key, secret->data, secret->size);   // como gxaes: la clave corta se rellena con ceros
    memcpy(block, data->data, data->size);
    mbedtls_aes_context ctx;
    mbedtls_aes_init(&ctx);
    int ret = mode == MBEDTLS_AES_ENCRYPT ? mbedtls_aes_setkey_enc(&ctx, key, keySize * 8)
                                          : mbedtls_aes_setkey_dec(&ctx, key, keySize * 8);
    if (ret == 0)
    {
        ret = mbedtls_aes_crypt_ecb(&ctx, mode, block, result);
    }
    mbedtls_aes_free(&ctx);
    memset(key, 0, sizeof(key));
    if (ret != 0)
    {
        return DLMS_ERROR_CODE_HARDWARE_FAULT;
    }
    if (data == output)
    {
        memcpy(output->data, result, 16);       // cifrado en el mismo búfer, como gxaes
        return 0;
    }
    return bb_set(output, result, 16);          // se añade al final del búfer de salida
}

int gx_hsmAesEncrypt(const DLMS_AES aes, gxByteBuffer *data, gxByteBuffer *secret, gxByteBuffer *output)
{
    return aesBlock(MBEDTLS_AES_ENCRYPT, aes, data, secret, output);
}

int gx_hsmAesDecrypt(const DLMS_AES aes, gxByteBuffer *data, gxByteBuffer *secret, gxByteBuffer *output)
{
    return aesBlock(MBEDTLS_AES_DECRYPT, aes, data, secret, output);
}

#endif // DLMS_USE_AES_HARDWARE_SECURITY_MODULE
