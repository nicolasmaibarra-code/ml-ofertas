"""Carga y validacion de config/watchlist.yaml."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .criterios import Criterio, construir

NIVELES_REPUTACION = ["1_red", "2_orange", "3_yellow", "4_light_green", "5_green"]


class ConfigError(ValueError):
    """Config invalida. El mensaje esta pensado para leerse tal cual en consola."""


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Defaults(_Estricto):
    condicion: str | None = "new"  # new | used | null (cualquiera)
    moneda: str = "ARS"
    min_muestras: int = Field(default=8, ge=1)
    excluir_palabras: list[str] = Field(default_factory=list)
    reputacion_minima: str | None = None
    max_productos_busqueda: int = Field(default=5, ge=1, le=50)
    redisparo_baja_pct: float = Field(
        default=0.05, ge=0, lt=1, description="re-alertar un item solo si bajo mas que esto"
    )

    @field_validator("reputacion_minima")
    @classmethod
    def _reputacion_valida(cls, v: str | None) -> str | None:
        if v is not None and v not in NIVELES_REPUTACION:
            raise ValueError(f"debe ser uno de {NIVELES_REPUTACION} o null")
        return v

    @field_validator("condicion")
    @classmethod
    def _condicion_valida(cls, v: str | None) -> str | None:
        if v is not None and v not in ("new", "used", "refurbished"):
            raise ValueError("debe ser new, used, refurbished o null")
        return v


class Producto(Defaults):
    """Producto ya resuelto: defaults + overrides del propio producto."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    nombre: str = Field(min_length=1)
    query: str | None = None
    product_ids: list[str] = Field(default_factory=list)
    criterio: Criterio

    @field_validator("criterio", mode="before")
    @classmethod
    def _construir_criterio(cls, v: Any) -> Criterio:
        return v if isinstance(v, Criterio) else construir(v)

    @model_validator(mode="after")
    def _query_o_ids(self) -> Producto:
        if not self.query and not self.product_ids:
            raise ValueError("hace falta 'query' o 'product_ids'")
        return self


class Ejecucion(_Estricto):
    pausa_entre_requests_seg: float = Field(default=0.5, ge=0)
    max_reintentos: int = Field(default=4, ge=0, le=10)
    db_path: Path = Path("data/historial.duckdb")
    log_path: Path | None = Path("logs/ml-ofertas.log")


class Watchlist(_Estricto):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    ejecucion: Ejecucion = Field(default_factory=Ejecucion)
    defaults: Defaults = Field(default_factory=Defaults)
    productos: list[Producto] = Field(min_length=1)

    @model_validator(mode="after")
    def _nombres_unicos(self) -> Watchlist:
        nombres = [p.nombre for p in self.productos]
        repetidos = {n for n in nombres if nombres.count(n) > 1}
        if repetidos:
            raise ValueError(f"nombres de producto repetidos: {sorted(repetidos)}")
        return self

    def producto(self, nombre: str) -> Producto:
        for p in self.productos:
            if p.nombre.lower() == nombre.lower():
                return p
        raise ConfigError(
            f"No hay un producto llamado '{nombre}'. Disponibles: {[p.nombre for p in self.productos]}"
        )


def _formatear(e: ValidationError, raw: dict[str, Any]) -> str:
    lineas = []
    for err in e.errors():
        loc = list(err["loc"])
        if len(loc) >= 2 and loc[0] == "productos" and isinstance(loc[1], int):
            with contextlib.suppress(IndexError, AttributeError, KeyError):
                loc[1] = f"[{raw['productos'][loc[1]].get('nombre', loc[1])}]"
        ruta = ".".join(str(x) for x in loc).replace(".[", "[")
        msg = err["msg"].removeprefix("Value error, ")
        lineas.append(f"  - {ruta}: {msg}")
    return "Config invalida:\n" + "\n".join(lineas)


def parsear(raw: Any) -> Watchlist:
    if not isinstance(raw, dict):
        raise ConfigError("La config tiene que ser un mapa YAML con 'defaults' y 'productos'")
    defaults = raw.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise ConfigError("'defaults' tiene que ser un mapa")
    productos = raw.get("productos")
    if not isinstance(productos, list):
        raise ConfigError("'productos' tiene que ser una lista")
    resuelto = dict(raw)
    # Cada producto hereda defaults y puede sobreescribir cualquier valor.
    resuelto["productos"] = [{**defaults, **p} if isinstance(p, dict) else p for p in productos]
    try:
        return Watchlist.model_validate(resuelto)
    except ValidationError as e:
        raise ConfigError(_formatear(e, raw)) from None


def cargar(path: Path) -> Watchlist:
    if not path.exists():
        raise ConfigError(f"No existe el archivo de config: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigError(f"YAML invalido en {path}: {e}") from None
    return parsear(raw)
