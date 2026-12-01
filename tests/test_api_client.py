import json

import httpx
import pytest

from ml_ofertas.api import MLAPIError, MLAuthError, MLClient, MLForbiddenError

from .conftest import cargar_fixture


class FakeAPI:
    """Transporte que responde con fixtures y registra las llamadas."""

    def __init__(self, rutas: dict):
        self.rutas = rutas
        self.llamadas: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.llamadas.append(request)
        clave = request.url.path
        if clave == "/products/MLA27172677/items":
            clave += f"?offset={request.url.params.get('offset', '0')}"
        r = self.rutas.get(clave)
        if callable(r):
            r = r(request)
        if r is None:
            return httpx.Response(404, json={"message": "not_found"})
        if isinstance(r, httpx.Response):
            return r
        return httpx.Response(200, json=r)


def rutas_ok():
    return {
        "/oauth/token": cargar_fixture("oauth_token.json"),
        "/products/search": cargar_fixture("products_search.json"),
        "/products/MLA27172677": cargar_fixture("product.json"),
        "/products/MLA27172677/items?offset=0": cargar_fixture("product_items_p1.json"),
        "/products/MLA27172677/items?offset=2": cargar_fixture("product_items_p2.json"),
        "/users/101": cargar_fixture("user.json"),
    }


def cliente(fake, tmp_path=None, **kw):
    kw.setdefault("sleep", lambda s: None)
    kw.setdefault("pausa_seg", 0)
    return MLClient(
        "id",
        "secreto-super-largo",
        token_cache=(tmp_path / "token.json") if tmp_path else None,
        transport=httpx.MockTransport(fake),
        **kw,
    )


def test_busqueda_descarta_inactivos():
    fake = FakeAPI(rutas_ok())
    with cliente(fake) as api:
        productos = api.buscar_productos("iphone 15 128gb")
    assert [p.id for p in productos] == ["MLA27172677", "MLA27172679"]
    req = [r for r in fake.llamadas if r.url.path == "/products/search"][0]
    assert req.url.params["site_id"] == "MLA"
    assert req.headers["Authorization"] == "Bearer APP_USR-test-token-123456"


def test_ofertas_pagina_hasta_el_total():
    fake = FakeAPI(rutas_ok())
    with cliente(fake) as api:
        ofertas = api.ofertas("MLA27172677", por_pagina=2)
    assert [o.item_id for o in ofertas] == [f"MLA15000000{i:02d}" for i in range(1, 5)]
    assert ofertas[0].original_price == 1300000
    assert ofertas[0].shipping.free_shipping is True
    assert ofertas[0].permalink == "https://articulo.mercadolibre.com.ar/MLA-1500000001-_JM"


def test_ofertas_404_es_lista_vacia():
    fake = FakeAPI(rutas_ok())
    with cliente(fake) as api:
        assert api.ofertas("MLA000") == []


def test_token_se_cachea_en_disco_y_se_reusa(tmp_path):
    fake = FakeAPI(rutas_ok())
    with cliente(fake, tmp_path) as api:
        api.producto("MLA27172677")
        api.producto("MLA27172677")
    with cliente(fake, tmp_path) as api:
        api.producto("MLA27172677")
    assert sum(r.url.path == "/oauth/token" for r in fake.llamadas) == 1
    assert json.loads((tmp_path / "token.json").read_text())["client_id"] == "id"


def test_token_vencido_se_renueva(tmp_path):
    t = [1000.0]
    fake = FakeAPI(rutas_ok())
    with cliente(fake, tmp_path, reloj=lambda: t[0]) as api:
        api.producto("MLA27172677")
        t[0] += 21600  # pasaron 6 horas
        api.producto("MLA27172677")
    assert sum(r.url.path == "/oauth/token" for r in fake.llamadas) == 2


def test_401_renueva_token_una_vez():
    estado = {"n": 0}

    def producto(req):
        estado["n"] += 1
        return httpx.Response(401) if estado["n"] == 1 else cargar_fixture("product.json")

    fake = FakeAPI({**rutas_ok(), "/products/MLA27172677": producto})
    with cliente(fake) as api:
        assert api.producto("MLA27172677").name.startswith("Apple")
    assert sum(r.url.path == "/oauth/token" for r in fake.llamadas) == 2


def test_credenciales_invalidas():
    fake = FakeAPI({"/oauth/token": httpx.Response(400, json={"error": "invalid_client"})})
    with cliente(fake) as api, pytest.raises(MLAuthError):
        api.producto("MLA1")


def test_reintenta_429_y_5xx_con_backoff():
    secuencia = [httpx.Response(429), httpx.Response(503), cargar_fixture("product.json")]
    esperas = []
    fake = FakeAPI({**rutas_ok(), "/products/MLA27172677": lambda r: secuencia.pop(0)})
    with cliente(fake, sleep=esperas.append, backoff_base_seg=1) as api:
        assert api.producto("MLA27172677") is not None
    assert esperas == [1, 2]


def test_respeta_retry_after():
    secuencia = [httpx.Response(429, headers={"Retry-After": "7"}), cargar_fixture("product.json")]
    esperas = []
    fake = FakeAPI({**rutas_ok(), "/products/MLA27172677": lambda r: secuencia.pop(0)})
    with cliente(fake, sleep=esperas.append) as api:
        api.producto("MLA27172677")
    assert esperas == [7]


def test_se_rinde_tras_max_reintentos():
    fake = FakeAPI({**rutas_ok(), "/products/MLA27172677": httpx.Response(500)})
    with cliente(fake, max_reintentos=2) as api, pytest.raises(MLAPIError, match="3 intentos"):
        api.producto("MLA27172677")


def test_403_es_error_especifico():
    fake = FakeAPI({**rutas_ok(), "/products/MLA27172677": httpx.Response(403)})
    with cliente(fake) as api, pytest.raises(MLForbiddenError):
        api.producto("MLA27172677")


def test_vendedor_403_devuelve_none_y_cachea():
    fake = FakeAPI({**rutas_ok(), "/users/5": httpx.Response(403)})
    with cliente(fake) as api:
        assert api.vendedor(5) is None
        assert api.vendedor(5) is None
        assert api.vendedor(101).seller_reputation.level_id == "5_green"
    assert sum(r.url.path == "/users/5" for r in fake.llamadas) == 1


def test_pausa_entre_requests():
    t = [0.0]
    esperas = []

    def dormir(s):
        esperas.append(s)
        t[0] += s

    fake = FakeAPI(rutas_ok())
    with cliente(fake, sleep=dormir, reloj=lambda: t[0], pausa_seg=0.5) as api:
        api.producto("MLA27172677")
        api.producto("MLA27172677")
    assert esperas and all(e == pytest.approx(0.5) for e in esperas)
