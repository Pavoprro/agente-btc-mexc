"""Escalón 3: el LLM local (Ollama) propone en JSON con esquema cerrado y el backend lo valida; si falla, el ciclo cae a la regla.
Sin red: Ollama se simula con httpx.MockTransport inyectado como cliente. Cubre el escenario "Ollama detenido" del §15 (b), tiempo
agotado (d), JSON inválido / fuera de esquema / de otra vela (c), modelo no instalado (e), que el LLM nunca ve claves ni límites (f),
y las rutas /api/salud, /api/llm y el evento acceso_rechazado del 401 (g, h)."""
import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ciclo import Agente
from app.llm import ErrorLlm, ProponenteLocalIA, ProponenteOllama, SelectorLlm, hardware
from app.main import crear_app
from app.registro import Registro
from tests.conftest import CLAVE, velas_validas


def ollama_simulado(contenido, estado=200, peticiones=None, version="0.12.3"):
    """Transporte que responde como Ollama: /api/version, /api/tags y /api/chat con `contenido` (dict → JSON, str tal cual, excepción → se lanza)."""
    def manejar(req: httpx.Request) -> httpx.Response:
        if peticiones is not None:
            peticiones.append(req)
        if req.url.path == "/api/version":
            return httpx.Response(200, json={"version": version})
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llama3.2:3b"}, {"name": "qwen2.5:1.5b"}]})
        if isinstance(contenido, Exception):
            raise contenido
        if estado != 200:
            return httpx.Response(estado, json={"error": contenido})
        texto = contenido if isinstance(contenido, str) else json.dumps(contenido, ensure_ascii=False)
        return httpx.Response(200, json={"model": "llama3.2:3b", "message": {"role": "assistant", "content": texto}, "done": True})
    return httpx.MockTransport(manejar)


def proponente(cfg, contenido, estado=200, peticiones=None, **cfg_extra):
    cfg_llm = cfg.model_copy(update={"llm_modelo": "llama3.2:3b", "llm_timeout_s": 5.0, **cfg_extra})
    return ProponenteOllama(cfg_llm, cliente=httpx.Client(transport=ollama_simulado(contenido, estado, peticiones)))


def agente_con(cfg, modelo, precios, prop):
    velas, ahora = velas_validas(precios, 60, len(precios) - 1)
    cfg_ag = getattr(prop, "cfg", cfg)                                              # la misma config (con llm_modelo) que ve el proponente
    ag = Agente(cfg_ag, modelo, Registro(":memory:", cfg.capital_inicial), lambda: velas, proponer=prop, reloj=lambda: ahora)
    ag.iniciar()
    return ag, velas


def respuesta_valida(velas, accion="comprar"):
    return {"accion": accion, "simbolo": "BTCUSDT", "fecha_vela": velas[-1].fecha,
            "justificacion": f"El estimado supera el umbral y el cierre {velas[-1].close:,.0f} está sobre la SMA20: {accion}."}


# (a) propuesta válida: fuente llm, latencia, modelo, y pasa por riesgo igual que la regla
def test_propuesta_valida_del_llm_pasa_por_riesgo_y_se_registra(cfg, modelo, precios):
    velas, _ = velas_validas(precios, 60, len(precios) - 1)
    prop = proponente(cfg, respuesta_valida(velas, "comprar"))
    ag, velas = agente_con(cfg, modelo, precios, prop)
    r = ag.ciclo()
    c = r["ciclo"]
    assert c["fuente"] == "llm" and c["propuesta"] == "comprar" and c["llm_ms"] is not None and c["llm_ms"] > 0
    assert prop.ultima_latencia_ms == c["llm_ms"] and "SMA20" in c["respuesta_llm"]
    assert c["accion"] in ("comprar", "mantener") and c["motivo"]                       # riesgo decide; el LLM solo propone
    if c["accion"] == "mantener":
        assert c["bloqueos"]                                                            # si no compró, fue por un límite determinista
    guardado = ag.reg.ciclo_existe(c["fecha_vela"])
    assert guardado["llm_ms"] == c["llm_ms"] and guardado["respuesta_llm"] == c["respuesta_llm"] and guardado["llm"] == "ollama:llama3.2:3b"
    assert ag.reg.conteos()["errores"] == 0
    p = prop({"activo": "BTCUSDT", "fecha_vela": velas[-1].fecha, "cierre": velas[-1].close, "estimado": 0.002, "umbral": 0.001, "senal_regla": "comprar",
              "dist_sma20": 0.01, "vol20": 0.02, "invertido": False, "unidades": 0.0, "efectivo": 50_000.0, "patrimonio": 50_000.0})
    assert p.fuente == "llm" and p.modelo_llm == "ollama:llama3.2:3b" and p.latencia_ms > 0


