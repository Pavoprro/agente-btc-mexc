"""Stop loss, take profit, comisión y deslizamiento de punta a punta (1-dic): ciclo, SQLite (migración de bases viejas), API, replay y comparar.py."""
import json
import os
import sqlite3

import pandas as pd
from fastapi.testclient import TestClient

from app.ciclo import Agente, Propuesta
from app.main import crear_app
from app.registro import Registro
from app.replay import comprar_y_mantener, replay, velas_hasta
from tests.conftest import CLAVE, velas_validas

CON_FRICCION = dict(costo=0.001, deslizamiento=0.0005, stop_loss=0.05, take_profit=0.10)


def siempre_comprar(ctx):
    return Propuesta(accion="comprar", simbolo="BTCUSDT", fecha_vela=ctx["fecha_vela"], justificacion="prueba: siempre comprar", fuente="llm")


def serie_que_cae(n_plana: int = 70, n_caida: int = 6, precio: float = 60_000.0, paso: float = 0.006) -> pd.DataFrame:
    """Serie sintética con el formato de la auditada: n_plana días casi planos y luego n_caida días cayendo paso (0.6 %) por día."""
    cierres = [precio * (1 + 0.001 * ((i % 3) - 1)) for i in range(n_plana)] + [precio * (1 - paso) ** k for k in range(1, n_caida + 1)]
    fechas = pd.date_range("2026-01-01", periods=len(cierres), freq="D")
    return pd.DataFrame({"fecha": fechas, "open": cierres, "high": [c * 1.001 for c in cierres], "low": [c * 0.999 for c in cierres],
                         "close": cierres, "volume": [100.0] * len(cierres), "quote_volume": [100.0 * c for c in cierres]})


def test_un_ciclo_con_friccion_registra_entrada_y_niveles(cfg, modelo, precios):
    cfg_f = cfg.model_copy(update={**CON_FRICCION, "filtro_sma20": False})
    velas, ahora = velas_validas(precios, 60, len(precios) - 1)
    reg = Registro(":memory:", cfg.capital_inicial)
    ag = Agente(cfg_f, modelo, reg, lambda: velas, proponer=siempre_comprar, reloj=lambda: ahora)
    assert ag.contexto(velas)["niveles"] == {"precio_entrada": None, "stop_loss_precio": None, "take_profit_precio": None}
    ag.iniciar()
    r = ag.ciclo()
    o, cierre = r["orden"], velas[-1].close
    assert r["ciclo"]["accion"] == "comprar" and o["precio_mercado"] == round(cierre, 2) and o["precio"] == round(cierre * 1.0005, 2)
    assert o["stop_loss_precio"] == round(o["precio"] * 0.95, 2) and o["take_profit_precio"] == round(o["precio"] * 1.10, 2) and o["costo"] > 0
    assert r["ciclo"]["patrimonio"] < cfg.capital_inicial                           # comisión + deslizamiento: el día de la compra ya se nota
    assert reg.cuenta().precio_entrada == o["precio"] and reg.ordenes()[-1]["stop_loss_precio"] == o["stop_loss_precio"]
    assert ag.contexto(velas)["niveles"] == {"precio_entrada": o["precio"], "stop_loss_precio": o["stop_loss_precio"], "take_profit_precio": o["take_profit_precio"]}
    e = ag.estado()
    assert e["cuenta"]["precio_entrada"] == o["precio"] and e["cuenta"]["take_profit_precio"] == o["take_profit_precio"]
    assert e["limites"]["stop_loss"] == 0.05 and e["limites"]["take_profit"] == 0.10 and e["limites"]["deslizamiento"] == 0.0005 and e["limites"]["costo"] == 0.001


