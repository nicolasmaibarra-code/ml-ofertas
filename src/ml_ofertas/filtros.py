"""Filtros de ofertas: condicion, moneda, palabras excluidas y reputacion."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

from .config import NIVELES_REPUTACION, Producto
from .observacion import Observacion


def normalizar(texto: str) -> str:
    """Minusculas, sin tildes y con espacios simples, para comparar palabras."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", sin_tildes.lower()).strip()


def contiene_excluida(titulo: str, excluir: list[str]) -> str | None:
    """Devuelve la palabra/frase excluida encontrada (match por palabra completa) o None."""
    t = f" {re.sub(r'[^a-z0-9]+', ' ', normalizar(titulo))} "
    for palabra in excluir:
        p = re.sub(r"[^a-z0-9]+", " ", normalizar(palabra)).strip()
        if p and f" {p} " in t:
            return palabra
    return None


def nivel_reputacion(level_id: str | None) -> int | None:
    if level_id in NIVELES_REPUTACION:
        return NIVELES_REPUTACION.index(level_id) + 1
    return None


def aplicar(
    obs: Observacion,
    producto: Producto,
    reputacion_de: Callable[[int], str | None] | None = None,
) -> Observacion:
    """Marca la observacion como incluida o excluida (con motivo). No la descarta:
    todas se guardan en el historial, pero solo las incluidas cuentan para los criterios."""
    motivo: str | None = None
    if producto.condicion and obs.condicion and obs.condicion != producto.condicion:
        motivo = f"condicion={obs.condicion}"
    elif obs.moneda != producto.moneda:
        motivo = f"moneda={obs.moneda}"
    elif (palabra := contiene_excluida(obs.titulo, producto.excluir_palabras)) is not None:
        motivo = f"palabra excluida: {palabra}"
    elif producto.reputacion_minima:
        minimo = nivel_reputacion(producto.reputacion_minima)
        nivel = None
        if obs.seller_id is not None and reputacion_de is not None:
            nivel = nivel_reputacion(reputacion_de(obs.seller_id))
        if nivel is None:
            motivo = "reputacion desconocida"
        elif minimo is not None and nivel < minimo:
            motivo = f"reputacion {nivel} < {minimo}"
    obs.pasa_filtro = motivo is None
    obs.motivo_exclusion = motivo
    return obs