# (b) Ollama detenido (escenario del §15): el ciclo sigue con la regla y queda un error tipo "llm"
def test_ollama_detenido_cae_a_la_regla_y_registra_error_llm(cfg, modelo, precios):
    prop = proponente(cfg, httpx.ConnectError("[WinError 10061] No se puede establecer una conexión"))
    ag, _ = agente_con(cfg, modelo, precios, prop)
    r = ag.ciclo()
    c = r["ciclo"]
    assert not r["duplicado"] and c["fuente"] == "regla (respaldo)"
    assert c["justificacion"].startswith("Ollama sin respuesta (ConnectError)") and "regla del Avance 5" in c["justificacion"]
    err = ag.reg.errores()[-1]
    assert err["tipo"] == "llm" and "ConnectError" in err["detalle"] and err["fecha_vela"] == c["fecha_vela"]
    assert c["respuesta_llm"] is None and ag.reg.conteos()["ciclos"] == 1
    with pytest.raises(ErrorLlm):
        prop({"activo": "BTCUSDT", "fecha_vela": "2026-01-01", "cierre": 1.0, "estimado": 0.0, "umbral": 0.001, "invertido": False, "unidades": 0.0, "efectivo": 1.0})
    assert not issubclass(ErrorLlm, ValueError)                    # para que caiga en "llm" y no en "propuesta_invalida"


# (c) JSON inválido / acción fuera del enum / otra vela → propuesta_invalida y respaldo
@pytest.mark.parametrize("contenido, pista", [
    ("Creo que conviene comprar porque {", "JSON inválido"),
    ({"accion": "apalancar", "simbolo": "BTCUSDT", "fecha_vela": "FECHA", "justificacion": "fuera del esquema"}, "accion"),
    ({"accion": "comprar", "simbolo": "BTCUSDT", "fecha_vela": "2020-01-01", "justificacion": "vela equivocada"}, "no corresponde"),
    ({"accion": "comprar", "simbolo": "ETHUSDT", "fecha_vela": "FECHA", "justificacion": "símbolo equivocado"}, "no corresponde"),
    ({"accion": "comprar", "simbolo": "BTCUSDT"}, "justificacion"),
    ("[1, 2, 3]", "JSON inválido"),
])
def test_respuesta_fuera_de_esquema_es_propuesta_invalida(cfg, modelo, precios, contenido, pista):
    velas, _ = velas_validas(precios, 60, len(precios) - 1)
    if isinstance(contenido, dict) and contenido.get("fecha_vela") == "FECHA":
        contenido = {**contenido, "fecha_vela": velas[-1].fecha}
    ag, _ = agente_con(cfg, modelo, precios, proponente(cfg, contenido))
    c = ag.ciclo()["ciclo"]
    err = ag.reg.errores()[-1]
    assert c["fuente"] == "regla (respaldo)" and err["tipo"] == "propuesta_invalida" and pista in err["detalle"]
    assert "propuesta del LLM inválida" in c["justificacion"]