def test_base_con_esquema_viejo_abre_y_queda_migrada(cfg, tmp_path):
    ruta = str(tmp_path / "vieja.db")
    con = sqlite3.connect(ruta)
    con.executescript("""
      CREATE TABLE estado (id INTEGER PRIMARY KEY CHECK (id = 1), modo TEXT NOT NULL, capital_inicial REAL NOT NULL, efectivo REAL NOT NULL, unidades REAL NOT NULL,
        costos_acum REAL NOT NULL, compra_base REAL NOT NULL, operaciones_cerradas INTEGER NOT NULL, operaciones_ganadoras INTEGER NOT NULL,
        ultima_vela TEXT, actualizado_utc TEXT NOT NULL);
      INSERT INTO estado VALUES (1, 'activo', 50000, 1.5, 0.8, 0, 49998.5, 0, 0, '2026-11-23', 'x');
      CREATE TABLE ordenes (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha_vela TEXT NOT NULL, lado TEXT NOT NULL, precio REAL NOT NULL, cantidad REAL NOT NULL,
        monto REAL NOT NULL, costo REAL NOT NULL, ganancia_operacion REAL, origen TEXT NOT NULL, creado_utc TEXT NOT NULL);
      INSERT INTO ordenes (fecha_vela, lado, precio, cantidad, monto, costo, ganancia_operacion, origen, creado_utc) VALUES ('2026-11-23', 'comprar', 62498.12, 0.8, 49998.5, 0, NULL, 'ciclo', 'x');""")
    con.commit(); con.close()
    reg = Registro(ruta, cfg.capital_inicial)
    c = reg.cuenta()
    assert c.unidades == 0.8 and c.precio_entrada == 0.0 and reg.modo() == "activo"      # posición vieja: sin precio de entrada (el SL/TP no aplica hasta la próxima compra)
    vieja = reg.ordenes()[-1]
    assert vieja["precio"] == 62498.12 and vieja["precio_mercado"] is None and vieja["stop_loss_precio"] is None and vieja["take_profit_precio"] is None
    columnas = {f[1] for f in reg.con.execute("PRAGMA table_info(ordenes)").fetchall()}
    assert {"precio_mercado", "stop_loss_precio", "take_profit_precio"} <= columnas
    c.precio_entrada = 62498.12
    reg.guardar_cuenta(c)
    assert reg.cuenta().precio_entrada == 62498.12
    reg.guardar_orden("2026-11-24", {"lado": "vender", "precio": 60000.0, "cantidad": 0.8, "monto": 48000.0, "costo": 48.0, "ganancia_operacion": -2046.5,
                                     "precio_mercado": 60030.0, "stop_loss_precio": None, "take_profit_precio": None}, "liquidar", c)
    assert reg.ordenes()[-1]["precio_mercado"] == 60030.0 and reg.conteos()["ordenes"] == 2
    reg.cerrar()


def test_api_expone_friccion_y_niveles(cfg, modelo, precios):
    cfg_f = cfg.model_copy(update={**CON_FRICCION, "filtro_sma20": False})
    velas, ahora = velas_validas(precios, 60)
    app = crear_app(cfg_f, modelo, obtener_velas=lambda: velas, registro=Registro(":memory:", cfg.capital_inicial), programar=False, reloj=lambda: ahora,
                    proponer=siempre_comprar)
    c = TestClient(app)
    paper = c.get("/api/salud").json()["paper"]
    assert paper["costo"] == 0.001 and paper["deslizamiento"] == 0.0005 and paper["stop_loss"] == 0.05 and paper["take_profit"] == 0.10
    e = c.get("/api/estado", headers=CLAVE).json()
    assert e["cuenta"]["precio_valoracion"] is None                                   # sin último precio...
    assert e["cuenta"]["precio_entrada"] is None and e["cuenta"]["stop_loss_precio"] is None and e["cuenta"]["take_profit_precio"] is None   # ...pero con las tres claves
    assert {"deslizamiento", "stop_loss", "take_profit"} <= set(e["limites"])
    c.post("/api/agente/iniciar", headers=CLAVE)
    r = c.post("/api/ciclo", headers=CLAVE).json()
    assert r["ciclo"]["accion"] == "comprar"
    e = c.get("/api/estado", headers=CLAVE).json()
    assert e["cuenta"]["precio_entrada"] == r["orden"]["precio"] and e["cuenta"]["stop_loss_precio"] == r["orden"]["stop_loss_precio"]
    b = c.get("/api/bitacora", headers=CLAVE).json()
    assert b["ordenes"][-1]["take_profit_precio"] == r["orden"]["take_profit_precio"] and b["ordenes"][-1]["precio_mercado"] == velas[-1].close


