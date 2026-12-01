import logging

import pytest

from ml_ofertas.criterios import Contexto, construir
from ml_ofertas.criterios.base import Criterio, registrar

from .conftest import obs


def ctx(actuales=(), historico=(), min_muestras=8):
    return Contexto("Test", min_muestras, list(actuales), lambda dias: list(historico))


def ofertas(*precios):
    return [obs(f"I{i}", p) for i, p in enumerate(precios)]


# ------------------------------------------------------------------ precio_max
def test_precio_max_incluye_el_borde():
    c = construir({"tipo": "precio_max", "valor": 100})
    ids = [d.item_id for d in c.evaluar(ofertas(99, 100, 101), ctx())]
    assert ids == ["I0", "I1"]


def test_precio_max_no_necesita_muestras():
    c = construir({"tipo": "precio_max", "valor": 100})
    assert len(c.evaluar(ofertas(50), ctx(min_muestras=1000))) == 1


# ------------------------------------------------------------ pocas muestras
@pytest.mark.parametrize(
    "spec",
    [
        {"tipo": "pct_bajo_mediana", "valor": 0.2},
        {"tipo": "z_mad", "valor": 2},
        {"tipo": "percentil", "valor": 5},
    ],
)
def test_estadisticos_no_disparan_con_pocas_muestras(spec, caplog):
    c = construir(spec)
    with caplog.at_level(logging.WARNING):
        assert c.evaluar(ofertas(1), ctx(historico=[100] * 6 + [1], min_muestras=8)) == []
    assert "min_muestras=8" in caplog.text


# --------------------------------------------------------- pct_bajo_mediana
def test_pct_bajo_mediana_umbral():
    c = construir({"tipo": "pct_bajo_mediana", "valor": 0.25})
    hist = [100] * 10
    d = c.evaluar(ofertas(75, 76), ctx(historico=hist))
    assert [x.item_id for x in d] == ["I0"]
    assert d[0].referencia_valor == 100
    assert d[0].descuento_pct == pytest.approx(0.25)


def test_pct_bajo_mediana_referencia_actual():
    c = construir({"tipo": "pct_bajo_mediana", "valor": 0.3, "referencia": "actual"})
    precios = [100, 100, 100, 100, 100, 100, 100, 60]
    d = c.evaluar(ofertas(*precios), ctx(actuales=precios, historico=[]))
    assert [x.item_id for x in d] == ["I7"]


# -------------------------------------------------------------------- z_mad
def test_z_mad_un_solo_outlier():
    hist = [1000, 1010, 990, 1005, 995, 1002, 998, 1001, 999, 600]
    c = construir({"tipo": "z_mad", "valor": 3})
    d = c.evaluar(ofertas(600, 990), ctx(historico=hist))
    assert [x.item_id for x in d] == ["I0"]
    assert d[0].detalle["z"] > 3


def test_z_mad_todos_los_precios_iguales_no_dispara():
    c = construir({"tipo": "z_mad", "valor": 2})
    assert c.evaluar(ofertas(100, 100), ctx(historico=[100] * 20)) == []


def test_z_mad_con_mad_cero_usa_fallback():
    # 9 precios iguales y uno bajo: MAD = 0 pero el outlier tiene que detectarse
    hist = [100] * 9 + [50]
    c = construir({"tipo": "z_mad", "valor": 2.5})
    d = c.evaluar(ofertas(50, 100), ctx(historico=hist))
    assert [x.item_id for x in d] == ["I0"]


def test_z_mad_precio_caro_no_dispara():
    hist = [100, 105, 95, 110, 90, 102, 98, 101]
    c = construir({"tipo": "z_mad", "valor": 1})
    assert c.evaluar(ofertas(200), ctx(historico=hist)) == []


# ---------------------------------------------------------------- percentil
def test_percentil_estrictamente_por_debajo():
    hist = list(range(1, 101))  # p5 = 5.95
    c = construir({"tipo": "percentil", "valor": 5})
    d = c.evaluar(ofertas(5, 5.95, 6), ctx(historico=hist))
    assert [x.item_id for x in d] == ["I0"]


def test_percentil_todos_iguales_no_dispara():
    c = construir({"tipo": "percentil", "valor": 5})
    assert c.evaluar(ofertas(100), ctx(historico=[100] * 20)) == []


# ----------------------------------------------------------- combinadores
def test_any_y_all():
    hist = [100] * 10
    reglas = [{"tipo": "precio_max", "valor": 80}, {"tipo": "pct_bajo_mediana", "valor": 0.1}]
    of = ofertas(70, 85, 95)
    any_ = construir({"tipo": "any", "reglas": reglas}).evaluar(of, ctx(historico=hist))
    all_ = construir({"tipo": "all", "reglas": reglas}).evaluar(of, ctx(historico=hist))
    assert [d.item_id for d in any_] == ["I0", "I1"]
    assert [d.item_id for d in all_] == ["I0"]


def test_combinador_anidado():
    spec = {
        "tipo": "any",
        "reglas": [
            {"tipo": "all", "reglas": [{"tipo": "precio_max", "valor": 50}, {"tipo": "z_mad", "valor": 1}]},
            {"tipo": "precio_max", "valor": 10},
        ],
    }
    d = construir(spec).evaluar(ofertas(5, 40), ctx(historico=[100] * 5))  # z_mad sin muestras
    assert [x.item_id for x in d] == ["I0"]


# ----------------------------------------------------------------- registro
def test_tipo_desconocido():
    with pytest.raises(ValueError, match="desconocido"):
        construir({"tipo": "magia"})


def test_parametro_extra_es_error():
    with pytest.raises(ValueError, match="precio_max"):
        construir({"tipo": "precio_max", "valor": 1, "otra": 2})


def test_registrar_criterio_nuevo_sin_tocar_el_resto():
    @registrar
    class SiempreDispara(Criterio):
        tipo = "test_siempre"

        def evaluar(self, ofertas, ctx):
            from ml_ofertas.criterios import Disparo

            return [Disparo(o.item_id, o.precio, self.tipo, "x", o.precio) for o in ofertas]

    assert len(construir({"tipo": "test_siempre"}).evaluar(ofertas(1, 2), ctx())) == 2