# (d) tiempo agotado → "llm"
def test_tiempo_agotado_es_error_llm(cfg, modelo, precios):
    ag, _ = agente_con(cfg, modelo, precios, proponente(cfg, httpx.ReadTimeout("tardó más de 5 s")))
    c = ag.ciclo()["ciclo"]
    err = ag.reg.errores()[-1]
    assert c["fuente"] == "regla (respaldo)" and err["tipo"] == "llm" and "ReadTimeout" in err["detalle"]
    assert "ReadTimeout" in c["justificacion"]


# (e) modelo no instalado (404) → "llm" con la instrucción ollama pull
def test_modelo_no_instalado_dice_ollama_pull(cfg, modelo, precios):
    ag, _ = agente_con(cfg, modelo, precios, proponente(cfg, "model 'llama3.2:3b' not found", estado=404))
    c = ag.ciclo()["ciclo"]
    err = ag.reg.errores()[-1]
    assert c["fuente"] == "regla (respaldo)" and err["tipo"] == "llm" and "ollama pull llama3.2:3b" in err["detalle"]


# (f) lo que se manda a Ollama: esquema cerrado, contexto resumido, sin claves ni límites; Authorization solo con llm_clave
def test_el_llm_no_ve_claves_ni_limites_y_authorization_solo_con_clave(cfg, modelo, precios):
    velas, _ = velas_validas(precios, 60, len(precios) - 1)
    for clave in ("", "clave-del-gateway-123"):
        peticiones = []
        prop = proponente(cfg, respuesta_valida(velas, "mantener"), peticiones=peticiones, llm_clave=clave)
        ag, _ = agente_con(cfg, modelo, precios, prop)
        ag.ciclo()
        chats = [p for p in peticiones if p.url.path == "/api/chat"]
        assert len(chats) == 1
        req = chats[0]
        cuerpo = json.loads(req.content)
        texto = req.content.decode("utf-8")
        for prohibido in ("api_key", "clave-de-prueba", "perdida_diaria", "exposicion", "nominal_minimo", "max_antiguedad", "r_lag0", "variables"):
            assert prohibido not in texto, prohibido
        assert cuerpo["model"] == "llama3.2:3b" and cuerpo["stream"] is False and cuerpo["format"]["required"] == ["accion", "simbolo", "fecha_vela", "justificacion"]
        assert cuerpo["format"]["properties"]["accion"]["enum"] == ["comprar", "mantener", "vender"] and cuerpo["options"]["temperature"] == 0.0
        assert [m["role"] for m in cuerpo["messages"]] == ["system", "user"]
        ctx = json.loads(cuerpo["messages"][1]["content"])
        assert set(ctx) == {"activo", "fecha_vela", "cierre", "estimado_%", "umbral_%", "senal_regla", "dist_sma20_%", "vol20_%", "invertido", "unidades", "efectivo", "patrimonio",
                            "niveles"}                           # niveles (entrada, SL, TP de la posición): el LLM los ve, pero los aplica el riesgo (1-dic)
        assert ctx["fecha_vela"] == velas[-1].fecha and ctx["cierre"] == velas[-1].close and ctx["senal_regla"] in ("comprar", "efectivo")
        if clave:
            assert req.headers.get("Authorization") == f"Bearer {clave}"
        else:
            assert "authorization" not in {k.lower() for k in req.headers}


