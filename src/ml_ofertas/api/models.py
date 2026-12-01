"""Modelos de respuesta de la API de Mercado Libre.

IMPORTANTE: los nombres de campo salen de la documentacion publica de
developers.mercadolibre.com.ar y estan PENDIENTES DE CONFIRMAR con la salida
real de scripts/probe_api.py. Todos los modelos ignoran campos extra y los no
esenciales son opcionales, para que un cambio menor en la API no rompa la corrida.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Paging(_Base):
    total: int = 0
    offset: int = 0
    limit: int = 0


class CatalogProduct(_Base):
    """Producto de catalogo (`/products/search` y `/products/{id}`)."""

    id: str
    name: str = ""
    status: str | None = None
    domain_id: str | None = None
    permalink: str | None = None


class Shipping(_Base):
    free_shipping: bool = False
    logistic_type: str | None = None
    mode: str | None = None


class ProductOffer(_Base):
    """Oferta de un vendedor para un producto (`/products/{id}/items`)."""

    item_id: str
    seller_id: int | None = None
    price: float
    original_price: float | None = None
    currency_id: str = "ARS"
    condition: str | None = None
    listing_type_id: str | None = None
    official_store_id: int | None = None
    shipping: Shipping = Field(default_factory=Shipping)

    @property
    def permalink(self) -> str:
        """Link a la publicacion armado desde el item_id (MLA123 -> MLA-123).

        `/products/{id}/items` no trae permalink por item y `/items/{id}` da 403,
        asi que se arma con el formato publico de las URLs de articulo.
        """
        sitio, numero = self.item_id[:3], self.item_id[3:]
        return f"https://articulo.mercadolibre.com.ar/{sitio}-{numero}-_JM"


class SellerReputation(_Base):
    level_id: str | None = None
    power_seller_status: str | None = None


class SellerInfo(_Base):
    """Datos publicos de un vendedor (`/users/{id}`), solo para el filtro de reputacion."""

    id: int
    nickname: str | None = None
    seller_reputation: SellerReputation = Field(default_factory=SellerReputation)
