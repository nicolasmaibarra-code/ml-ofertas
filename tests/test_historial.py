from datetime import date, datetime, timedelta

import pytest

from ml_ofertas.historial import Historial

from .conftest import obs


@pytest.fixture
def hist():
    h = Historial(":memory:")
    yield h
    h.close()


def test_dedup_primera_alerta_y_redisparo(hist):
    assert hist.debe_alertar("P", "I1", 1000, 0.05)
    hist.registrar_alerta("P", "I1", 1000, "precio_max")
    assert not hist.debe_alertar("P", "I1", 1000, 0.05)  # mismo precio
    assert not hist.debe_alertar("P", "I1", 960, 0.05)  # bajo 4%
    assert not hist.debe_alertar("P", "I1", 950, 0.05)  # bajo exactamente 5%: no alcanza
    assert hist.debe_alertar("P", "I1", 940, 0.05)  # bajo 6%
    assert hist.debe_alertar("OTRO", "I1", 1000, 0.05)  # dedup es por producto


def test_dedup_compara_contra_la_ultima_alerta(hist):
    t = datetime(2026, 11, 1)
    hist.registrar_alerta("P", "I1", 1000, "x", t)
    hist.registrar_alerta("P", "I1", 900, "x", t + timedelta(hours=1))
    assert not hist.debe_alertar("P", "I1", 880, 0.05)
    assert hist.debe_alertar("P", "I1", 850, 0.05)


def test_historico_una_muestra_por_item_y_dia(hist):
    ahora = datetime(2026, 11, 30, 20)
    d = ahora.replace(hour=10)
    hist.guardar(
        [
            obs("I1", 100, ts=d, producto_config="P"),
            obs("I1", 90, ts=d + timedelta(hours=2), producto_config="P"),  # ultimo del dia
            obs("I2", 200, ts=d, producto_config="P"),
            obs("I3", 1, ts=d, producto_config="P", pasa_filtro=False),  # excluida
            obs("I1", 80, ts=d - timedelta(days=40), producto_config="P"),  # fuera de ventana
            obs("I9", 5, ts=d, producto_config="OTRO"),
        ]
    )
    assert sorted(hist.precios_historicos("P", 30, ahora)) == [90, 200]


def test_aviso_error_uno_por_dia(hist):
    hoy = date(2026, 11, 30)
    assert hist.reservar_aviso_error("boom", hoy)
    assert not hist.reservar_aviso_error("boom", hoy)
    assert hist.reservar_aviso_error("boom", hoy + timedelta(days=1))
