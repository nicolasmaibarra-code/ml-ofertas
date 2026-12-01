from pathlib import Path

import pytest

from ml_ofertas.config import ConfigError, cargar, parsear

RAIZ = Path(__file__).resolve().parents[1]


def test_watchlist_de_ejemplo_es_valida():
    wl = cargar(RAIZ / "config" / "watchlist.yaml")
    assert len(wl.productos) >= 4


def test_producto_sobreescribe_defaults():
    wl = parsear(
        {
            "defaults": {"min_muestras": 8, "excluir_palabras": ["funda"]},
            "productos": [
                {"nombre": "A", "query": "a", "criterio": {"tipo": "precio_max", "valor": 1}},
                {
                    "nombre": "B",
                    "query": "b",
                    "min_muestras": 3,
                    "criterio": {"tipo": "precio_max", "valor": 1},
                },
            ],
        }
    )
    a, b = wl.productos
    assert a.min_muestras == 8 and b.min_muestras == 3
    assert b.excluir_palabras == ["funda"]


@pytest.mark.parametrize(
    "producto, esperado",
    [
        ({"nombre": "A", "criterio": {"tipo": "precio_max", "valor": 1}}, "query"),
        ({"nombre": "A", "query": "a", "criterio": {"tipo": "nada"}}, "desconocido"),
        ({"nombre": "A", "query": "a", "criterio": {"tipo": "z_mad"}}, "valor"),
        ({"nombre": "A", "query": "a", "criterio": {"tipo": "percentil", "valor": 150}}, "valor"),
        ({"nombre": "A", "query": "a", "criterio": {"tipo": "precio_max", "valor": 1}, "typo": 1}, "typo"),
        (
            {
                "nombre": "A",
                "query": "a",
                "reputacion_minima": "verde",
                "criterio": {"tipo": "precio_max", "valor": 1},
            },
            "reputacion_minima",
        ),
    ],
)
def test_errores_claros(producto, esperado):
    with pytest.raises(ConfigError) as e:
        parsear({"productos": [producto]})
    assert esperado in str(e.value)
    assert "productos[A]" in str(e.value)


def test_nombres_repetidos():
    p = {"nombre": "A", "query": "a", "criterio": {"tipo": "precio_max", "valor": 1}}
    with pytest.raises(ConfigError, match="repetidos"):
        parsear({"productos": [p, p]})


def test_archivo_inexistente(tmp_path):
    with pytest.raises(ConfigError, match="No existe"):
        cargar(tmp_path / "nada.yaml")
