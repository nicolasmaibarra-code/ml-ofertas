"""Formato de alertas y envio por Telegram (o consola en --dry-run)."""

from __future__ import annotations

import logging
from typing import Protocol

import httpx

from .criterios import Disparo
from .logs import redactar
from .observacion import Observacion

log = logging.getLogger(__name__)


def pesos(x: float) -> str:
    """Formato ARS: $ 1.234.567 (sin decimales si es entero)."""
    entero = round(x)
    if abs(x - entero) < 0.005:
        return "$ " + f"{entero:,}".replace(",", ".")
    texto = f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "$ " + texto


def formatear_alerta(nombre: str, obs: Observacion, disparo: Disparo) -> str:
    lineas = [
        f"Oferta: {nombre}",
        f"Producto: {obs.titulo}" if obs.titulo and obs.titulo != nombre else None,
        f"Precio: {pesos(obs.precio)} {obs.moneda}",
        f"Referencia: {disparo.referencia_nombre} = {pesos(disparo.referencia_valor)}"
        + (f" (n={int(disparo.detalle['n'])})" if "n" in disparo.detalle else ""),
        f"Descuento vs referencia: {disparo.descuento_pct * 100:.1f}%".replace(".", ","),
        f"z robusto: {disparo.detalle['z']}" if "z" in disparo.detalle else None,
        f"Precio original publicado: {pesos(obs.precio_original)}" if obs.precio_original else None,
        f"Envio gratis: {'si' if obs.envio_gratis else 'no'}",
        f"Criterio: {disparo.criterio}",
        obs.permalink,
    ]
    return "\n".join(linea for linea in lineas if linea)


class Notificador(Protocol):
    def enviar(self, texto: str) -> None: ...


class ConsolaNotificador:
    def enviar(self, texto: str) -> None:
        print("-" * 60)
        print(texto)


class TelegramError(RuntimeError):
    pass


class TelegramNotificador:
    def __init__(self, bot_token: str, chat_id: str, transport: httpx.BaseTransport | None = None):
        self._url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        self._chat_id = chat_id
        self._http = httpx.Client(timeout=15, transport=transport)

    def enviar(self, texto: str) -> None:
        try:
            resp = self._http.post(
                self._url, json={"chat_id": self._chat_id, "text": texto, "disable_web_page_preview": False}
            )
        except httpx.HTTPError as e:
            # El mensaje de httpx incluye la URL, que lleva el token del bot.
            raise TelegramError(f"Telegram: error de red ({type(e).__name__})") from None
        if resp.status_code != 200:
            raise TelegramError(redactar(f"Telegram respondio HTTP {resp.status_code}: {resp.text[:200]}"))

    def close(self) -> None:
        self._http.close()
