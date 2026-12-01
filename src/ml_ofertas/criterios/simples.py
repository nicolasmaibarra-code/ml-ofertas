"""Criterios concretos."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Literal

from pydantic import Field

from .. import estadistica as est
from ..observacion import Observacion
from .base import Contexto, Criterio, Disparo, Referencia, registrar

log = logging.getLogger(__name__)


def _etiqueta(referencia: str, ventana_dias: int) -> str:
    return "esta corrida" if referencia == "actual" else f"historico {ventana_dias}d"


@registrar
class PrecioMax(Criterio):
    """Dispara si el precio es menor o igual a un tope fijo."""

    tipo = "precio_max"

    class Params(Criterio.Params):
        valor: float = Field(gt=0)

    def evaluar(self, ofertas: Sequence[Observacion], ctx: Contexto) -> list[Disparo]:
        tope = self.params.valor
        return [
            Disparo(o.item_id, o.precio, self.tipo, "precio maximo", tope)
            for o in ofertas
            if o.precio <= tope
        ]


@registrar
class PctBajoMediana(Criterio):
    """Dispara si el precio esta `valor` (fraccion) o mas por debajo de la mediana."""

    tipo = "pct_bajo_mediana"
    estadistico = True

    class Params(Criterio.Params):
        valor: float = Field(gt=0, lt=1, description="0.25 = 25% abajo de la mediana")
        referencia: Referencia = "historico"
        ventana_dias: int = Field(default=30, ge=1)

    def evaluar(self, ofertas: Sequence[Observacion], ctx: Contexto) -> list[Disparo]:
        p = self.params
        etiqueta = _etiqueta(p.referencia, p.ventana_dias)
        xs = ctx.muestra(p.referencia, p.ventana_dias)
        if not self._muestra_suficiente(xs, ctx, etiqueta):
            return []
        m = est.mediana(xs)
        umbral = m * (1 - p.valor)
        return [
            Disparo(o.item_id, o.precio, self.tipo, f"mediana {etiqueta}", m, {"n": len(xs)})
            for o in ofertas
            if o.precio <= umbral
        ]


@registrar
class ZMad(Criterio):
    """Dispara si (mediana - precio) / (1.4826 * MAD) >= valor."""

    tipo = "z_mad"
    estadistico = True

    class Params(Criterio.Params):
        valor: float = Field(gt=0)
        referencia: Referencia = "historico"
        ventana_dias: int = Field(default=30, ge=1)

    def evaluar(self, ofertas: Sequence[Observacion], ctx: Contexto) -> list[Disparo]:
        p = self.params
        etiqueta = _etiqueta(p.referencia, p.ventana_dias)
        xs = ctx.muestra(p.referencia, p.ventana_dias)
        if not self._muestra_suficiente(xs, ctx, etiqueta):
            return []
        m = est.mediana(xs)
        mad = est.mad(xs)
        disparos = []
        for o in ofertas:
            z = est.z_robusto(o.precio, xs)
            if z is None:
                continue
            if z >= p.valor:
                detalle = {"n": len(xs), "z": round(z, 2), "mad": mad}
                disparos.append(Disparo(o.item_id, o.precio, self.tipo, f"mediana {etiqueta}", m, detalle))
        if est.z_robusto(m, xs) is None:
            log.info("%s: z_mad sin dispersion (todos los precios iguales), no dispara", ctx.producto)
        return disparos


@registrar
class Percentil(Criterio):
    """Dispara si el precio queda estrictamente por debajo del percentil `valor`."""

    tipo = "percentil"
    estadistico = True

    class Params(Criterio.Params):
        valor: float = Field(gt=0, lt=100)
        referencia: Referencia = "historico"
        ventana_dias: int = Field(default=30, ge=1)

    def evaluar(self, ofertas: Sequence[Observacion], ctx: Contexto) -> list[Disparo]:
        p = self.params
        etiqueta = _etiqueta(p.referencia, p.ventana_dias)
        xs = ctx.muestra(p.referencia, p.ventana_dias)
        if not self._muestra_suficiente(xs, ctx, etiqueta):
            return []
        corte = est.percentil(xs, p.valor)
        nombre = f"p{p.valor:g} {etiqueta}"
        return [
            Disparo(o.item_id, o.precio, self.tipo, nombre, corte, {"n": len(xs)})
            for o in ofertas
            if o.precio < corte
        ]


class _Combinador(Criterio):
    modo: Literal["any", "all"]

    class Params(Criterio.Params):
        reglas: list[dict] = Field(min_length=1)

    def __init__(self, params: Params):
        from .base import construir

        super().__init__(params)
        self.reglas = [construir(r) for r in params.reglas]

    def evaluar(self, ofertas: Sequence[Observacion], ctx: Contexto) -> list[Disparo]:
        por_regla = [{d.item_id: d for d in r.evaluar(ofertas, ctx)} for r in self.reglas]
        if self.modo == "any":
            ids = set().union(*por_regla)
        else:
            ids = set(por_regla[0]).intersection(*por_regla[1:])
        disparos = []
        for o in ofertas:
            if o.item_id not in ids:
                continue
            # Reporta la regla que dio el mayor descuento como referencia principal.
            candidatos = [r[o.item_id] for r in por_regla if o.item_id in r]
            mejor = max(candidatos, key=lambda d: d.descuento_pct)
            nombre = f"{self.tipo}[{', '.join(d.criterio for d in candidatos)}]"
            disparos.append(
                Disparo(
                    o.item_id,
                    o.precio,
                    nombre,
                    mejor.referencia_nombre,
                    mejor.referencia_valor,
                    mejor.detalle,
                )
            )
        return disparos

    def describir(self) -> str:
        return f"{self.tipo}({', '.join(r.describir() for r in self.reglas)})"


@registrar
class Any_(_Combinador):
    """Dispara si cumple al menos una de las reglas."""

    tipo = "any"
    modo = "any"


@registrar
class All_(_Combinador):
    """Dispara si cumple todas las reglas."""

    tipo = "all"
    modo = "all"
