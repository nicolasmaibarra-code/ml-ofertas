from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from ml_ofertas.config import parsear
from ml_ofertas.observacion import Observacion

FIXTURES = Path(__file__).parent / "fixtures" / "api"


def cargar_fixture(nombre: str):
    return json.loads((FIXTURES / nombre).read_text(encoding="utf-8"))


@pytest.fixture
def fixture():
    return cargar_fixture


def obs(item_id: str, precio: float, **kw) -> Observacion:
    base = dict(
        ts=datetime(2026, 11, 30, 12, 0),
        producto_config="Test",
        product_id="MLA1",
        titulo="Producto de prueba",
        item_id=item_id,
        seller_id=1,
        precio=precio,
        precio_original=None,
        moneda="ARS",
        condicion="new",
        envio_gratis=True,
        permalink=f"https://articulo.mercadolibre.com.ar/MLA-{item_id}-_JM",
    )
    base.update(kw)
    return Observacion(**base)


def producto(criterio: dict, **kw):
    p = {"nombre": "Test", "query": "test", "criterio": criterio, **kw}
    return parsear({"productos": [p]}).productos[0]
