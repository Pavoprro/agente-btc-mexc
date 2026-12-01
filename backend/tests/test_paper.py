"""Motor Paper: saldo, costo, precisión del par, sin apalancamiento ni cortos, saldo insuficiente."""
import pytest

from app.paper import ErrorPaper, Paper


def test_compra_y_venta_con_costo_cero():
    p = Paper(50_000, 0.0)
    o = p.comprar(70_000.0)
    assert o.lado == "comprar" and o.cantidad == 0.714285 and o.costo == 0           # 50,000 / 70,000 = 0.7142857… → 6 decimales hacia abajo
    assert abs(p.cuenta.efectivo - (50_000 - 0.714285 * 70_000)) < 1e-6 and p.invertido
    assert abs(p.patrimonio(70_000) - 50_000) < 1e-6
    v = p.vender(77_000.0)
    assert v.lado == "vender" and v.cantidad == 0.714285 and not p.invertido
    assert abs(p.cuenta.efectivo - (50_000 + 0.714285 * 7_000)) < 1e-6 and v.ganancia_operacion > 0
    r = p.resumen(77_000)
    assert r["operaciones_cerradas"] == 1 and r["win_rate_%"] == 100.0 and r["rendimiento_neto_%"] > 9.9


def test_el_costo_se_descuenta_antes_de_calcular_las_unidades():
    p = Paper(100_000, 0.001)
    o = p.comprar(68_809.89)
    assert o.monto + o.costo <= 100_000 + 1e-9 and p.cuenta.efectivo >= 0
    assert abs(o.cantidad - 1.451828) < 1e-6                                           # la transición manual del Avance 4
    assert abs(o.costo - o.monto * 0.001) < 1e-9


def test_exposicion_parcial():
    p = Paper(50_000)
    o = p.comprar(50_000.0, fraccion=0.5)
    assert o.cantidad == 0.5 and abs(p.cuenta.efectivo - 25_000) < 1e-6 and abs(p.exposicion(50_000) - 0.5) < 1e-9


def test_sin_apalancamiento_ni_cortos():
    p = Paper(50_000)
    with pytest.raises(ErrorPaper, match="corto"):
        p.vender(70_000)
    p.comprar(70_000)
    with pytest.raises(ErrorPaper, match="apalancamiento"):
        p.comprar(70_000)


def test_saldo_insuficiente():
    p = Paper(50_000)
    p.comprar(70_000)
    assert p.cuenta.efectivo < 1                                                        # queda el residuo del redondeo
    p.vender(70_000)
    p.cuenta.efectivo = 0.5                                                             # simulamos una cuenta casi vacía
    with pytest.raises(ErrorPaper, match="saldo insuficiente"):
        p.comprar(70_000)


def test_precio_invalido():
    p = Paper(50_000)
    for malo in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ErrorPaper):
            p.comprar(malo)


# ---- deslizamiento, precio de entrada y niveles de salida (1-dic) ----
def test_deslizamiento_sube_la_compra_y_baja_la_venta():
    p = Paper(50_000, 0.0, deslizamiento=0.0005)
    o = p.comprar(70_000.0)
    assert o.precio_mercado == 70_000.0 and o.precio == 70_035.0                     # 70,000 × 1.0005, redondeado a 2 decimales
    assert o.cantidad == 0.713928                                                      # floor(50,000 / 70,035 × 1e6) / 1e6: hacia abajo, como siempre
    assert abs(p.cuenta.efectivo - (50_000 - 0.713928 * 70_035.0)) < 1e-6
    v = p.vender(70_000.0)
    assert v.precio_mercado == 70_000.0 and v.precio == 69_965.0                     # 70,000 × 0.9995
    assert v.ganancia_operacion < 0 and p.cuenta.precio_entrada == 0.0                 # ida y vuelta al mismo cierre pierde el deslizamiento
    p2 = Paper(50_000, 0.0, deslizamiento=0.0005)
    assert p2.comprar(61_279.98).precio == round(61_279.98 * 1.0005, 2) == 61_310.62  # redondeo a la precisión del precio


def test_la_compra_registra_entrada_stop_loss_y_take_profit():
    p = Paper(50_000, 0.001, deslizamiento=0.0005, stop_loss=0.05, take_profit=0.10)
    assert p.niveles() == {"precio_entrada": None, "stop_loss_precio": None, "take_profit_precio": None}
    assert p.resumen(70_000)["stop_loss_precio"] is None and p.resumen(70_000)["precio_entrada"] is None
    o = p.comprar(70_000.0)
    assert o.precio == 70_035.0 and o.stop_loss_precio == round(70_035.0 * 0.95, 2) == 66_533.25 and o.take_profit_precio == round(70_035.0 * 1.10, 2) == 77_038.5
    assert p.cuenta.precio_entrada == 70_035.0
    assert p.niveles() == {"precio_entrada": 70_035.0, "stop_loss_precio": 66_533.25, "take_profit_precio": 77_038.5}
    r = p.resumen(70_000.0)
    assert r["precio_entrada"] == 70_035.0 and r["stop_loss_precio"] == 66_533.25 and r["take_profit_precio"] == 77_038.5
    assert abs(o.costo - o.monto * 0.001) < 1e-9 and o.monto + o.costo <= 50_000 + 1e-9
    v = p.vender(66_000.0)
    assert v.stop_loss_precio is None and v.take_profit_precio is None and v.precio_mercado == 66_000.0   # las ventas no llevan niveles
    assert p.niveles()["precio_entrada"] is None and p.cuenta.precio_entrada == 0.0


def test_sin_stop_loss_ni_take_profit_los_niveles_son_none():
    p = Paper(50_000, deslizamiento=0.0)
    o = p.comprar(70_000.0)
    assert o.precio == 70_000.0 and o.stop_loss_precio is None and o.take_profit_precio is None
    assert p.niveles() == {"precio_entrada": 70_000.0, "stop_loss_precio": None, "take_profit_precio": None}
    with pytest.raises(ValueError):
        Paper(50_000, stop_loss=1.5)
    with pytest.raises(ValueError):
        Paper(50_000, deslizamiento=-0.1)
