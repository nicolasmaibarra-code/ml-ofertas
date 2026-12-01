"""Observacion: una oferta vista en una corrida, ya normalizada."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class Observacion:
    ts: datetime
    producto_config: str
    product_id: str
    titulo: str
    item_id: str
    seller_id: int | None
    precio: float
    precio_original: float | None
    moneda: str
    condicion: str | None
    envio_gratis: bool
    permalink: str
    pasa_filtro: bool = True
    motivo_exclusion: str | None = None
