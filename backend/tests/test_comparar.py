"""La comparación del §16 sin red ni Ollama: replay con el mismo ciclo y el mismo Paper, estrategia pasiva y el script comparar.py."""
import csv
import json
import os
import subprocess
import sys

from app.ciclo import Propuesta
from app.replay import comprar_y_mantener, max_drawdown_pct, replay, velas_hasta

BACKEND = os.path.join(os.path.dirname(__file__), "..")
CLAVES = {"rendimiento_neto_%", "patrimonio_final", "operaciones", "win_rate_%", "max_drawdown_%", "latencia_media_ms", "ciclos",
          "propuestas", "rechazadas", "rechazos_por_motivo", "respaldos", "coincide_con_regla_%"}


def test_velas_hasta_arma_la_ventana_validada(precios):
    velas, ahora = velas_hasta(precios, len(precios) - 1)
    assert len(velas) == 60 and velas[-1].fecha == precios.fecha.iloc[-1].strftime("%Y-%m-%d") and velas[-1].close == float(precios.close.iloc[-1])
    assert 0 < (ahora * 1000 - velas[-1].cierre_ms) / 3_600_000 < 36          # el agente la ve media vela después, sin dato atrasado


def test_replay_sin_llm_de_30_velas(cfg, modelo, precios):
    hasta = len(precios) - 1
    r = replay(cfg, modelo, precios, hasta - 29, hasta)
    m = r["metricas"]
    assert len(r["ciclos"]) == 30 and len(r["curva"]) == 30 and m["ciclos"] == 30
    assert CLAVES <= set(m) and set(m["propuestas"]) == {"comprar", "mantener", "vender"} and sum(m["propuestas"].values()) == 30
    assert all(c["fuente"] == "regla" for c in r["ciclos"]) and m["respaldos"] == 0 and m["coincide_con_regla_%"] == 100.0
    assert [c["fecha"] for c in r["curva"]] == sorted(c["fecha"] for c in r["curva"]) and r["curva"][-1]["fecha"] == precios.fecha.iloc[-1].strftime("%Y-%m-%d")
    assert abs(m["rendimiento_neto_%"] - 100 * (m["patrimonio_final"] / cfg.capital_inicial - 1)) < 1e-9
    assert abs(r["cuenta_final"]["patrimonio"] - r["curva"][-1]["patrimonio"]) < 1e-6
    assert r["cuenta_final"]["unidades"] == 0                                   # al terminar se liquida al último cierre (§9)
    assert m["max_drawdown_%"] <= 0 and m["latencia_media_ms"] > 0 and not r["errores"]
    assert m["rechazadas"] == sum(c["propuesta"] != c["accion"] for c in r["ciclos"]) == sum(m["rechazos_por_motivo"].values())
    assert m["operaciones"] == sum(o["lado"] == "vender" for o in r["ordenes"])


def test_replay_con_propuesta_externa(cfg, modelo, precios):
    hasta = len(precios) - 1
    siempre_comprar = lambda ctx: Propuesta(accion="comprar", simbolo="BTCUSDT", fecha_vela=ctx["fecha_vela"], justificacion="prueba: siempre comprar", fuente="llm")
    r = replay(cfg, modelo, precios, hasta - 29, hasta, proponer=siempre_comprar)
    m = r["metricas"]
    assert m["propuestas"] == {"comprar": 30, "mantener": 0, "vender": 0} and m["respaldos"] == 0
    assert m["rechazadas"] == sum(c["propuesta"] != c["accion"] for c in r["ciclos"]) > 0        # ya invertido / filtro SMA20 bloquean compras
    assert set(m["rechazos_por_motivo"]) <= {"ya_invertido", "filtro_sma20", "perdida_diaria", "saldo_insuficiente", "paper", "stop_loss", "take_profit"}   # SL/TP desde el 1-dic
    assert sum(m["rechazos_por_motivo"].values()) >= m["rechazadas"] and 0 <= m["coincide_con_regla_%"] < 100
    assert all(c["fuente"] == "llm" for c in r["ciclos"])

    def ollama_caido(ctx):
        raise ConnectionError("Ollama no responde en 127.0.0.1:11434")
    r2 = replay(cfg, modelo, precios, hasta - 29, hasta, proponer=ollama_caido)
    m2 = r2["metricas"]
    assert m2["respaldos"] == 30 == m2["ciclos"] and m2["coincide_con_regla_%"] == 100.0
    assert len(r2["errores"]) == 30 and all(e["tipo"] == "llm" for e in r2["errores"])
    sin = replay(cfg, modelo, precios, hasta - 29, hasta)["metricas"]
    assert m2["rendimiento_neto_%"] == sin["rendimiento_neto_%"]              # el respaldo es exactamente la regla


