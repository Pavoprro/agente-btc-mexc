"""Los nueve escenarios de error del §15, provocados a propósito y SIN red, con la respuesta que da el backend ante cada uno.

  1. API de MEXC sin respuesta o con límite (429)     6. saldo insuficiente
  2. dato atrasado                                    7. evento duplicado (la misma vela dos veces)
  3. Ollama detenido                                  8. reinicio del backend (la cuenta se restaura, nada se duplica)
  4. JSON inválido del LLM                            9. botón de detención (el ciclo no corre)
  5. clave de API incorrecta

Cada escenario usa el MISMO código que corre en vivo (Agente.ciclo(), velas_cerradas(), ProponenteOllama, crear_app()) sobre
una base SQLite propia (en memoria o en un archivo temporal) y velas reales de la serie auditada; MEXC y el LLM se simulan con
httpx.MockTransport, y "Ollama detenido" apunta a un puerto cerrado de localhost. Nunca toca backend/datos/agente.db ni el .env.
Para cada uno se anota qué se provocó, qué hizo el agente, qué quedó en SQLite, qué prueba de pytest lo cubre y un veredicto
OK / FALLA con comprobaciones explícitas. Escribe docs/evidencia/errores.json y docs/evidencia/errores.md e imprime la tabla.

Uso (desde backend/):  PYTHONUTF8=1 ./.venv/Scripts/python -X utf8 demostrar_errores.py [--salida carpeta]
Sale con código 0 solo si los nueve dan OK."""
import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone

os.environ.setdefault("API_KEY", "clave-demo-errores-0123456789")   # el script no sirve la API de verdad; solo necesita una config válida
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.ciclo import Agente, Programador, Propuesta  # noqa: E402
from app.config import Config  # noqa: E402
from app.llm import ErrorLlm, ProponenteOllama  # noqa: E402
from app.main import crear_app  # noqa: E402
from app.mexc import DIA_MS, ErrorDatos, velas_cerradas  # noqa: E402
from app.modelo import Modelo  # noqa: E402
from app.registro import Registro  # noqa: E402
from app.replay import serie_auditada, velas_hasta  # noqa: E402

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.normpath(os.path.join(AQUI, "..", "docs", "evidencia"))
# auth.exigir_clave compara contra config() (la Config global, cacheada, que lee API_KEY del entorno): la clave del script es esa misma,
# para que las peticiones "con clave correcta" de los escenarios 1 y 5 sean correctas también dentro de pytest (conftest fija otra API_KEY)
CLAVE = os.environ["API_KEY"]
CABECERA = {"X-API-Key": CLAVE}
PUERTO_CERRADO = "http://127.0.0.1:1"          # nadie escucha ahí: "Ollama detenido" sin tocar el Ollama real de la máquina
NOMBRES = {1: "API de MEXC sin respuesta o con límite (429)", 2: "Dato atrasado", 3: "Ollama detenido", 4: "JSON inválido del LLM",
           5: "Clave de API incorrecta", 6: "Saldo insuficiente", 7: "Evento duplicado (misma vela dos veces)",
           8: "Reinicio del backend", 9: "Botón de detención"}
PRUEBAS = {1: "tests/test_mexc.py::test_reintenta_y_luego_falla_si_mexc_no_responde · tests/test_api.py::test_503_sin_dato · tests/test_ciclo.py::test_dato_atrasado_no_opera_y_queda_en_errores",
           2: "tests/test_mexc.py::test_detecta_dato_atrasado · tests/test_riesgo.py (dato atrasado) · tests/test_ciclo.py::test_dato_atrasado_no_opera_y_queda_en_errores",
           3: "tests/test_llm.py::test_ollama_detenido_cae_a_la_regla_y_registra_error_llm · tests/test_llm.py::test_tiempo_agotado_es_error_llm",
           4: "tests/test_llm.py::test_respuesta_fuera_de_esquema_es_propuesta_invalida (6 casos) · tests/test_ciclo.py::test_propuesta_externa_invalida_cae_a_la_regla",
           5: "tests/test_api.py::test_todo_lo_privado_exige_clave · tests/test_llm.py::test_401_deja_evento_acceso_rechazado",
           6: "tests/test_ciclo.py::test_saldo_insuficiente_queda_registrado · tests/test_paper.py (saldo insuficiente) · tests/test_riesgo.py (saldo)",
           7: "tests/test_ciclo.py::test_la_misma_vela_no_se_procesa_dos_veces · tests/test_api.py::test_ciclo_y_control_por_api",
           8: "tests/test_ciclo.py::test_reinicio_del_backend_restaura_la_cuenta_y_no_duplica",
           9: "tests/test_ciclo.py::test_pausar_detener_e_iniciar · tests/test_api.py::test_ciclo_y_control_por_api"}


# ---------------------------------------------------------------- utilería ----------------------------------------------------------------
def config_demo(**extra) -> Config:
    """Config explícita: no depende del .env del usuario ni de la red. Ollama apunta a un puerto cerrado (ningún escenario usa el Ollama real)."""
    base = dict(api_key=CLAVE, reintentos=3, espera_base_s=0.0, ruta_db=":memory:", llm_modelo="", llm_clave="", llm_proveedor="ollama",
                localia_clave="", ollama_url=PUERTO_CERRADO, mexc_url="https://mexc.simulada.local/api/v3/klines")
    return Config(**{**base, **extra})


