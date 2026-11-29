"""probar_localia.py (la prueba de Local IA en la Ibero): con el gateway simulado, dos pruebas responden, el ciclo con el proveedor cambiado
respeta la idempotencia por vela, el proveedor regresa a ollama y la evidencia y la bitácora se escriben sin la clave."""
import json

import httpx
from fastapi.testclient import TestClient

import probar_localia as pl
from app.llm import SelectorLlm
from app.main import crear_app
from app.registro import Registro
from tests.conftest import CLAVE, velas_validas
from tests.test_llm import localia, proponente, respuesta_valida


def test_probar_localia_dos_veces_ciclo_idempotente_y_evidencia_sin_clave(cfg, modelo, precios, tmp_path):
    velas, ahora = velas_validas(precios, 60)
    cfg2 = cfg.model_copy(update={"llm_modelo": "llama3.2:3b", "localia_clave": "clave-localia-del-alumno", "llm_proveedor": "ollama"})
    sel = SelectorLlm(cfg2, {"ollama": proponente(cfg2, respuesta_valida(velas, "mantener")), "localia": localia(cfg2, respuesta_valida(velas, "comprar"))})
    reg = Registro(":memory:", cfg.capital_inicial)
    c = TestClient(crear_app(cfg2, modelo, obtener_velas=lambda: velas, registro=reg, programar=False, proponer=sel, reloj=lambda: ahora))
    c.headers.update(CLAVE)
    c.post("/api/agente/iniciar")

    res = pl.probar(c, veces=2, ciclo=True)
    assert [p["ok"] for p in res["pruebas"]] == [True, True]
    assert all(p["modelo"] == "qwen2.5-coder:14b" and p["propuesta"]["accion"] == "comprar" and p["propuesta"]["latencia_ms"] > 0 for p in res["pruebas"])
    assert res["ciclo"]["proveedor_antes"] == "ollama" and res["ciclo"]["resultado"]["duplicado"] is False
    assert res["ciclo"]["resultado"]["ciclo"]["llm"] == "localia:qwen2.5-coder:14b" and "variables" not in res["ciclo"]["resultado"]["ciclo"]
    assert res["proveedor_final"] == "ollama" and reg.conteos()["ciclos"] == 1

    res2 = pl.probar(c, veces=1, ciclo=True)                     # la misma vela otra vez: no se repite
    assert res2["ciclo"]["resultado"]["duplicado"] is True and reg.conteos()["ciclos"] == 1

    ev, bit = tmp_path / "e.json", tmp_path / "b.md"
    bit.write_text("# Bitácora\n", encoding="utf-8")
    pl.guardar(res, str(ev), str(bit))
    texto = bit.read_text(encoding="utf-8")
    assert "Local IA" in texto and "2 de 2 respondieron" in texto and "ciclo nuevo" in texto and "Proveedor activo al terminar: ollama" in texto
    assert json.loads(ev.read_text(encoding="utf-8"))["veces"] == 2
    assert "clave-localia" not in texto and "clave-localia" not in ev.read_text(encoding="utf-8")


def test_probar_localia_gateway_caido_no_cambia_proveedor(cfg, modelo, precios):
    velas, ahora = velas_validas(precios, 60)
    cfg2 = cfg.model_copy(update={"llm_modelo": "llama3.2:3b", "localia_clave": "x", "llm_proveedor": "ollama"})
    sel = SelectorLlm(cfg2, {"ollama": proponente(cfg2, respuesta_valida(velas)), "localia": localia(cfg2, httpx.ConnectTimeout("sin red"))})
    c = TestClient(crear_app(cfg2, modelo, obtener_velas=lambda: velas, registro=Registro(":memory:", cfg.capital_inicial), programar=False, proponer=sel, reloj=lambda: ahora))
    c.headers.update(CLAVE)
    res = pl.probar(c, veces=2, ciclo=True)
    assert [p["ok"] for p in res["pruebas"]] == [False, False] and all("ConnectTimeout" in p["error"] for p in res["pruebas"])
    assert res["ciclo"] is None and "0 de 2 respondieron" in pl.renglones_bitacora(res)