def test_comprar_y_mantener_reproduce_el_rendimiento_del_precio(cfg, precios):
    hasta = len(precios) - 1
    desde = hasta - 29
    r = comprar_y_mantener(cfg, precios, desde, hasta)
    m = r["metricas"]
    esperado = 100 * (float(precios.close.iloc[hasta]) / float(precios.close.iloc[desde]) - 1)
    assert abs(m["rendimiento_neto_%"] - esperado) < 1e-3                       # solo difiere por el redondeo a 6 decimales de BTC
    assert m["operaciones"] == 1 and m["latencia_media_ms"] == 0.0 and m["rechazadas"] == 0 and m["ciclos"] == 30 and len(r["curva"]) == 30
    assert m["win_rate_%"] == (100.0 if esperado > 0 else 0.0) and r["cuenta_final"]["unidades"] == 0
    assert m["max_drawdown_%"] <= 0 and r["ordenes"][0]["lado"] == "comprar" and r["ordenes"][-1]["origen"] == "liquidar"


def test_max_drawdown():
    assert max_drawdown_pct([100, 110, 99, 120, 90]) == 100 * (90 / 120 - 1)
    assert max_drawdown_pct([100, 101, 102]) == 0.0


def test_comparar_py_escribe_json_y_csv_sin_llm(tmp_path):
    salida = os.path.join(str(tmp_path), "comparacion.json")
    env = {**os.environ, "PYTHONUTF8": "1", "API_KEY": "clave-de-prueba-0123456789"}
    # --costo 0 --deslizamiento 0: la prueba se escribió antes del 1-dic (costo 0 %) y comprueba d["costo"] == 0; las fricciones por defecto
    # (0.10 % + 0.05 %) y el bloque "parametros" se prueban en test_sl_tp.py
    p = subprocess.run([sys.executable, "-X", "utf8", "comparar.py", "--dias", "30", "--sin-llm", "--salida", salida, "--costo", "0", "--deslizamiento", "0"],
                       cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert p.returncode == 0, p.stdout + p.stderr
    with open(salida, encoding="utf-8") as f:
        d = json.load(f)
    assert {"generado_utc", "ventana", "capital_inicial", "costo", "llm", "estrategias", "lectura", "con_llm_omitida"} <= set(d)
    assert d["llm"] is None and d["capital_inicial"] == 50_000.0 and d["costo"] == 0.0 and d["ventana"]["dias"] == 30
    assert d["parametros"]["costo"] == 0.0 and d["parametros"]["deslizamiento"] == 0.0 and d["parametros"]["stop_loss"] == 0.05 and d["parametros"]["take_profit"] == 0.10
    assert [e["clave"] for e in d["estrategias"]] == ["sin_llm", "comprar_y_mantener"]
    for e in d["estrategias"]:
        assert {"etiqueta", "rendimiento_neto_%", "patrimonio_final", "operaciones", "win_rate_%", "max_drawdown_%", "latencia_media_ms", "ciclos",
                "propuestas", "rechazadas", "rechazos_por_motivo", "curva"} <= set(e)
        assert len(e["curva"]) == 30 and e["curva"][0]["fecha"] == d["ventana"]["desde"] and e["curva"][-1]["fecha"] == d["ventana"]["hasta"]
    assert "respaldos" not in d["estrategias"][0] and "ventana de 30 días" in d["lectura"]
    with open(os.path.join(str(tmp_path), "comparacion.csv"), encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    assert [f["clave"] for f in filas] == ["sin_llm", "comprar_y_mantener"] and float(filas[1]["operaciones"]) == 1
    with open(os.path.join(str(tmp_path), "comparacion_curvas.csv"), encoding="utf-8") as f:
        curvas = list(csv.DictReader(f))
    assert len(curvas) == 30 and set(curvas[0]) == {"fecha", "sin_llm", "comprar_y_mantener"}