# (g) /api/salud muestra el bloque llm del contrato; /api/llm es privada
def test_salud_y_api_llm(cfg, modelo, precios, tmp_path):
    velas, ahora = velas_validas(precios, 60)
    prop = proponente(cfg, respuesta_valida(velas, "mantener"), ruta_comparacion=str(tmp_path / "no_existe.json"))
    app = crear_app(prop.cfg, modelo, obtener_velas=lambda: velas, registro=Registro(":memory:", cfg.capital_inicial), programar=False, proponer=prop, reloj=lambda: ahora)
    c = TestClient(app)
    llm = c.get("/api/salud").json()["llm"]
    assert {"modelo", "url", "configurado", "disponible", "version_ollama", "hardware", "ultima_latencia_ms", "proveedor", "proveedores"} <= set(llm)
    assert llm["modelo"] == "llama3.2:3b" and llm["configurado"] is True and llm["disponible"] is True and llm["version_ollama"] == "0.12.3"
    assert llm["proveedor"] == "ollama" and llm["proveedores"]["localia"] is None and llm["proveedores"]["ollama"]["modelo"] == "llama3.2:3b"
    assert set(llm["hardware"]) == {"cpu", "ram_gb", "gpu"} and isinstance(llm["hardware"]["ram_gb"], (int, float))
    assert c.get("/api/llm").status_code == 401 and c.get("/api/llm?probar=false", headers={"X-API-Key": "mala"}).status_code == 401
    r = c.get("/api/llm?probar=false", headers=CLAVE)
    assert r.status_code == 200 and r.json()["prueba"] is None and r.json()["modelos_instalados"] == ["llama3.2:3b", "qwen2.5:1.5b"]
    r = c.get("/api/llm", headers=CLAVE).json()
    assert r["prueba"]["accion"] == "mantener" and r["prueba"]["latencia_ms"] > 0 and r["prueba"]["fecha_vela"] == velas[-1].fecha
    assert r["prueba"]["proveedor"] == "ollama" and r["prueba"]["modelo"] == "ollama:llama3.2:3b"
    assert r["ultima_latencia_ms"] == r["prueba"]["latencia_ms"]
    b = c.get("/api/bitacora", headers=CLAVE).json()
    assert b["ciclos"] == [] and any(e["tipo"] == "llm" and "LLM configurado" in e["detalle"] for e in b["eventos"])   # la prueba no escribe ciclos
    assert c.get("/api/comparacion", headers=CLAVE).status_code == 404                                                  # aún no se corre comparar.py


def test_sin_llm_configurado_salud_informa_igual_y_api_llm_lo_dice(cfg, modelo, precios):
    velas, ahora = velas_validas(precios, 60)
    app = crear_app(cfg, modelo, obtener_velas=lambda: velas, registro=Registro(":memory:", cfg.capital_inicial), programar=False, reloj=lambda: ahora)
    c = TestClient(app)
    llm = c.get("/api/salud").json()["llm"]
    assert llm["modelo"] is None and llm["configurado"] is False and isinstance(llm["disponible"], bool) and "hardware" in llm
    r = c.get("/api/llm", headers=CLAVE).json()
    assert "LLM_MODELO" in r["prueba"]["error"] and r["configurado"] is False and r["proveedores"] == {"ollama": None, "localia": None}


def test_comparacion_devuelve_el_json_cuando_existe(cfg, modelo, precios, tmp_path):
    ruta = tmp_path / "comparacion.json"
    ruta.write_text(json.dumps({"estrategias": [], "lectura": "prueba"}), encoding="utf-8")
    velas, ahora = velas_validas(precios, 60)
    app = crear_app(cfg.model_copy(update={"ruta_comparacion": str(ruta)}), modelo, obtener_velas=lambda: velas, registro=Registro(":memory:", cfg.capital_inicial),
                    programar=False, reloj=lambda: ahora)
    r = TestClient(app).get("/api/comparacion", headers=CLAVE)
    assert r.status_code == 200 and r.json()["lectura"] == "prueba"


# (h) cada 401 deja un evento acceso_rechazado, sin la clave recibida
def test_401_deja_evento_acceso_rechazado(cfg, modelo, precios):
    velas, ahora = velas_validas(precios, 60)
    reg = Registro(":memory:", cfg.capital_inicial)
    c = TestClient(crear_app(cfg, modelo, obtener_velas=lambda: velas, registro=reg, programar=False, reloj=lambda: ahora))
    assert c.get("/api/estado").status_code == 401
    assert c.get("/api/estado", headers={"X-API-Key": "clave-equivocada-xyz"}).status_code == 401
    ev = [e for e in reg.eventos() if e["tipo"] == "acceso_rechazado"]
    assert len(ev) == 2 and all("/api/estado" in e["detalle"] for e in ev)
    assert all("clave-equivocada" not in e["detalle"] and "xyz" not in e["detalle"] for e in ev)
    assert c.get("/api/estado", headers=CLAVE).status_code == 200
    assert len([e for e in reg.eventos() if e["tipo"] == "acceso_rechazado"]) == 2


