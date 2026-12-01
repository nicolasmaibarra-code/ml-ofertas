"""Historial en DuckDB: observaciones, alertas enviadas y avisos de error."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb

from .observacion import Observacion

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS observaciones (
    ts               TIMESTAMP NOT NULL,
    producto_config  VARCHAR   NOT NULL,
    product_id       VARCHAR   NOT NULL,
    titulo           VARCHAR,
    item_id          VARCHAR   NOT NULL,
    seller_id        BIGINT,
    precio           DOUBLE    NOT NULL,
    precio_original  DOUBLE,
    moneda           VARCHAR,
    condicion        VARCHAR,
    envio_gratis     BOOLEAN,
    permalink        VARCHAR,
    pasa_filtro      BOOLEAN   NOT NULL,
    motivo_exclusion VARCHAR
);
CREATE TABLE IF NOT EXISTS alertas (
    ts              TIMESTAMP NOT NULL,
    producto_config VARCHAR   NOT NULL,
    item_id         VARCHAR   NOT NULL,
    precio          DOUBLE    NOT NULL,
    criterio        VARCHAR
);
CREATE TABLE IF NOT EXISTS avisos_error (
    fecha   DATE      PRIMARY KEY,
    ts      TIMESTAMP NOT NULL,
    mensaje VARCHAR
);
"""


@dataclass
class Resumen:
    n: int
    mediana: float | None
    mad: float | None
    p5: float | None
    p25: float | None
    minimo: float | None
    maximo: float | None


class Historial:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(path))
        self.con.execute(_ESQUEMA)

    def close(self) -> None:
        self.con.close()

    def __enter__(self) -> Historial:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---------------------------------------------------------- observaciones
    def guardar(self, observaciones: list[Observacion]) -> None:
        if not observaciones:
            return
        self.con.executemany(
            "INSERT INTO observaciones VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    o.ts,
                    o.producto_config,
                    o.product_id,
                    o.titulo,
                    o.item_id,
                    o.seller_id,
                    o.precio,
                    o.precio_original,
                    o.moneda,
                    o.condicion,
                    o.envio_gratis,
                    o.permalink,
                    o.pasa_filtro,
                    o.motivo_exclusion,
                )
                for o in observaciones
            ],
        )

    def precios_historicos(
        self, producto: str, ventana_dias: int, ahora: datetime | None = None
    ) -> list[float]:
        """Precios que pasaron el filtro en la ventana, UNA muestra por item y dia
        (el ultimo precio del dia). Asi un item visto cada 15 minutos no pesa 96 veces
        mas que uno visto una vez."""
        ahora = ahora or datetime.now()
        desde = ahora - timedelta(days=ventana_dias)
        filas = self.con.execute(
            """
            SELECT arg_max(precio, ts)
            FROM observaciones
            WHERE producto_config = ? AND pasa_filtro AND ts >= ? AND ts <= ?
            GROUP BY item_id, CAST(ts AS DATE)
            """,
            [producto, desde, ahora],
        ).fetchall()
        return [float(f[0]) for f in filas]

    def resumen(self, producto: str, ventana_dias: int, ahora: datetime | None = None) -> Resumen:
        from . import estadistica as est

        xs = self.precios_historicos(producto, ventana_dias, ahora)
        if not xs:
            return Resumen(0, None, None, None, None, None, None)
        return Resumen(
            n=len(xs),
            mediana=est.mediana(xs),
            mad=est.mad(xs),
            p5=est.percentil(xs, 5),
            p25=est.percentil(xs, 25),
            minimo=min(xs),
            maximo=max(xs),
        )

    # ---------------------------------------------------------------- alertas
    def ultima_alerta(self, producto: str, item_id: str) -> float | None:
        fila = self.con.execute(
            "SELECT precio FROM alertas WHERE producto_config = ? AND item_id = ? ORDER BY ts DESC LIMIT 1",
            [producto, item_id],
        ).fetchone()
        return float(fila[0]) if fila else None

    def debe_alertar(self, producto: str, item_id: str, precio: float, redisparo_baja_pct: float) -> bool:
        """Deduplicacion: alerta si el item nunca se aviso, o si bajo mas de
        `redisparo_baja_pct` desde el precio de la ultima alerta."""
        previo = self.ultima_alerta(producto, item_id)
        if previo is None:
            return True
        return precio < previo * (1 - redisparo_baja_pct)

    def registrar_alerta(
        self, producto: str, item_id: str, precio: float, criterio: str, ts: datetime | None = None
    ) -> None:
        self.con.execute(
            "INSERT INTO alertas VALUES (?, ?, ?, ?, ?)",
            [ts or datetime.now(), producto, item_id, precio, criterio],
        )

    # ---------------------------------------------------------- avisos error
    def reservar_aviso_error(self, mensaje: str, hoy: date | None = None) -> bool:
        """True si hoy todavia no se mando un aviso de error (y lo deja registrado)."""
        hoy = hoy or date.today()
        existe = self.con.execute("SELECT 1 FROM avisos_error WHERE fecha = ?", [hoy]).fetchone()
        if existe:
            return False
        self.con.execute("INSERT INTO avisos_error VALUES (?, ?, ?)", [hoy, datetime.now(), mensaje[:500]])
        return True
