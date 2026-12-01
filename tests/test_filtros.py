import pytest

from ml_ofertas.filtros import aplicar, contiene_excluida

from .conftest import obs, producto

CRIT = {"tipo": "precio_max", "valor": 1}


@pytest.mark.parametrize(
    "titulo, esperado",
    [
        ("Funda para iPhone 15", "funda"),
        ("FUNDA silicona", "funda"),
        ("Caja Vacía iPhone 15", "caja vacia"),
        ("iPhone 15 128GB Negro", None),
        ("Fundamental Kindle", None),  # palabra completa, no substring
        ("Repuesto - pantalla", "repuesto"),
    ],
)
def test_contiene_excluida(titulo, esperado):
    assert contiene_excluida(titulo, ["funda", "repuesto", "caja vacia"]) == esperado


def test_filtro_condicion_y_moneda():
    p = producto(CRIT)
    assert not aplicar(obs("A", 1, condicion="used"), p).pasa_filtro
    assert not aplicar(obs("B", 1, moneda="USD"), p).pasa_filtro
    assert aplicar(obs("C", 1), p).pasa_filtro


def test_filtro_condicion_null_acepta_todo():
    p = producto(CRIT, condicion=None)
    assert aplicar(obs("A", 1, condicion="used"), p).pasa_filtro


def test_filtro_palabras_guarda_motivo():
    p = producto(CRIT, excluir_palabras=["funda"])
    o = aplicar(obs("A", 1, titulo="Funda iPhone"), p)
    assert not o.pasa_filtro and "funda" in o.motivo_exclusion


def test_filtro_reputacion():
    p = producto(CRIT, reputacion_minima="4_light_green")
    rep = {1: "5_green", 2: "3_yellow", 3: None}.get
    assert aplicar(obs("A", 1, seller_id=1), p, rep).pasa_filtro
    assert not aplicar(obs("B", 1, seller_id=2), p, rep).pasa_filtro
    assert aplicar(obs("C", 1, seller_id=3), p, rep).motivo_exclusion == "reputacion desconocida"
