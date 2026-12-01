"""Variables de entorno (.env). Solo credenciales: el resto va en watchlist.yaml."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from .logs import registrar_secreto


@dataclass(frozen=True)
class Credenciales:
    ml_client_id: str | None
    ml_client_secret: str | None
    telegram_bot_token: str | None
    telegram_chat_id: str | None

    @property
    def telegram_configurado(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)


def cargar_credenciales(env_file: Path | None = None) -> Credenciales:
    load_dotenv(env_file or Path.cwd() / ".env", override=False)
    cred = Credenciales(
        ml_client_id=os.getenv("ML_CLIENT_ID") or None,
        ml_client_secret=os.getenv("ML_CLIENT_SECRET") or None,
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN") or None,
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID") or None,
    )
    registrar_secreto(cred.ml_client_secret)
    registrar_secreto(cred.telegram_bot_token)
    return cred