def test_hardware_nunca_falla():
    hw = hardware()
    assert set(hw) == {"cpu", "ram_gb", "gpu"} and isinstance(hw["cpu"], str) and hw["ram_gb"] >= 0 and (hw["gpu"] is None or isinstance(hw["gpu"], str))


def test_migracion_agrega_columnas_a_base_vieja(cfg, tmp_path):
    import sqlite3
    ruta = str(tmp_path / "vieja.db")
    con = sqlite3.connect(ruta)
    con.executescript("""CREATE TABLE ciclos (fecha_vela TEXT PRIMARY KEY, cierre REAL NOT NULL, vela_cerrada_utc TEXT NOT NULL, estimado REAL NOT NULL, variables TEXT NOT NULL,
      propuesta TEXT NOT NULL, fuente TEXT NOT NULL, justificacion TEXT NOT NULL, accion TEXT NOT NULL, motivo TEXT NOT NULL, bloqueos TEXT NOT NULL,
      precio_ejecucion REAL, cantidad REAL, costo REAL, efectivo REAL NOT NULL, unidades REAL NOT NULL, patrimonio REAL NOT NULL,
      latencia_ms REAL NOT NULL, modelo TEXT NOT NULL, llm TEXT, creado_utc TEXT NOT NULL);
      INSERT INTO ciclos VALUES ('2026-11-23', 61279.98, 'x', -0.0027, '{}', 'mantener', 'regla', 'j', 'mantener', 'm', '[]', NULL, NULL, NULL, 50000, 0, 50000, 556, 'v2', NULL, 'x');""")
    con.commit(); con.close()
    reg = Registro(ruta, cfg.capital_inicial)
    viejo = reg.ultimo_ciclo()
    assert viejo["llm_ms"] is None and viejo["respuesta_llm"] is None and viejo["cierre"] == 61279.98
    reg.cerrar()


# ---- segundo proveedor: "Local IA" (gateway OpenAI-compatible del profesor); sin red, con transporte simulado ----
def localia_simulado(contenido, estado=200, peticiones=None):
    def manejar(req: httpx.Request) -> httpx.Response:
        if peticiones is not None:
            peticiones.append(req)
        if isinstance(contenido, Exception):
            raise contenido
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen2.5-coder:14b"}, {"id": "llama3.1:8b"}]}, headers={"server": "localia/1.0"})
        if estado != 200:
            return httpx.Response(estado, json={"error": {"message": contenido}})
        texto = contenido if isinstance(contenido, str) else json.dumps(contenido, ensure_ascii=False)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": texto}}], "usage": {"total_tokens": 300}})
    return httpx.MockTransport(manejar)


def localia(cfg, contenido, estado=200, peticiones=None, **cfg_extra):
    cfg_l = cfg.model_copy(update={"localia_clave": "clave-localia-del-alumno", "llm_proveedor": "localia", **cfg_extra})
    return ProponenteLocalIA(cfg_l, cliente=httpx.Client(transport=localia_simulado(contenido, estado, peticiones)))


