import pytest

from ml_ofertas import estadistica as est


# Valores esperados calculados con numpy.percentile (interpolacion lineal)
@pytest.mark.parametrize("p, esperado", [(0, 1.0), (5, 1.6), (25, 3.5), (50, 7.0), (90, 10.8), (100, 12.0)])
def test_percentil_igual_a_numpy(p, esperado):
    xs = [10, 3, 7, 1, 9, 12, 4]
    assert est.percentil(xs, p) == pytest.approx(esperado)


def test_mad_basico():
    assert est.mad([1, 2, 3, 4, 100]) == 1


def test_z_robusto_todos_iguales_es_none():
    assert est.z_robusto(100, [100] * 10) is None


def test_z_robusto_mad_cero_usa_desvio_medio():
    xs = [100] * 9 + [50]  # MAD = 0, pero hay dispersion
    z = est.z_robusto(50, xs)
    assert z is not None and z > 0


def test_muestra_vacia():
    with pytest.raises(ValueError):
        est.mediana([])
