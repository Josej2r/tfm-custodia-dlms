"""Estadísticos de las medidas del TFM (apartado 3.2.3).

De cada serie de medidas se dan la media, la desviación típica, el intervalo de confianza del 95 %
de la media con la t de Student (hoefler2015, p. 4), la mediana con su intervalo de confianza no
paramétrico (leboudec2010, p. 36), los percentiles 5 y 95 y la prueba de normalidad de Shapiro-Wilk
(hoefler2015, pp. 4-5). También el número de repeticiones que haría falta, según la tanda piloto,
para que la mitad del intervalo de la media no supere el 5 % de la media (nist-ehandbook, 7.2.2.2).

Relación con el resto: no usa la red ni la placa. La usan medir_e1.py, medir_e4.py y
medir_energia.py para los archivos *_resumen.csv de 07_resultados.
"""

import math

import numpy as np
from scipy import stats

NIVEL = 0.95
PILOTO = 30
PRECISION = 0.05            # mitad del IC de la media, como fracción de la media
MAX_SHAPIRO = 5000          # scipy advierte de que el p-valor es aproximado por encima de 5000


def ic_media(x, nivel=NIVEL):
    """Intervalo de confianza de la media con la t de Student: x̄ ± t(n-1) s/√n."""
    n = len(x)
    media, s = float(np.mean(x)), float(np.std(x, ddof=1))
    t = stats.t.ppf((1 + nivel) / 2, n - 1)
    return float(media - t * s / math.sqrt(n)), float(media + t * s / math.sqrt(n))


def ic_mediana(x, nivel=NIVEL):
    """Intervalo de confianza de la mediana con los estadísticos de orden (aproximación normal
    de la binomial, válida para n grande): rangos ⌊n/2 − z√n/2⌋ y ⌈1 + n/2 + z√n/2⌉."""
    ordenados = np.sort(x)
    n = len(ordenados)
    z = stats.norm.ppf((1 + nivel) / 2)
    j = max(1, math.floor(n / 2 - z * math.sqrt(n) / 2))
    k = min(n, math.ceil(1 + n / 2 + z * math.sqrt(n) / 2))
    return float(ordenados[j - 1]), float(ordenados[k - 1])


def repeticiones_necesarias(piloto, precision=PRECISION, nivel=NIVEL):
    """Repeticiones para que la mitad del IC de la media sea ≤ precision · media, estimadas con la
    desviación típica de la tanda piloto (nist-ehandbook, 7.2.2.2, con la t de Student)."""
    n0 = len(piloto)
    media, s = float(np.mean(piloto)), float(np.std(piloto, ddof=1))
    t = stats.t.ppf((1 + nivel) / 2, n0 - 1)
    return max(n0, math.ceil((t * s / (precision * media)) ** 2))


def resumen(x, semilla=0):
    """Diccionario con todos los estadísticos de una serie de medidas."""
    x = np.asarray(x, dtype=float)
    muestra = x if len(x) <= MAX_SHAPIRO else np.random.default_rng(semilla).choice(x, MAX_SHAPIRO, replace=False)
    shapiro = stats.shapiro(muestra)
    a, b = ic_media(x)
    ma, mb = ic_mediana(x)
    return {
        "n": len(x),
        "media": float(np.mean(x)),
        "desv_tipica": float(np.std(x, ddof=1)),
        "ic95_media_inf": a,
        "ic95_media_sup": b,
        "mediana": float(np.median(x)),
        "ic95_mediana_inf": ma,
        "ic95_mediana_sup": mb,
        "p5": float(np.percentile(x, 5)),
        "p95": float(np.percentile(x, 95)),
        "minimo": float(np.min(x)),
        "maximo": float(np.max(x)),
        "shapiro_W": float(shapiro.statistic),
        "shapiro_p": float(shapiro.pvalue),
        "normal": bool(shapiro.pvalue >= 0.05),
        "n_necesario_piloto": repeticiones_necesarias(x[:PILOTO]),
    }