def test_localia_propuesta_valida_con_vallas_json(cfg, modelo, precios):
    velas, _ = velas_validas(precios, 60, len(precios) - 1)
    texto = "```json\n" + json.dumps(respuesta_valida(velas, "mantener"), ensure_ascii=False) + "\n```"    # el gateway a veces envuelve en vallas
    prop = localia(cfg, texto)
    ag, _ = agente_con(cfg, modelo, precios, prop)
    c = ag.ciclo()["ciclo"]
    assert c["fuente"] == "llm" and c["propuesta"] == "mantener" and c["llm"] == "localia:qwen2.5-coder:14b" and c["llm_ms"] > 0
    assert c["respuesta_llm"].startswith("```json") and ag.reg.conteos()["errores"] == 0
    assert prop.disponible() and prop.modelos() == ["qwen2.5-coder:14b", "llama3.1:8b"] and prop.version() == "localia/1.0"
    i = prop.info()
    assert i["proveedor"] == "localia" and i["modelo"] == "qwen2.5-coder:14b" and i["hardware"]["cpu"] == "servidor del profesor" and i["configurado"]


def test_localia_401_es_error_llm_que_dice_revisar_la_clave(cfg, modelo, precios):
    ag, _ = agente_con(cfg, modelo, precios, localia(cfg, "invalid api key", estado=401))
    c = ag.ciclo()["ciclo"]
    err = ag.reg.errores()[-1]
    assert c["fuente"] == "regla (respaldo)" and err["tipo"] == "llm" and "rechazó la clave (401)" in err["detalle"] and "LOCALIA_CLAVE" in err["detalle"]
    assert "clave-localia" not in err["detalle"]


@pytest.mark.parametrize("exc", [httpx.ConnectError("fuera de la red de la Ibero"), httpx.ReadTimeout("más de 240 s")])
def test_localia_sin_conexion_es_error_llm(cfg, modelo, precios, exc):
    prop = localia(cfg, exc)
    ag, _ = agente_con(cfg, modelo, precios, prop)
    c = ag.ciclo()["ciclo"]
    assert c["fuente"] == "regla (respaldo)" and ag.reg.errores()[-1]["tipo"] == "llm" and type(exc).__name__ in c["justificacion"]
    assert not prop.disponible() and prop.modelos() == [] and prop.info()["disponible"] is False


def test_localia_payload_openai_sin_claves_ni_limites_y_con_bearer(cfg, modelo, precios):
    velas, _ = velas_validas(precios, 60, len(precios) - 1)
    peticiones = []
    ag, _ = agente_con(cfg, modelo, precios, localia(cfg, respuesta_valida(velas, "mantener"), peticiones=peticiones))
    ag.ciclo()
    req = [p for p in peticiones if p.url.path == "/v1/chat/completions"][0]
    cuerpo, texto = json.loads(req.content), req.content.decode("utf-8")
    assert req.headers["Authorization"] == "Bearer clave-localia-del-alumno" and req.url.scheme == "https"
    for prohibido in ("clave-localia", "api_key", "clave-de-prueba", "perdida_diaria", "exposicion", "nominal_minimo", "r_lag0", "variables"):
        assert prohibido not in texto, prohibido
    assert cuerpo["model"] == "qwen2.5-coder:14b" and cuerpo["response_format"] == {"type": "json_object"} and cuerpo["stream"] is False
    assert cuerpo["max_tokens"] == 400 and cuerpo["temperature"] == 0.0 and [m["role"] for m in cuerpo["messages"]] == ["system", "user"]
    assert json.loads(cuerpo["messages"][1]["content"])["fecha_vela"] == velas[-1].fecha