def test_replay_con_stop_loss_de_1_por_ciento_en_serie_que_cae(cfg, modelo):
    precios = serie_que_cae()
    cfg_sl = cfg.model_copy(update={**CON_FRICCION, "stop_loss": 0.01, "filtro_sma20": False})
    desde, hasta = 69, len(precios) - 1                                               # el día 69 compra (propuesta externa); del 70 en adelante cae 0.6 % diario
    r = replay(cfg_sl, modelo, precios, desde, hasta, proponer=siempre_comprar)
    m, ciclos = r["metricas"], r["ciclos"]
    assert ciclos[0]["accion"] == "comprar" and ciclos[0]["bloqueos"] == []
    disparo = next(c for c in ciclos if "stop_loss" in c["bloqueos"])
    assert disparo["accion"] == "vender" and disparo["propuesta"] == "comprar" and disparo["motivo"].startswith("stop loss: cierre")
    assert disparo["precio_ejecucion"] == round(disparo["cierre"] * 0.9995, 2)        # se vende al cierre menos el deslizamiento
    assert m["salidas_stop_loss"] >= 1 and m["salidas_take_profit"] == 0 and m["rechazos_por_motivo"]["stop_loss"] == m["salidas_stop_loss"]
    assert m["costos_totales"] > 0 and m["rendimiento_neto_%"] < 0 and m["operaciones"] >= 1
    assert "costos_totales" in m and all(o["lado"] != "vender" or o["precio_mercado"] is not None for o in r["ordenes"])
    # sin stop loss (take profit lejos) la misma serie se aguanta hasta la liquidación final: más pérdida
    cfg_sin = cfg_sl.model_copy(update={"stop_loss": 0.5})
    r2 = replay(cfg_sin, modelo, precios, desde, hasta, proponer=siempre_comprar)
    assert r2["metricas"]["salidas_stop_loss"] == 0 and r2["metricas"]["rendimiento_neto_%"] < m["rendimiento_neto_%"]


def test_comprar_y_mantener_paga_comision_y_deslizamiento(cfg, precios):
    cfg_f = cfg.model_copy(update=CON_FRICCION)
    hasta = len(precios) - 1
    con = comprar_y_mantener(cfg_f, precios, hasta - 29, hasta)["metricas"]
    sin = comprar_y_mantener(cfg, precios, hasta - 29, hasta)["metricas"]
    assert con["costos_totales"] > 0 and sin["costos_totales"] == 0 and con["rendimiento_neto_%"] < sin["rendimiento_neto_%"]
    assert "salidas_stop_loss" not in con                                             # la pasiva no tiene salidas


def test_comparar_acepta_parametros_y_escribe_el_bloque(tmp_path, monkeypatch):
    import comparar
    salida = os.path.join(str(tmp_path), "c.json")
    monkeypatch.chdir(os.path.join(os.path.dirname(__file__), ".."))
    d = comparar.main(["--dias", "30", "--sin-llm", "--salida", salida, "--costo", "0.001", "--deslizamiento", "0.0005", "--stop-loss", "0.02", "--take-profit", "0.04"])
    assert d["parametros"] == {"costo": 0.001, "deslizamiento": 0.0005, "stop_loss": 0.02, "take_profit": 0.04, "exposicion_max": d["parametros"]["exposicion_max"],
                               "umbral": d["parametros"]["umbral"], "filtro_sma20": d["parametros"]["filtro_sma20"]}
    assert d["costo"] == 0.001
    s = d["estrategias"][0]
    assert {"costos_totales", "salidas_stop_loss", "salidas_take_profit"} <= set(s) and "stop loss de 2 %" in d["lectura"] and "comisión de 0.1 %" in d["lectura"]
    with open(salida, encoding="utf-8") as f:
        assert json.load(f)["parametros"]["take_profit"] == 0.04


def test_comparacion_vieja_sin_parametros_sigue_sirviendo(cfg, modelo, precios, tmp_path):
    ruta = str(tmp_path / "comparacion_vieja.json")
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump({"generado_utc": "x", "ventana": {}, "capital_inicial": 50000.0, "costo": 0.0, "llm": None, "estrategias": [], "lectura": "vieja"}, f)
    velas, ahora = velas_validas(precios, 60)
    app = crear_app(cfg.model_copy(update={"ruta_comparacion": ruta}), modelo, obtener_velas=lambda: velas, registro=Registro(":memory:", cfg.capital_inicial),
                    programar=False, reloj=lambda: ahora)
    d = TestClient(app).get("/api/comparacion", headers=CLAVE).json()
    assert d["lectura"] == "vieja" and d["parametros"] == {"costo": 0.0, "deslizamiento": 0.0, "stop_loss": None, "take_profit": None,
                                                           "exposicion_max": None, "umbral": None, "filtro_sma20": None}
