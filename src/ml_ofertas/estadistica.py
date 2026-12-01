"""Estadisticos robustos sin dependencias externas."""

from __future__ import annotations

from collections.abc import Sequence
from statistics import median

K_MAD = 1.4826  # escala el MAD para que estime el desvio estandar bajo normalidad
K_MEAN_AD = 1.253314  # idem para el desvio absoluto medio (Iglewicz y Hoaglin)


def mediana(xs: Sequence[float]) -> float:
    if not xs:
        raise ValueError("mediana de una muestra vacia")
    return float(median(xs))


def mad(xs: Sequence[float]) -> float:
    """Desvio absoluto mediano, sin escalar."""
    m = mediana(xs)
    return mediana([abs(x - m) for x in xs])


def desvio_abs_medio(xs: Sequence[float]) -> float:
    """Desvio absoluto medio respecto de la mediana."""
    m = mediana(xs)
    return sum(abs(x - m) for x in xs) / len(xs)


def percentil(xs: Sequence[float], p: float) -> float:
    """Percentil p (0-100) con interpolacion lineal, igual que numpy.percentile por defecto."""
    if not xs:
        raise ValueError("percentil de una muestra vacia")
    if not 0 <= p <= 100:
        raise ValueError("p debe estar entre 0 y 100")
    s = sorted(xs)
    pos = (len(s) - 1) * p / 100
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def z_robusto(precio: float, xs: Sequence[float]) -> float | None:
    """(mediana - precio) / (1.4826 * MAD). Positivo = mas barato que lo tipico.

    Si MAD = 0 (mas de la mitad de los precios son iguales) usa el desvio absoluto
    medio escalado, como proponen Iglewicz y Hoaglin para el z modificado. Si ese
    tambien es 0 (todos los precios iguales) devuelve None: no hay dispersion.
    """
    m = mediana(xs)
    escala = K_MAD * mad(xs)
    if escala == 0:
        escala = K_MEAN_AD * desvio_abs_medio(xs)
    if escala == 0:
        return None
    return (m - precio) / escala