# ---- selector: dos proveedores, cambio sin reiniciar ----
def test_selector_cambia_de_proveedor_y_rechaza_desconocidos(cfg, modelo, precios):
    velas, _ = velas_validas(precios, 60, len(precios) - 1)
    oll = proponente(cfg, respuesta_valida(velas, "mantener"))
    loc = localia(cfg, respuesta_valida(velas, "comprar"))
    sel = SelectorLlm(cfg.model_copy(update={"llm_modelo": "llama3.2:3b", "localia_clave": "x", "llm_proveedor": "ollama"}), {"ollama": oll, "localia": loc})
    assert sel.actual == "ollama" and sel.activo is oll
    ag, _ = agente_con(cfg, modelo, precios, sel)
    assert ag.ciclo()["ciclo"]["llm"] == "ollama:llama3.2:3b"
    sel.cambiar("localia")
    ag2, _ = agente_con(cfg, modelo, precios, sel)
    c = ag2.ciclo()["ciclo"]
    assert c["llm"] == "localia:qwen2.5-coder:14b" and c["propuesta"] == "comprar"
    with pytest.raises(ValueError):
        sel.cambiar("gpt")
    i = sel.info()
    assert i["proveedor"] == "localia" and i["modelo"] == "qwen2.5-coder:14b" and i["proveedores"]["ollama"]["disponible"] and i["version_ollama"] == "0.12.3"
    sin = SelectorLlm(cfg)                                             # nada configurado: proponer=None en el agente
    assert sin.proponentes == {} and sin.activo is None and sin.info()["configurado"] is False
    with pytest.raises(ErrorLlm):
        sin({})
    solo_loc = SelectorLlm(cfg.model_copy(update={"localia_clave": "x", "llm_proveedor": "ollama"}), {"localia": loc})
    assert solo_loc.actual == "localia"                                # si el preferido no está, el primero configurado


def test_api_cambia_proveedor_y_registra_evento(cfg, modelo, precios):
    velas, ahora = velas_validas(precios, 60)
    oll = proponente(cfg, respuesta_valida(velas, "mantener"))
    loc = localia(cfg, respuesta_valida(velas, "comprar"))
    cfg2 = cfg.model_copy(update={"llm_modelo": "llama3.2:3b", "localia_clave": "x"})
    sel = SelectorLlm(cfg2, {"ollama": oll, "localia": loc})
    reg = Registro(":memory:", cfg.capital_inicial)
    c = TestClient(crear_app(cfg2, modelo, obtener_velas=lambda: velas, registro=reg, programar=False, proponer=sel, reloj=lambda: ahora))
    s = c.get("/api/salud").json()["llm"]
    assert s["proveedor"] == "ollama" and s["proveedores"]["localia"]["modelo"] == "qwen2.5-coder:14b" and s["proveedores"]["localia"]["url"].startswith("https://")
    assert c.post("/api/llm/proveedor?nombre=localia").status_code == 401
    assert c.post("/api/llm/proveedor?nombre=gpt", headers=CLAVE).status_code == 400
    r = c.post("/api/llm/proveedor?nombre=localia", headers=CLAVE)
    assert r.status_code == 200 and r.json()["proveedor"] == "localia" and r.json()["hardware"]["cpu"] == "servidor del profesor"
    assert any(e["tipo"] == "llm" and "proveedor cambiado a localia (qwen2.5-coder:14b)" in e["detalle"] for e in reg.eventos())
    assert c.get("/api/salud").json()["llm"]["proveedor"] == "localia"
    p = c.get("/api/llm", headers=CLAVE).json()
    assert p["prueba"]["proveedor"] == "localia" and p["prueba"]["accion"] == "comprar" and p["modelos_instalados"] == ["qwen2.5-coder:14b", "llama3.1:8b"]
    p = c.get("/api/llm?proveedor=ollama", headers=CLAVE).json()              # probar el otro sin cambiar el activo
    assert p["prueba"]["proveedor"] == "ollama" and p["prueba"]["accion"] == "mantener" and p["proveedor"] == "localia"
    assert c.get("/api/llm?proveedor=gpt", headers=CLAVE).status_code == 400
    c.post("/api/agente/iniciar", headers=CLAVE)
    assert c.post("/api/ciclo", headers=CLAVE).json()["ciclo"]["llm"] == "localia:qwen2.5-coder:14b"


def test_cert_relativo_se_resuelve_respecto_a_backend(cfg):
    from app.config import Config
    c2 = Config(**{**cfg.model_dump(), "localia_cert": "certs/localia-root-ca.crt"})
    assert os.path.isabs(c2.localia_cert) and c2.localia_cert.endswith("localia-root-ca.crt") and os.path.isfile(c2.localia_cert)
