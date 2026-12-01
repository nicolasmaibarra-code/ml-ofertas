"""Flujo de una corrida: buscar -> ofertas -> filtrar -> guardar -> evaluar -> alertar."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

from . import filtros
from .alertas import Notificador, formatear_alerta
from .api import MLAPIError, MLAuthError, MLClient
from .config import Producto, Watchlist
from .criterios import Contexto
from .historial import Historial
from .observacion import Observacion

log = logging.getLogger(__name__)


@dataclass
class ResultadoProducto:
    nombre: str
    ofertas: int = 0
    incluidas: int = 0
    alertas: int = 0
    error: str | None = None


@dataclass
class ResultadoCorrida:
    productos: list[ResultadoProducto] = field(default_factory=list)

    @property
    def fallo_total(self) -> bool:
        return bool(self.productos) and all(p.error for p in self.productos)


def _product_ids(api: MLClient, producto: Producto) -> list[tuple[str, str]]:
    """(product_id, nombre) a monitorear: fijos de la config o resultado de la busqueda."""
    if producto.product_ids:
        pares = []
        for pid in producto.product_ids:
            p = api.producto(pid)
            pares.append((pid, p.name if p else ""))
        return pares
    assert producto.query
    return [(p.id, p.name) for p in api.buscar_productos(producto.query, producto.max_productos_busqueda)]


def observar(api: MLClient, producto: Producto, ahora: datetime) -> list[Observacion]:
    observaciones: list[Observacion] = []

    def reputacion(seller_id: int) -> str | None:
        v = api.vendedor(seller_id)
        return v.seller_reputation.level_id if v else None

    for pid, titulo in _product_ids(api, producto):
        for of in api.ofertas(pid):
            obs = Observacion(
                ts=ahora,
                producto_config=producto.nombre,
                product_id=pid,
                titulo=titulo,
                item_id=of.item_id,
                seller_id=of.seller_id,
                precio=of.price,
                precio_original=of.original_price,
                moneda=of.currency_id,
                condicion=of.condition,
                envio_gratis=of.shipping.free_shipping,
                permalink=of.permalink,
            )
            observaciones.append(filtros.aplicar(obs, producto, reputacion))
    return observaciones


def procesar_producto(
    api: MLClient,
    hist: Historial,
    producto: Producto,
    notificador: Notificador,
    dry_run: bool,
    ahora: datetime | None = None,
) -> ResultadoProducto:
    ahora = ahora or datetime.now()
    res = ResultadoProducto(producto.nombre)
    observaciones = observar(api, producto, ahora)
    hist.guardar(observaciones)
    incluidas = [o for o in observaciones if o.pasa_filtro]
    res.ofertas, res.incluidas = len(observaciones), len(incluidas)
    log.info("%s: %d ofertas, %d pasan los filtros", producto.nombre, res.ofertas, res.incluidas)

    ctx = Contexto(
        producto=producto.nombre,
        min_muestras=producto.min_muestras,
        precios_actuales=[o.precio for o in incluidas],
        historico=lambda dias: hist.precios_historicos(producto.nombre, dias, ahora),
    )
    por_item = {o.item_id: o for o in incluidas}
    for d in producto.criterio.evaluar(incluidas, ctx):
        if not hist.debe_alertar(producto.nombre, d.item_id, d.precio, producto.redisparo_baja_pct):
            log.info("%s: %s ya alertado a un precio similar, se omite", producto.nombre, d.item_id)
            continue
        notificador.enviar(formatear_alerta(producto.nombre, por_item[d.item_id], d))
        res.alertas += 1
        if not dry_run:
            hist.registrar_alerta(producto.nombre, d.item_id, d.precio, d.criterio, ahora)
    return res


def correr(
    api: MLClient,
    hist: Historial,
    wl: Watchlist,
    notificador: Notificador,
    dry_run: bool = False,
    solo: str | None = None,
) -> ResultadoCorrida:
    productos = [wl.producto(solo)] if solo else wl.productos
    resultado = ResultadoCorrida()
    api.token()  # falla rapido si las credenciales son invalidas
    for p in productos:
        try:
            resultado.productos.append(procesar_producto(api, hist, p, notificador, dry_run))
        except MLAuthError:
            raise
        except MLAPIError as e:
            log.error("%s: %s", p.nombre, e)
            resultado.productos.append(ResultadoProducto(p.nombre, error=str(e)))
    return resultado