def filas_crudas(precios, hasta: int, n: int = 60) -> tuple[list, int]:
    """La respuesta cruda de MEXC con n velas de la serie auditada que terminan en la fila `hasta`, más la vela abierta del día
    siguiente (como la manda MEXC), y el instante 'ahora' en ms (media vela abierta después). Misma mecánica que replay.velas_hasta."""
    p = precios.iloc[: hasta + 1].tail(n)
    filas = []
    for _, r in p.iterrows():
        a = int(r.fecha.tz_localize("UTC").timestamp() * 1000)
        filas.append([a, str(r.open), str(r.high), str(r.low), str(r.close), str(r.volume), a + DIA_MS - 1, str(r.quote_volume)])
    a = filas[-1][0] + DIA_MS
    filas.append([a, filas[-1][4], filas[-1][4], filas[-1][4], filas[-1][4], "0", a + DIA_MS - 1, "0"])
    return filas, a + DIA_MS // 2


def mexc_simulada(manejador) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(manejador))


def ollama_simulado(contenido: str) -> httpx.Client:
    """Un 'Ollama' que contesta /api/version y /api/chat con el texto dado (la basura que queramos)."""
    def manejar(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/version":
            return httpx.Response(200, json={"version": "simulado"})
        return httpx.Response(200, json={"model": "llama3.2:3b", "message": {"role": "assistant", "content": contenido}, "done": True})
    return httpx.Client(transport=httpx.MockTransport(manejar))


def propone_comprar(ctx: dict) -> Propuesta:
    """Proponente fijo que siempre pide comprar (para forzar al riesgo y al Paper a decir que no)."""
    return Propuesta(accion="comprar", simbolo="BTCUSDT", fecha_vela=ctx["fecha_vela"], justificacion="demostración: se pide comprar a propósito", fuente="demo")


def agente_sobre(cfg: Config, modelo: Modelo, precios, hasta: int, registro: Registro | None = None, horas_despues: float = 0.0, **kw) -> tuple[Agente, list]:
    """Un Agente que ve las 60 velas cerradas que terminan en la fila `hasta`, con reloj fijo (media vela abierta después del cierre + horas_despues)."""
    velas, ahora = velas_hasta(precios, hasta, 60, cfg.max_antiguedad_h)
    reg = registro or Registro(":memory:", cfg.capital_inicial)
    return Agente(cfg, modelo, reg, lambda: velas, reloj=lambda: ahora + 3600 * horas_despues, **kw), velas


class Escenario:
    """Lo que se reporta de cada uno: qué se provocó, qué hizo el agente, qué quedó en SQLite, comprobaciones y veredicto."""

    def __init__(self, n: int):
        self.n, self.nombre, self.prueba = n, NOMBRES[n], PRUEBAS[n]
        self.provocado: list[str] = []
        self.respuesta: list[str] = []
        self.registro: list[str] = []
        self.comprobaciones: list[dict] = []
        self.excepcion: str | None = None

    def comprobar(self, texto: str, condicion) -> bool:
        self.comprobaciones.append({"comprobacion": texto, "ok": bool(condicion)})
        return bool(condicion)

    @property
    def veredicto(self) -> str:
        return "OK" if self.comprobaciones and all(c["ok"] for c in self.comprobaciones) and self.excepcion is None else "FALLA"

    def dict(self) -> dict:
        return {"n": self.n, "escenario": self.nombre, "provocado": self.provocado, "respuesta_del_agente": self.respuesta, "registro_sqlite": self.registro,
                "comprobaciones": self.comprobaciones, "prueba_automatizada": self.prueba, "veredicto": self.veredicto, "excepcion_inesperada": self.excepcion}


def ultimo_error(reg: Registro) -> dict | None:
    e = reg.errores(1)
    return e[-1] if e else None


def resumen_error(e: dict | None) -> str:
    return f"errores: tipo \"{e['tipo']}\", vela {e['fecha_vela']}, detalle \"{e['detalle'][:160]}\"" if e else "errores: (sin fila)"


# ---------------------------------------------------------------- los nueve ----------------------------------------------------------------
def escenario_1(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """MEXC con límite (429 tres veces) y MEXC caída (ConnectError): no hay dato → no se decide; error tipo 'datos'; la API responde 503."""
    es = Escenario(1)
    filas, ahora_ms = filas_crudas(precios, hasta)
    llamadas = []

    def con_limite(req: httpx.Request) -> httpx.Response:
        llamadas.append(dict(req.url.params))
        return httpx.Response(429, json={"code": 429, "msg": "Too many requests"})

    def caida(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("[WinError 10061] No se puede establecer una conexión ya que el equipo de destino denegó expresamente dicha conexión")

    reg = Registro(":memory:", cfg.capital_inicial)
    ag = Agente(cfg, modelo, reg, lambda: velas_cerradas(cfg, cliente=mexc_simulada(con_limite), ahora_ms=ahora_ms))
    ag.iniciar()
    es.provocado.append(f"MEXC simulada responde HTTP 429 a GET {cfg.mexc_url} (descargar() reintenta {cfg.reintentos} veces con espera creciente).")
    try:
        ag.ciclo()
        mensaje_429 = None
    except ErrorDatos as e:
        mensaje_429 = str(e)
    err_429 = ultimo_error(reg)
    es.respuesta.append(f"ciclo() levantó ErrorDatos: \"{mensaje_429}\". No se calculó pronóstico ni se tocó la cuenta.")
    es.registro.append(resumen_error(err_429))
    es.comprobar("descargar() hizo exactamente 3 intentos antes de rendirse", len(llamadas) == 3)
    es.comprobar("ErrorDatos dice '3 intentos' y '429'", mensaje_429 is not None and "3 intentos" in mensaje_429 and "429" in mensaje_429)
    es.comprobar("quedó una fila en errores con tipo 'datos'", err_429 is not None and err_429["tipo"] == "datos" and "429" in err_429["detalle"])
    es.comprobar("ningún ciclo ni orden registrados (no se decidió con dato inválido)", reg.conteos()["ciclos"] == 0 and reg.conteos()["ordenes"] == 0)

    # segunda provocación: MEXC caída del todo (la conexión se rechaza), ahora a través de la API → 503
    es.provocado.append("MEXC simulada rechaza la conexión (ConnectError) y se pide POST /api/ciclo con la clave correcta.")
    app = crear_app(cfg, modelo, obtener_velas=lambda: velas_cerradas(cfg, cliente=mexc_simulada(caida), ahora_ms=ahora_ms), registro=reg, programar=False)
    with TestClient(app) as c:
        c.post("/api/agente/iniciar", headers=CABECERA)
        r = c.post("/api/ciclo", headers=CABECERA)
        r_pron = c.get("/api/pronostico", headers=CABECERA)
    err_caida = ultimo_error(reg)
    es.respuesta.append(f"POST /api/ciclo → HTTP {r.status_code} {r.json().get('detail', '')!s:.150}; GET /api/pronostico → HTTP {r_pron.status_code}.")
    es.registro.append(resumen_error(err_caida))
    es.comprobar("la API responde 503 (sin dato válido), no 200 con un dato inventado", r.status_code == 503 and r_pron.status_code == 503)
    es.comprobar("segunda fila en errores tipo 'datos' con 'ConnectError'", err_caida is not None and err_caida["tipo"] == "datos" and "ConnectError" in err_caida["detalle"])
    es.comprobar("sigue sin haber ciclos ni órdenes", reg.conteos()["ciclos"] == 0 and reg.conteos()["ordenes"] == 0)
    es.comprobar("cuenta intacta (50,000 USDT, sin posición)", reg.cuenta().efectivo == cfg.capital_inicial and reg.cuenta().unidades == 0)
    return es


def escenario_2(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """Dato atrasado: dos capas. (a) validar() rechaza la serie si la última vela cerrada tiene más de max_antiguedad_h (error 'datos');
    (b) si aun así llegara, riesgo.evaluar() regla 1 → mantener con bloqueo 'dato_atrasado' (queda en ciclos, sin orden)."""
    es = Escenario(2)
    filas, ahora_ms = filas_crudas(precios, hasta)
    filas = filas[:-1]                                           # MEXC "se quedó" sin la vela de hoy: la última que manda cerró hace días
    tres_dias = 3 * DIA_MS
    fecha_ultima = datetime.fromtimestamp(filas[-1][0] / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    reg = Registro(":memory:", cfg.capital_inicial)
    ag = Agente(cfg, modelo, reg, lambda: velas_cerradas(cfg, cliente=mexc_simulada(lambda req: httpx.Response(200, json=filas)), ahora_ms=ahora_ms + tres_dias))
    ag.iniciar()
    es.provocado.append(f"MEXC simulada entrega velas correctas pero viejas: la última cerrada es {fecha_ultima} y el reloj está 3 días y medio después (≈ 84 h > {cfg.max_antiguedad_h:.0f} h).")
    try:
        ag.ciclo()
        mensaje = None
    except ErrorDatos as e:
        mensaje = str(e)
    err = ultimo_error(reg)
    es.respuesta.append(f"capa 1 (mexc.validar): ciclo() levantó ErrorDatos \"{mensaje}\"; no hubo pronóstico ni decisión.")
    es.registro.append(resumen_error(err))
    es.comprobar("validar() rechaza la serie con 'dato atrasado'", mensaje is not None and "dato atrasado" in mensaje)
    es.comprobar("fila en errores tipo 'datos' con 'atrasado'", err is not None and err["tipo"] == "datos" and "atrasado" in err["detalle"])
    es.comprobar("sin ciclos ni órdenes en la capa 1", reg.conteos()["ciclos"] == 0 and reg.conteos()["ordenes"] == 0)

    # capa 2: las velas ya validadas (p. ej. una ventana en caché) pero el reloj avanzó: el motor de riesgo también lo ve
    reg2 = Registro(":memory:", cfg.capital_inicial)
    ag2, velas = agente_sobre(cfg.model_copy(update={"filtro_sma20": False}), modelo, precios, hasta, registro=reg2, horas_despues=72, proponer=propone_comprar)
    ag2.iniciar()
    r = ag2.ciclo()
    c = r["ciclo"]
    es.provocado.append("capa 2: velas ya validadas, se pide comprar a propósito y el reloj del agente está 72 h después del cierre.")
    es.respuesta.append(f"riesgo.evaluar() regla 1: propuesta \"{c['propuesta']}\" → acción final \"{c['accion']}\" (fuente {c['fuente']}); motivo: \"{c['motivo']}\".")
    es.registro.append(f"ciclos: vela {c['fecha_vela']}, accion \"{c['accion']}\", bloqueos {c['bloqueos']}, sin orden; errores: {reg2.conteos()['errores']} filas.")
    es.comprobar("la acción final es mantener con bloqueo 'dato_atrasado' aunque la propuesta fue comprar", c["propuesta"] == "comprar" and c["accion"] == "mantener" and c["bloqueos"] == ["dato_atrasado"])
    es.comprobar("no se ejecutó ninguna orden", r["orden"] is None and reg2.conteos()["ordenes"] == 0)
    es.comprobar("la cuenta no cambió", reg2.cuenta().efectivo == cfg.capital_inicial and reg2.cuenta().unidades == 0)
    return es


def escenario_3(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """Ollama detenido: ProponenteOllama real apuntando a un puerto cerrado. El ciclo cae a la regla ('regla (respaldo)') y queda error tipo 'llm'."""
    es = Escenario(3)
    cfg3 = cfg.model_copy(update={"llm_modelo": "llama3.2:3b", "ollama_url": PUERTO_CERRADO, "llm_timeout_s": 5.0})
    prop = ProponenteOllama(cfg3)
    disponible = prop.disponible()                               # sondea GET /api/version (2 s de espera) y lo cachea
    version = prop._version
    ag, velas = agente_sobre(cfg3, modelo, precios, hasta, proponer=prop)
    ag.iniciar()
    es.provocado.append(f"ProponenteOllama real con OLLAMA_URL={PUERTO_CERRADO} (puerto cerrado: la conexión se rechaza), modelo {cfg3.llm_modelo}.")
    try:
        prop(ag.contexto(velas))
        directo = None
    except ErrorLlm as e:
        directo = str(e)
    r = ag.ciclo()
    c = r["ciclo"]
    err = ultimo_error(ag.reg)
    es.respuesta.append(f"disponible()={disponible}, version()={version}. Llamada directa → ErrorLlm \"{(directo or '')[:140]}\".")
    es.respuesta.append(f"ciclo(): fuente \"{c['fuente']}\", propuesta \"{c['propuesta']}\", acción final \"{c['accion']}\"; justificación: \"{c['justificacion'][:160]}\"; "
                        f"llm={c['llm']}, llm_ms={c['llm_ms']}, respuesta_llm={c['respuesta_llm']}.")
    es.registro.append(resumen_error(err))
    es.registro.append(f"ciclos: 1 fila con fuente \"{c['fuente']}\" (la regla del Avance 5 decidió).")
    es.comprobar("disponible() es False y version() es None (no hay Ollama escuchando)", disponible is False and version is None)
    es.comprobar("la llamada directa levanta ErrorLlm con 'sin respuesta'", directo is not None and "sin respuesta" in directo)
    es.comprobar("el ciclo NO se detuvo: decidió la regla con fuente 'regla (respaldo)'", not r["duplicado"] and c["fuente"] == "regla (respaldo)")
    es.comprobar("la justificación dice 'Ollama sin respuesta (ConnectError)' y cita la regla del Avance 5", c["justificacion"].startswith("Ollama sin respuesta (ConnectError)") and "regla del Avance 5" in c["justificacion"])
    es.comprobar("fila en errores tipo 'llm' con 'ConnectError' y la fecha de la vela", err is not None and err["tipo"] == "llm" and "ConnectError" in err["detalle"] and err["fecha_vela"] == c["fecha_vela"])
    es.comprobar("se registró el modelo y cuánto se esperó (llm_ms), sin respuesta cruda", c["llm"] == "ollama:llama3.2:3b" and isinstance(c["llm_ms"], (int, float)) and c["respuesta_llm"] is None)
    return es


def escenario_4(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """JSON inválido del LLM (texto roto) y JSON fuera del esquema (acción 'apalancar'): propuesta_invalida y respaldo a la regla."""
    es = Escenario(4)
    cfg4 = cfg.model_copy(update={"llm_modelo": "llama3.2:3b", "llm_timeout_s": 5.0})
    casos = [("texto que no es JSON", "Creo que conviene comprar porque el mercado {sube"),
             ("JSON con acción fuera del esquema", json.dumps({"accion": "apalancar", "simbolo": "BTCUSDT", "fecha_vela": "FECHA", "justificacion": "x3 con todo"}))]
    for nombre, contenido in casos:
        velas, _ = velas_hasta(precios, hasta, 60, cfg.max_antiguedad_h)
        contenido = contenido.replace("FECHA", velas[-1].fecha)
        prop = ProponenteOllama(cfg4, cliente=ollama_simulado(contenido))
        ag, _ = agente_sobre(cfg4, modelo, precios, hasta, proponer=prop)
        ag.iniciar()
        r = ag.ciclo()
        c = r["ciclo"]
        err = ultimo_error(ag.reg)
        es.provocado.append(f"{nombre}: Ollama simulado (httpx.MockTransport) devuelve message.content = {contenido[:90]!r}.")
        es.respuesta.append(f"{nombre}: fuente \"{c['fuente']}\", propuesta \"{c['propuesta']}\", acción \"{c['accion']}\"; justificación \"{c['justificacion'][:120]}\".")
        es.registro.append(resumen_error(err))
        es.comprobar(f"[{nombre}] el ciclo decidió con la regla (fuente 'regla (respaldo)') y no se detuvo", not r["duplicado"] and c["fuente"] == "regla (respaldo)")
        es.comprobar(f"[{nombre}] fila en errores tipo 'propuesta_invalida' con el motivo", err is not None and err["tipo"] == "propuesta_invalida" and ("JSON inválido" in err["detalle"] or "accion" in err["detalle"]))
        es.comprobar(f"[{nombre}] la justificación dice 'propuesta del LLM inválida'", "propuesta del LLM inválida" in c["justificacion"])
        es.comprobar(f"[{nombre}] la acción final es una de las tres permitidas", c["accion"] in ("comprar", "mantener", "vender"))
    return es


def escenario_5(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """Clave de API incorrecta o ausente: 401 en toda ruta privada, evento 'acceso_rechazado' sin la clave, nada se ejecuta."""
    es = Escenario(5)
    velas, ahora = velas_hasta(precios, hasta, 60, cfg.max_antiguedad_h)
    reg = Registro(":memory:", cfg.capital_inicial)
    app = crear_app(cfg, modelo, obtener_velas=lambda: velas, registro=reg, programar=False, reloj=lambda: ahora)
    mala = "clave-equivocada-xyz-987"
    with TestClient(app) as c:
        sin = c.get("/api/estado")
        con_mala = c.get("/api/estado", headers={"X-API-Key": mala})
        ciclo_mala = c.post("/api/ciclo", headers={"X-API-Key": mala})
        iniciar_mala = c.post("/api/agente/iniciar", headers={"X-API-Key": mala})
        salud = c.get("/api/salud")
        buena = c.get("/api/estado", headers=CABECERA)
    rechazos = [e for e in reg.eventos(50) if e["tipo"] == "acceso_rechazado"]
    es.provocado.append(f"GET /api/estado sin cabecera; GET /api/estado, POST /api/ciclo y POST /api/agente/iniciar con X-API-Key={mala!r}; GET /api/salud sin clave; GET /api/estado con la clave correcta.")
    es.respuesta.append(f"sin clave → {sin.status_code} {sin.json()['detail']!r}; clave mala → {con_mala.status_code} {con_mala.json()['detail']!r}; "
                        f"POST /api/ciclo con clave mala → {ciclo_mala.status_code}; iniciar con clave mala → {iniciar_mala.status_code}; /api/salud (pública) → {salud.status_code}; clave correcta → {buena.status_code}.")
    es.registro.append(f"eventos: {len(rechazos)} filas tipo \"acceso_rechazado\" (p. ej. \"{rechazos[-1]['detalle'] if rechazos else ''}\"); ciclos: {reg.conteos()['ciclos']}; modo: {reg.modo()}.")
    es.comprobar("sin clave y con clave mala → 401 en todas las rutas privadas probadas", sin.status_code == 401 and con_mala.status_code == 401 and ciclo_mala.status_code == 401 and iniciar_mala.status_code == 401)
    es.comprobar("el 401 no filtra la clave buena ni repite la mala", CLAVE not in sin.text + con_mala.text and mala not in sin.text + con_mala.text)
    es.comprobar("cada rechazo quedó como evento 'acceso_rechazado' (4) sin la clave recibida", len(rechazos) == 4 and all(mala not in e["detalle"] and "xyz" not in e["detalle"] for e in rechazos))
    es.comprobar("con la clave mala no se corrió ningún ciclo ni cambió el modo", reg.conteos()["ciclos"] == 0 and reg.modo() == "detenido")
    es.comprobar("/api/salud es pública y no revela la clave", salud.status_code == 200 and CLAVE not in salud.text)
    es.comprobar("con la clave correcta la misma ruta responde 200", buena.status_code == 200)
    return es


def escenario_6(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """Saldo insuficiente, dos capas: (a) riesgo.evaluar() regla 6 bloquea la compra (bloqueo 'saldo_insuficiente');
    (b) si el efectivo pasa el filtro del riesgo pero no alcanza para una cantidad con 6 decimales ≥ 1 USDT, el Paper rechaza (error tipo 'paper')."""
    es = Escenario(6)
    cfg6 = cfg.model_copy(update={"filtro_sma20": False})           # sin el filtro SMA20, para aislar el saldo
    velas, _ = velas_hasta(precios, hasta, 60, cfg.max_antiguedad_h)
    precio = round(velas[-1].close, 2)

    # (a) 0.50 USDT: el motor de riesgo lo frena antes de llegar al Paper
    ag, _ = agente_sobre(cfg6, modelo, precios, hasta, proponer=propone_comprar)
    ag.paper.cuenta.efectivo = 0.5
    ag.reg.guardar_cuenta(ag.paper.cuenta)
    ag.iniciar()
    r = ag.ciclo()
    c = r["ciclo"]
    es.provocado.append(f"(a) cuenta con 0.50 USDT y se pide comprar a {precio:,.2f} (nominal mínimo {cfg.nominal_minimo} USDT).")
    es.respuesta.append(f"(a) riesgo: propuesta \"{c['propuesta']}\" → acción \"{c['accion']}\"; motivo \"{c['motivo']}\".")
    es.registro.append(f"(a) ciclos: vela {c['fecha_vela']}, accion \"{c['accion']}\", bloqueos {c['bloqueos']}, sin orden; errores: {ag.reg.conteos()['errores']} filas (el riesgo frenó antes del Paper).")
    es.comprobar("(a) acción final mantener con bloqueo 'saldo_insuficiente'", c["accion"] == "mantener" and c["bloqueos"] == ["saldo_insuficiente"] and r["orden"] is None)
    es.comprobar("(a) la cuenta sigue con 0.50 USDT y sin posición", abs(ag.reg.cuenta().efectivo - 0.5) < 1e-9 and ag.reg.cuenta().unidades == 0)

    # (b) un efectivo que pasa el filtro del riesgo (efectivo × exposición ≥ nominal mínimo) pero con el que el Paper, al redondear
    #     la cantidad a 6 decimales hacia abajo, no completa el nominal mínimo: la segunda barrera (ErrorPaper) también está probada
    efectivo_b = None
    for cand in (1.0, 1.01, 1.02, 1.03, 1.05, 1.08):
        cantidad = int(cand / precio * 10 ** cfg.precision_cantidad) / 10 ** cfg.precision_cantidad
        if cand * cfg.exposicion_max >= cfg.nominal_minimo and cantidad * precio < cfg.nominal_minimo:
            efectivo_b = cand
            break
    if efectivo_b is None:
        es.provocado.append("(b) no se encontró un efectivo que pase el riesgo y falle en el Paper con este cierre: se omite la capa (b).")
    else:
        ag2, _ = agente_sobre(cfg6, modelo, precios, hasta, proponer=propone_comprar)
        ag2.paper.cuenta.efectivo = efectivo_b
        ag2.reg.guardar_cuenta(ag2.paper.cuenta)
        ag2.iniciar()
        r2 = ag2.ciclo()
        c2 = r2["ciclo"]
        err = ultimo_error(ag2.reg)
        es.provocado.append(f"(b) cuenta con {efectivo_b:.2f} USDT: pasa la regla 6 del riesgo, pero floor({efectivo_b:.2f}/{precio:,.2f}, 6 decimales) × precio < {cfg.nominal_minimo} USDT.")
        es.respuesta.append(f"(b) Paper rechazó la orden: acción \"{c2['accion']}\"; motivo \"{c2['motivo'][:150]}\".")
        es.registro.append(resumen_error(err) + f"; ciclos: accion \"{c2['accion']}\", bloqueos {c2['bloqueos']}, sin orden.")
        es.comprobar("(b) ErrorPaper 'saldo insuficiente' → acción mantener con bloqueo 'paper'", c2["accion"] == "mantener" and "paper" in c2["bloqueos"] and r2["orden"] is None and "saldo insuficiente" in c2["motivo"])
        es.comprobar("(b) fila en errores tipo 'paper' con la fecha de la vela", err is not None and err["tipo"] == "paper" and err["fecha_vela"] == c2["fecha_vela"])
        es.comprobar("(b) la cuenta no cambió", abs(ag2.reg.cuenta().efectivo - efectivo_b) < 1e-9 and ag2.reg.cuenta().unidades == 0 and ag2.reg.conteos()["ordenes"] == 0)
    return es


def escenario_7(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """La misma vela dos veces (reloj que dispara de más, doble clic en 'Correr un ciclo ahora', dos hilos): un solo ciclo, una sola orden."""
    es = Escenario(7)
    cfg7 = cfg.model_copy(update={"filtro_sma20": False})
    ag, velas = agente_sobre(cfg7, modelo, precios, hasta, proponer=propone_comprar)    # se fuerza una compra para que haya una orden que podría duplicarse
    ag.iniciar()
    r1 = ag.ciclo()
    cuenta_1 = ag.reg.cuenta().__dict__.copy()
    conteos_1 = ag.reg.conteos()
    r2 = ag.ciclo()
    r3 = ag.ciclo(forzar=True)
    cuenta_3 = ag.reg.cuenta().__dict__.copy()
    conteos_3 = ag.reg.conteos()
    # y la barrera de abajo: aunque alguien saltara la revisión previa, la clave única de la tabla ciclos rechaza la segunda escritura
    fila = dict(r1["ciclo"])
    guardado = ag.reg.guardar_ciclo(fila, r1["orden"], ag.paper.cuenta)
    conteos_4 = ag.reg.conteos()
    es.provocado.append(f"ciclo() tres veces con la misma vela {velas[-1].fecha} (la segunda normal, la tercera con forzar=True), y luego registro.guardar_ciclo() directo con la misma fila.")
    es.respuesta.append(f"1.º: duplicado={r1['duplicado']}, acción \"{r1['ciclo']['accion']}\", orden {'sí' if r1['orden'] else 'no'}; 2.º: duplicado={r2.get('duplicado')} (\"{r2.get('motivo')}\"); "
                        f"3.º (forzado): duplicado={r3.get('duplicado')}; guardar_ciclo() directo devolvió {guardado}.")
    es.registro.append(f"ciclos: {conteos_3['ciclos']} fila; ordenes: {conteos_3['ordenes']}; cuenta tras el 1.º = cuenta tras el 3.º: {cuenta_1 == cuenta_3}; tras el INSERT directo: ciclos {conteos_4['ciclos']}, ordenes {conteos_4['ordenes']}.")
    es.comprobar("el primer ciclo se procesó y ejecutó una compra", not r1["duplicado"] and r1["ciclo"]["accion"] == "comprar" and r1["orden"] is not None)
    es.comprobar("el segundo y el tercero devuelven duplicado=True con la misma vela", r2.get("duplicado") is True and r3.get("duplicado") is True and r2["ciclo"]["fecha_vela"] == r1["ciclo"]["fecha_vela"])
    es.comprobar("sigue habiendo 1 ciclo y 1 orden; la cuenta no cambió", conteos_3["ciclos"] == 1 and conteos_3["ordenes"] == 1 and cuenta_1 == cuenta_3 and conteos_1 == conteos_3)
    es.comprobar("la clave única (fecha_vela PRIMARY KEY) rechaza el INSERT repetido: guardar_ciclo() → False y nada cambia", guardado is False and conteos_4 == conteos_3)
    return es


def escenario_8(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """Reinicio del backend: se cierra la base (archivo temporal) y se abre otro Agente sobre ella: cuenta, posición y modo restaurados; la vela
    ya procesada no se repite; la vela siguiente sí se procesa y encadena el patrimonio."""
    es = Escenario(8)
    cfg8 = cfg.model_copy(update={"filtro_sma20": False})
    carpeta = tempfile.mkdtemp(prefix="agente-errores-")
    ruta = os.path.join(carpeta, "agente.db")
    try:
        reg1 = Registro(ruta, cfg.capital_inicial)
        ag1, velas = agente_sobre(cfg8, modelo, precios, hasta - 1, registro=reg1, proponer=propone_comprar)    # con posición abierta, para que la restauración se note
        ag1.iniciar()
        r1 = ag1.ciclo()
        cuenta_antes = ag1.paper.cuenta.__dict__.copy()
        conteos_antes = reg1.conteos()
        reg1.cerrar()                                            # "se apaga el backend"
        reg2 = Registro(ruta, cfg.capital_inicial)               # "se vuelve a prender": nuevo proceso, misma base
        ag2, _ = agente_sobre(cfg8, modelo, precios, hasta - 1, registro=reg2)
        cuenta_despues = ag2.paper.cuenta.__dict__.copy()
        r2 = ag2.ciclo()                                         # la misma vela de antes del reinicio
        conteos_despues = reg2.conteos()
        arranques = [e for e in reg2.eventos(100) if e["tipo"] == "arranque"]
        modo_despues = reg2.modo()
        ag3, velas3 = agente_sobre(cfg8, modelo, precios, hasta, registro=reg2)   # al día siguiente cierra una vela nueva
        r3 = ag3.ciclo()
        c3 = r3["ciclo"]
        conteos_final = reg2.conteos()
        reg2.cerrar()
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
    es.provocado.append(f"base SQLite en archivo temporal; ciclo con compra en la vela {velas[-1].fecha}; se cierra la base y se crea otro Agente sobre el mismo archivo; "
                        f"se repite la vela {velas[-1].fecha} y luego llega la vela {velas3[-1].fecha}.")
    es.respuesta.append(f"antes del reinicio: unidades {cuenta_antes['unidades']}, efectivo {cuenta_antes['efectivo']:,.2f}; al arrancar de nuevo: unidades {cuenta_despues['unidades']}, "
                        f"efectivo {cuenta_despues['efectivo']:,.2f}, modo \"{modo_despues}\"; vela repetida → duplicado={r2.get('duplicado')}; "
                        f"vela nueva → acción \"{c3['accion']}\", patrimonio {c3['patrimonio']:,.2f} = efectivo + unidades × cierre.")
    es.registro.append(f"eventos: {len(arranques)} filas tipo \"arranque\" (\"{arranques[-1]['detalle'] if arranques else ''}\"); ciclos: {conteos_antes['ciclos']} antes, {conteos_despues['ciclos']} tras repetir, "
                       f"{conteos_final['ciclos']} tras la vela nueva; ordenes: {conteos_final['ordenes']}.")
    es.comprobar("antes del reinicio había una compra ejecutada (posición abierta)", not r1["duplicado"] and r1["orden"] is not None and cuenta_antes["unidades"] > 0)
    es.comprobar("la cuenta restaurada desde SQLite es idéntica (efectivo, unidades, costos, base de compra, operaciones)", cuenta_antes == cuenta_despues)
    es.comprobar("el modo 'activo' se conservó y el arranque quedó en eventos (2 arranques)", modo_despues == "activo" and len(arranques) == 2 and "cuenta restaurada" in arranques[-1]["detalle"])
    es.comprobar("la vela ya procesada no se repite tras el reinicio: duplicado=True, 1 ciclo, 1 orden", r2.get("duplicado") is True and conteos_despues["ciclos"] == 1 and conteos_despues["ordenes"] == 1)
    es.comprobar("la vela siguiente sí se procesa y el patrimonio se encadena con la posición restaurada",
                 not r3.get("duplicado") and conteos_final["ciclos"] == 2 and abs(c3["patrimonio"] - (c3["efectivo"] + c3["unidades"] * c3["cierre"])) < 1e-6
                 and (c3["unidades"] == cuenta_antes["unidades"] or c3["accion"] == "vender"))
    return es


def escenario_9(cfg: Config, modelo: Modelo, precios, hasta: int) -> Escenario:
    """Botón de detención: tras detener(), ni ciclo() ni el hilo Programador procesan velas (omitido), hasta volver a iniciar."""
    es = Escenario(9)
    reg = Registro(":memory:", cfg.capital_inicial)
    ag_a, velas_a = agente_sobre(cfg, modelo, precios, hasta - 1, registro=reg)
    ag_a.iniciar()
    r_a = ag_a.ciclo()
    ag_b, velas_b = agente_sobre(cfg, modelo, precios, hasta, registro=reg)          # al día siguiente hay vela nueva...
    ag_b.detener()                                                                   # ...pero el operador apretó Detener
    modo = reg.modo()
    r_b = ag_b.ciclo()
    # el hilo programador tampoco procesa nada mientras está detenido
    prog = Programador(ag_b, revision_s=0.05)
    vueltas = {"n": 0}
    original = ag_b.ciclo

    def contado(*a, **k):
        vueltas["n"] += 1
        return original(*a, **k)
    ag_b.ciclo = contado
    prog.iniciar()
    time.sleep(0.4)
    prog.parar()
    prog.hilo.join(timeout=2)
    ag_b.ciclo = original
    ultimo_del_hilo = prog.ultimo
    conteos_detenido = reg.conteos()
    eventos = reg.eventos(10)
    ag_b.iniciar()                                                                   # al volver a iniciar, la vela nueva sí se procesa
    r_c = ag_b.ciclo()
    conteos_final = reg.conteos()
    es.provocado.append(f"se procesa la vela {velas_a[-1].fecha}; llega la vela {velas_b[-1].fecha}; se llama detener() (el botón del panel); se llama ciclo() y se deja correr el hilo Programador 0.4 s con revisión cada 0.05 s; después iniciar() y ciclo().")
    es.respuesta.append(f"modo tras detener: \"{modo}\"; ciclo() → omitido={r_b.get('omitido')} (\"{r_b.get('motivo')}\"); el hilo llamó a ciclo() {vueltas['n']} veces y su último resultado fue omitido={(ultimo_del_hilo or {}).get('omitido')}; "
                        f"tras iniciar(): la vela {velas_b[-1].fecha} se procesó (duplicado={r_c.get('duplicado')}, acción \"{r_c['ciclo']['accion']}\").")
    es.registro.append(f"eventos: \"{eventos[-1]['tipo']}\" (\"{eventos[-1]['detalle']}\"); ciclos: {conteos_detenido['ciclos']} mientras estuvo detenido, {conteos_final['ciclos']} tras iniciar de nuevo.")
    es.comprobar("detener() deja el modo 'detenido' en SQLite y lo registra en eventos", modo == "detenido" and eventos[-1]["tipo"] == "detenido" and "botón de detención" in eventos[-1]["detalle"])
    es.comprobar("ciclo() con vela nueva devuelve omitido=True y no escribe nada", r_b.get("omitido") is True and "detenido" in r_b.get("motivo", "") and conteos_detenido["ciclos"] == 1)
    es.comprobar("el hilo Programador revisó varias veces y nunca procesó la vela", vueltas["n"] >= 2 and (ultimo_del_hilo or {}).get("omitido") is True and conteos_detenido["ciclos"] == 1)
    es.comprobar("la cuenta no cambió mientras estuvo detenido", reg.cuenta().__dict__ == ag_a.paper.cuenta.__dict__)
    es.comprobar("al iniciar de nuevo la vela pendiente se procesa una sola vez", not r_c.get("omitido") and not r_c.get("duplicado") and conteos_final["ciclos"] == 2)
    return es


ESCENARIOS = {1: escenario_1, 2: escenario_2, 3: escenario_3, 4: escenario_4, 5: escenario_5, 6: escenario_6, 7: escenario_7, 8: escenario_8, 9: escenario_9}


def correr_escenarios(modelo: Modelo | None = None, precios=None, cfg: Config | None = None) -> list[dict]:
    """Corre los nueve y devuelve la lista de diccionarios (uno por escenario). Una excepción inesperada no tumba el resto: queda como FALLA."""
    cfg = cfg or config_demo()
    modelo = modelo or Modelo(cfg.modelo_version)
    precios = precios if precios is not None else serie_auditada()
    hasta = len(precios) - 1
    resultados = []
    for n, fn in ESCENARIOS.items():
        t0 = time.perf_counter()
        try:
            es = fn(cfg, modelo, precios, hasta)
        except Exception as e:  # no debería pasar: se reporta como FALLA con la excepción
            es = Escenario(n)
            es.excepcion = f"{type(e).__name__}: {e}"
        d = es.dict()
        d["duracion_ms"] = round(1000 * (time.perf_counter() - t0), 1)
        resultados.append(d)
    return resultados


# ---------------------------------------------------------------- salida ----------------------------------------------------------------
def _celda(texto) -> str:
    if isinstance(texto, list):
        texto = "<br>".join(texto)
    return str(texto).replace("|", "\\|").replace("\n", " ").strip()


def tabla_markdown(escenarios: list[dict]) -> str:
    filas = ["| N.º | Escenario | Cómo se provocó | Respuesta del agente | Registro en SQLite | Prueba automatizada que lo cubre | Veredicto |",
             "|---|---|---|---|---|---|---|"]
    for e in escenarios:
        filas.append(f"| {e['n']} | {_celda(e['escenario'])} | {_celda(e['provocado'])} | {_celda(e['respuesta_del_agente'])} | {_celda(e['registro_sqlite'])} | "
                     f"{_celda(e['prueba_automatizada'].replace(' · ', '; '))} | **{e['veredicto']}** |")
    return "\n".join(filas)


def documento_markdown(escenarios: list[dict], generado_utc: str, precios) -> str:
    ok = sum(e["veredicto"] == "OK" for e in escenarios)
    partes = ["# Evidencia · los nueve escenarios de error del §15", "",
              f"Salida real de `backend/demostrar_errores.py` generada el {generado_utc} (UTC). Sin red: MEXC y el LLM se simulan con `httpx.MockTransport`, "
              f"\"Ollama detenido\" apunta a un puerto cerrado de localhost y cada escenario usa su propia base SQLite (memoria o archivo temporal). "
              f"Velas reales de la serie auditada (`modelo/datos_entrenamiento/btcusdt_1d_auditado.csv`, última fila {precios.iloc[-1].fecha.strftime('%Y-%m-%d')}). "
              f"Cómo se detecta cada uno y dónde vive en el código: `docs/ERRORES.md`.", "",
              f"**Resultado: {ok} de {len(escenarios)} escenarios OK.**", "",
              tabla_markdown(escenarios), "", "## Comprobaciones de cada escenario", ""]
    for e in escenarios:
        partes.append(f"### {e['n']}. {e['escenario']} — {e['veredicto']} ({e['duracion_ms']} ms)")
        partes.append("")
        for c in e["comprobaciones"]:
            partes.append(f"- [{'x' if c['ok'] else ' '}] {c['comprobacion']}")
        if e["excepcion_inesperada"]:
            partes.append(f"- [ ] excepción inesperada: `{e['excepcion_inesperada']}`")
        partes.append("")
    return "\n".join(partes)


def imprimir(escenarios: list[dict]):
    ancho = max(len(e["escenario"]) for e in escenarios)
    print(f"{'N.º':>3}  {'Escenario':<{ancho}}  Veredicto  Comprobaciones  ms")
    for e in escenarios:
        n_ok = sum(c["ok"] for c in e["comprobaciones"])
        print(f"{e['n']:>3}  {e['escenario']:<{ancho}}  {e['veredicto']:<9}  {n_ok:>2}/{len(e['comprobaciones']):<12} {e['duracion_ms']:>7.1f}")
        for c in e["comprobaciones"]:
            if not c["ok"]:
                print(f"       FALLA → {c['comprobacion']}")
        if e["excepcion_inesperada"]:
            print(f"       excepción inesperada → {e['excepcion_inesperada']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Provoca los nueve escenarios de error del §15 sin red y escribe la evidencia.")
    ap.add_argument("--salida", default=SALIDA, help="carpeta donde dejar errores.json y errores.md (por defecto docs/evidencia)")
    args = ap.parse_args(argv)
    cfg = config_demo()
    precios = serie_auditada()
    escenarios = correr_escenarios(Modelo(cfg.modelo_version), precios, cfg)
    generado = datetime.now(timezone.utc).isoformat(timespec="seconds")
    os.makedirs(args.salida, exist_ok=True)
    with open(os.path.join(args.salida, "errores.json"), "w", encoding="utf-8") as f:
        json.dump({"generado_utc": generado, "sin_red": True, "serie": "btcusdt_1d_auditado.csv", "ultima_vela": precios.iloc[-1].fecha.strftime("%Y-%m-%d"),
                   "ok": sum(e["veredicto"] == "OK" for e in escenarios), "total": len(escenarios), "escenarios": escenarios}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(args.salida, "errores.md"), "w", encoding="utf-8") as f:
        f.write(documento_markdown(escenarios, generado, precios) + "\n")
    imprimir(escenarios)
    ok = sum(e["veredicto"] == "OK" for e in escenarios)
    print(f"\n{ok} de {len(escenarios)} escenarios OK · evidencia en {os.path.join(args.salida, 'errores.md')} y errores.json")
    return 0 if ok == len(escenarios) else 1


if __name__ == "__main__":
    sys.exit(main())
