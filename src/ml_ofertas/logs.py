"""Logging con redaccion de secretos.

Cualquier valor sensible registrado con `registrar_secreto` se reemplaza por
`***` en todos los mensajes, incluso si llega por accidente dentro de una URL
o de una excepcion.
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_SECRETOS: set[str] = set()


def registrar_secreto(valor: str | None) -> None:
    if valor and len(valor) >= 6:
        _SECRETOS.add(valor)


def redactar(texto: str) -> str:
    for s in _SECRETOS:
        texto = texto.replace(s, "***")
    return texto


class FiltroSecretos(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if record.exc_info:
            msg += "\n" + logging.Formatter().formatException(record.exc_info)
            record.exc_info = None
            record.exc_text = None
        record.msg = redactar(msg)
        record.args = None
        return True


def configurar_logging(nivel: str = "INFO", archivo: Path | None = None) -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if archivo is not None:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(archivo, maxBytes=2_000_000, backupCount=3, encoding="utf-8"))
    raiz = logging.getLogger()
    raiz.handlers.clear()
    for h in handlers:
        h.setFormatter(fmt)
        h.addFilter(FiltroSecretos())
        raiz.addHandler(h)
    raiz.setLevel(nivel)
    # httpx loguea URLs completas en INFO; la de Telegram lleva el token del bot.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
