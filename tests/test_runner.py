from datetime import datetime, timedelta

import httpx

from ml_ofertas.alertas import formatear_alerta, pesos
from ml_ofertas.config import parsear
from ml_ofertas.historial import Historial
from ml_ofertas.runner import correr

from .conftest import obs
from .test_api_client import FakeAPI, cliente, rutas_ok


class Captura:
    def __init__(self):
        self.mensajes = []

    def enviar(self, texto):
        self.mensajes.append(texto)


def wl(criterio, **kw):
    p = {
        "nombre": "iPhone",
        "product_ids": ["MLA27172677"],
        "criterio": criterio,
        "excluir_palabras": [],
        **kw,
    }
    return parsear({"ejecucion": {"pausa_entre_requests_seg": 0}, "productos": [p]})


def test_corrida_completa_guarda_todo_y_alerta_una_vez():
    fake = FakeAPI(rutas_ok())
    hist = Historial(":memory:")
    notif = Captura()
    w = wl({"tipo": "precio_max", "valor": 900000})
    with cliente(fake) as api:
        res = correr(api, hist, w, notif)
        res2 = correr(api, hist, w, notif)
    # 4 ofertas guardadas por corrida, la usada queda excluida
    assert hist.con.execute("SELECT count(*), sum(pasa_filtro::INT) FROM observaciones").fetchone() == (8, 6)
    assert res.productos[0].alertas == 1 and res2.productos[0].alertas == 0
    assert len(notif.mensajes) == 1
    assert "$ 850.000" in notif.mensajes[0] and "MLA-1500000003" in notif.mensajes[0]


def test_dry_run_no_registra_alertas():
    fake = FakeAPI(rutas_ok())
    hist = Historial(":memory:")
    notif = Captura()
    w = wl({"tipo": "precio_max", "valor": 900000})
    with cliente(fake) as api:
        correr(api, hist, w, notif, dry_run=True)
        correr(api, hist, w, notif, dry_run=True)
    assert len(notif.mensajes) == 2
    assert hist.con.execute("SELECT count(*) FROM alertas").fetchone() == (0,)


def test_criterio_historico_usa_lo_guardado():
    fake = FakeAPI(rutas_ok())
    hist = Historial(":memory:")
    ayer = datetime.now() - timedelta(days=1)
    hist.guardar([obs(f"H{i}", 1_200_000, ts=ayer, producto_config="iPhone") for i in range(10)])
    notif = Captura()
    w = wl({"tipo": "pct_bajo_mediana", "valor": 0.2}, min_muestras=8)
    with cliente(fake) as api:
        correr(api, hist, w, notif)
    assert len(notif.mensajes) == 1 and "mediana historico 30d" in notif.mensajes[0]


def test_error_de_api_en_un_producto_no_corta_la_corrida():
    fake = FakeAPI({**rutas_ok(), "/products/MLA27172677/items?offset=0": httpx.Response(500)})
    hist = Historial(":memory:")
    w = wl({"tipo": "precio_max", "valor": 1})
    with cliente(fake, max_reintentos=0) as api:
        res = correr(api, hist, w, Captura())
    assert res.fallo_total and "500" in res.productos[0].error


def test_formato_alerta():
    from ml_ofertas.criterios import Disparo

    o = obs("MLA1", 750000, precio_original=1000000)
    d = Disparo("MLA1", 750000, "z_mad", "mediana historico 30d", 1000000, {"n": 42, "z": 3.1})
    texto = formatear_alerta("Kindle", o, d)
    assert "Precio: $ 750.000 ARS" in texto
    assert "(n=42)" in texto and "25,0%" in texto and "z robusto: 3.1" in texto
    assert pesos(1234.5) == "$ 1.234,50"
