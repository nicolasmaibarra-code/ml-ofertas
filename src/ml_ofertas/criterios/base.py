"""Interfaz de criterios y registro tipo -> clase.

Para agregar un criterio nuevo: crear una subclase de `Criterio` con un `tipo`
unico y un modelo `Params`, y decorarla con `@registrar`. No hace falta tocar
la config, el runner ni los otros criterios.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from ..observacion import Observacion

log = logging.getLogger(__name__)

Referencia = Literal["actual", "historico"]


@dataclass
class Disparo:
    """Una oferta que cumple el criterio."""

    item_id: str
    precio: float
    criterio: str
    referencia_nombre: str  # ej. "mediana historica 30d"
    referencia_valor: float  # precio contra el que se compara
    detalle: dict[str, float] = field(default_factory=dict)

    @property
    def descuento_pct(self) -> float:
        if self.referencia_valor <= 0:
            return 0.0
        return 1 - self.precio / self.referencia_valor


@dataclass
class Contexto:
    """Lo que un criterio necesita para evaluar, sin acoplarse a la base."""

    producto: str
    min_muestras: int
    precios_actuales: list[float]
    historico: Callable[[int], list[float]]  # ventana_dias -> precios

    def muestra(self, referencia: Referencia, ventana_dias: int) -> list[float]:
        return list(self.precios_actuales) if referencia == "actual" else self.historico(ventana_dias)


class Criterio(ABC):
    tipo: ClassVar[str]
    estadistico: ClassVar[bool] = False

    class Params(BaseModel):
        model_config = ConfigDict(extra="forbid")

    def __init__(self, params: BaseModel):
        self.params = params

    @abstractmethod
    def evaluar(self, ofertas: Sequence[Observacion], ctx: Contexto) -> list[Disparo]: ...

    def describir(self) -> str:
        return f"{self.tipo}({self.params.model_dump()})"

    def _muestra_suficiente(self, xs: Sequence[float], ctx: Contexto, etiqueta: str) -> bool:
        if len(xs) < ctx.min_muestras:
            log.warning(
                "%s: criterio %s no evaluado, %d muestras (%s) < min_muestras=%d",
                ctx.producto,
                self.tipo,
                len(xs),
                etiqueta,
                ctx.min_muestras,
            )
            return False
        return True


_REGISTRO: dict[str, type[Criterio]] = {}


def registrar(cls: type[Criterio]) -> type[Criterio]:
    if cls.tipo in _REGISTRO:
        raise ValueError(f"Criterio duplicado: {cls.tipo}")
    _REGISTRO[cls.tipo] = cls
    return cls


def tipos_disponibles() -> list[str]:
    return sorted(_REGISTRO)


def construir(spec: Any) -> Criterio:
    """Construye un criterio desde el dict de la config. Error claro si algo esta mal."""
    if not isinstance(spec, dict) or "tipo" not in spec:
        raise ValueError(f"cada criterio necesita un campo 'tipo' (uno de: {', '.join(tipos_disponibles())})")
    tipo = spec["tipo"]
    cls = _REGISTRO.get(tipo)
    if cls is None:
        raise ValueError(f"tipo de criterio desconocido '{tipo}'. Validos: {', '.join(tipos_disponibles())}")
    params = {k: v for k, v in spec.items() if k != "tipo"}
    try:
        return cls(cls.Params.model_validate(params))
    except ValidationError as e:
        errores = "; ".join(f"{'.'.join(map(str, err['loc'])) or tipo}: {err['msg']}" for err in e.errors())
        raise ValueError(f"criterio '{tipo}' invalido: {errores}") from None
