"""Cliente HTTP de solo lectura para la API de Mercado Libre.

- Token de aplicacion (client_credentials), cacheado en disco y renovado solo.
- Reintentos con backoff exponencial ante 429, 5xx y errores de red.
- Pausa configurable entre requests para respetar los rate limits.
- Nunca loguea el token ni el client_secret.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from ..logs import registrar_secreto
from .models import CatalogProduct, Paging, ProductOffer, SellerInfo

log = logging.getLogger(__name__)

API_URL = "https://api.mercadolibre.com"
SITE_ID = "MLA"
_MARGEN_RENOVACION_SEG = 300


class MLAPIError(RuntimeError):
    def __init__(self, mensaje: str, status_code: int | None = None):
        super().__init__(mensaje)
        self.status_code = status_code


class MLAuthError(MLAPIError):
    """Credenciales invalidas o token rechazado."""


class MLForbiddenError(MLAPIError):
    """403: el recurso no esta disponible para un token de aplicacion."""


class MLClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        token_cache: Path | None = None,
        pausa_seg: float = 0.5,
        max_reintentos: int = 4,
        backoff_base_seg: float = 1.0,
        timeout_seg: float = 20.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        reloj: Callable[[], float] = time.time,
    ):
        if not client_id or not client_secret:
            raise MLAuthError("Faltan ML_CLIENT_ID / ML_CLIENT_SECRET en .env")
        registrar_secreto(client_secret)
        self._client_id = client_id
        self._client_secret = client_secret
        self._token_cache = token_cache
        self._pausa = pausa_seg
        self._max_reintentos = max_reintentos
        self._backoff = backoff_base_seg
        self._sleep = sleep
        self._reloj = reloj
        self._http = httpx.Client(
            base_url=API_URL,
            timeout=timeout_seg,
            transport=transport,
            headers={"Accept": "application/json", "User-Agent": "ml-ofertas/0.1"},
        )
        self._token: str | None = None
        self._expira: float = 0.0
        self._ultimo_request: float | None = None
        self._cache_usuarios: dict[int, SellerInfo | None] = {}

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> MLClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---------------------------------------------------------------- token
    def _leer_cache(self) -> None:
        if not self._token_cache or not self._token_cache.exists():
            return
        try:
            data = json.loads(self._token_cache.read_text(encoding="utf-8"))
            if data.get("client_id") == self._client_id:
                self._token = data["access_token"]
                self._expira = float(data["expires_at"])
                registrar_secreto(self._token)
        except (ValueError, KeyError, OSError):
            log.warning("Cache de token ilegible, se pide uno nuevo")

    def _guardar_cache(self) -> None:
        if not self._token_cache:
            return
        self._token_cache.parent.mkdir(parents=True, exist_ok=True)
        self._token_cache.write_text(
            json.dumps(
                {"client_id": self._client_id, "access_token": self._token, "expires_at": self._expira}
            ),
            encoding="utf-8",
        )

    def _token_vigente(self) -> bool:
        return bool(self._token) and self._reloj() < self._expira - _MARGEN_RENOVACION_SEG

    def _pedir_token(self) -> None:
        resp = self._enviar(
            "POST",
            "/oauth/token",
            data={
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            },
            autenticar=False,
        )
        if resp.status_code != 200:
            raise MLAuthError(f"No se pudo obtener el token (HTTP {resp.status_code})", resp.status_code)
        body = resp.json()
        self._token = body["access_token"]
        registrar_secreto(self._token)
        self._expira = self._reloj() + float(body.get("expires_in", 21600))
        self._guardar_cache()
        log.info("Token de aplicacion renovado (vence en %s s)", body.get("expires_in"))

    def token(self) -> str:
        if not self._token_vigente():
            self._leer_cache()
        if not self._token_vigente():
            self._pedir_token()
        assert self._token
        return self._token

    # ------------------------------------------------------------- transporte
    def _esperar_pausa(self) -> None:
        if self._ultimo_request is None:
            return
        transcurrido = self._reloj() - self._ultimo_request
        if transcurrido < self._pausa:
            self._sleep(self._pausa - transcurrido)

    def _enviar(self, metodo: str, path: str, autenticar: bool = True, **kwargs: Any) -> httpx.Response:
        """Envia con reintentos ante 429/5xx/errores de red. No reintenta 4xx."""
        ultimo_error: str = ""
        for intento in range(self._max_reintentos + 1):
            self._esperar_pausa()
            headers = {"Authorization": f"Bearer {self.token()}"} if autenticar else {}
            try:
                resp = self._http.request(metodo, path, headers=headers, **kwargs)
            except httpx.TransportError as e:
                ultimo_error = f"error de red: {type(e).__name__}"
                resp = None
            finally:
                self._ultimo_request = self._reloj()

            if resp is not None and resp.status_code < 500 and resp.status_code != 429:
                return resp
            if resp is not None:
                ultimo_error = f"HTTP {resp.status_code}"
            if intento == self._max_reintentos:
                break
            espera = self._backoff * (2**intento)
            if resp is not None and resp.headers.get("Retry-After", "").isdigit():
                espera = max(espera, float(resp.headers["Retry-After"]))
            log.warning(
                "%s %s -> %s; reintento %d en %.1f s", metodo, path, ultimo_error, intento + 1, espera
            )
            self._sleep(espera)
        raise MLAPIError(f"{metodo} {path} fallo tras {self._max_reintentos + 1} intentos ({ultimo_error})")

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        resp = self._enviar("GET", path, params=params)
        if resp.status_code == 401:
            # Token revocado o vencido antes de tiempo: se renueva una vez.
            self._token = None
            self._expira = 0
            self._pedir_token()
            resp = self._enviar("GET", path, params=params)
            if resp.status_code == 401:
                raise MLAuthError(f"GET {path}: token rechazado (401)", 401)
        if resp.status_code == 403:
            raise MLForbiddenError(f"GET {path}: 403 forbidden", 403)
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise MLAPIError(f"GET {path}: HTTP {resp.status_code}", resp.status_code)
        return resp.json()

    # ------------------------------------------------------------- endpoints
    def buscar_productos(self, query: str, limite: int = 5) -> list[CatalogProduct]:
        """`GET /products/search`: productos de catalogo activos que matchean la query."""
        data = self._get(
            "/products/search", {"site_id": SITE_ID, "q": query, "status": "active", "limit": limite}
        )
        resultados = (data or {}).get("results", [])
        productos = [CatalogProduct.model_validate(r) for r in resultados]
        return [p for p in productos if p.status in (None, "active")][:limite]

    def producto(self, product_id: str) -> CatalogProduct | None:
        """`GET /products/{id}`."""
        data = self._get(f"/products/{product_id}")
        return CatalogProduct.model_validate(data) if data else None

    def ofertas(self, product_id: str, por_pagina: int = 50, max_paginas: int = 10) -> list[ProductOffer]:
        """`GET /products/{id}/items`, recorriendo todas las paginas.

        Un 404 significa que el producto no tiene ofertas activas: devuelve [].
        """
        ofertas: list[ProductOffer] = []
        offset = 0
        for _ in range(max_paginas):
            data = self._get(f"/products/{product_id}/items", {"offset": offset, "limit": por_pagina})
            if not data:
                break
            pagina = [ProductOffer.model_validate(r) for r in data.get("results", [])]
            ofertas.extend(pagina)
            paging = Paging.model_validate(data.get("paging", {}))
            offset += len(pagina)
            if not pagina or offset >= paging.total:
                break
        return ofertas

    def vendedor(self, seller_id: int) -> SellerInfo | None:
        """`GET /users/{id}` (datos publicos), cacheado por corrida. None si no esta disponible."""
        if seller_id not in self._cache_usuarios:
            try:
                data = self._get(f"/users/{seller_id}")
                self._cache_usuarios[seller_id] = SellerInfo.model_validate(data) if data else None
            except MLForbiddenError:
                self._cache_usuarios[seller_id] = None
        return self._cache_usuarios[seller_id]
