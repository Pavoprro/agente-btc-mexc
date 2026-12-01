"""Backend del agente (escalón 3: datos de MEXC validados + modelo v2 + LLM local con Ollama que propone en JSON validado, con
respaldo a la regla + Paper + riesgo determinista + SQLite + ciclo programado + iniciar / pausar / detener / liquidar), detrás de una API key.
Arrancar:  uvicorn app.main:crear_app --factory --port 8765     (API en /api/*, docs en /docs)
Dos proveedores de LLM intercambiables sin reiniciar: Ollama local (LLM_MODELO, p. ej. llama3.2:3b) y "Local IA", el gateway del profesor
(LOCALIA_CLAVE; solo en la red de la Ibero). Sin ninguno, decide solo la regla. /api/salud (pública) informa qué proveedor está activo, si
responde, versión y hardware; /api/llm (privada) además lista los modelos y hace una propuesta de prueba; POST /api/llm/proveedor cambia el activo.
Si existe frontend/dist (npm run build), el mismo proceso sirve el panel en http://localhost:8765/."""
import json
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import __version__
from .auth import exigir_clave
from .ciclo import Agente, Programador, Propuesta
from .config import Config, config
from .llm import ProponenteBase, SelectorLlm
from .mexc import ErrorDatos, velas_cerradas
from .modelo import Modelo
from .registro import Registro
from .variables import variables

AQUI = os.path.dirname(os.path.abspath(__file__))
PANEL = os.path.normpath(os.path.join(AQUI, "..", "..", "frontend", "dist"))


def crear_app(cfg: Config | None = None, modelo: Modelo | None = None, obtener_velas=None, registro: Registro | None = None,
              programar: bool = True, proponer=None, reloj=None) -> FastAPI:
    cfg = cfg or config()
    modelo = modelo or Modelo(cfg.modelo_version)
    obtener_velas = obtener_velas or (lambda: velas_cerradas(cfg))
    registro = registro or Registro(cfg.ruta_db, cfg.capital_inicial)
    # selector de LLM: ollama si hay LLM_MODELO, localia si hay LOCALIA_CLAVE; informa en /api/salud aunque no haya ninguno (configurado=False)
    if isinstance(proponer, SelectorLlm):
        selector = proponer
    elif isinstance(proponer, ProponenteBase):
        selector = SelectorLlm(cfg, {proponer.nombre: proponer})
    else:
        selector = SelectorLlm(cfg, {} if proponer is not None else None)      # proponente externo (pruebas): sin proveedores que informar
    if proponer is None and selector.proponentes:
        proponer = selector
    agente = Agente(cfg, modelo, registro, obtener_velas, proponer=proponer, reloj=reloj)
    programador = Programador(agente, cfg.revision_s) if programar else None
    if proponer is not None:
        i = selector.info()
        hw = i["hardware"] or {}
        partes = [f"{n}: {p['modelo']} en {p['url']} ({'disponible' if p['disponible'] else 'sin respuesta'})" for n, p in i["proveedores"].items() if p]
        registro.evento("llm", f"LLM configurado: proveedor activo {i['proveedor']}; {'; '.join(partes) or 'proponente externo'}; "
                               f"Ollama v{i['version_ollama'] or '?'}; hardware local: {hw.get('cpu') or 'cpu ?'}, {hw.get('ram_gb')} GB RAM, GPU {hw.get('gpu') or 'ninguna'}")

    @asynccontextmanager
    async def vida(app: FastAPI):
        if programador:
            programador.iniciar()
        yield
        if programador:
            programador.parar()

    app = FastAPI(title="Agente BTC/USDT · MEXC Paper", version=__version__, lifespan=vida,
                  description="Backend del agente de IA financiero (práctica DL para Finanzas). Solo lectura de MEXC; ejecución en Paper.")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
    app.state.agente = agente
    app.state.cfg = cfg                                # auth.py valida la clave contra ESTA config, no contra la global
    app.state.registro = registro                      # auth.py registra aquí cada 401 como evento "acceso_rechazado"
    api = APIRouter(prefix="/api")
    privado = [Depends(exigir_clave)]

    @api.get("/salud", tags=["público"])
    def salud():
        return {"estado": "ok", "backend": __version__, "activo": cfg.simbolo, "intervalo": cfg.intervalo,
                "modelo": modelo.resumen(), "llm": selector.info(),
                "agente": {"modo": registro.modo(), **registro.conteos()},
                "paper": {"capital_inicial": cfg.capital_inicial, "costo": cfg.costo, "deslizamiento": cfg.deslizamiento, "stop_loss": cfg.stop_loss,
                          "take_profit": cfg.take_profit, "exposicion_max": cfg.exposicion_max,
                          "perdida_diaria_max": cfg.perdida_diaria_max, "max_antiguedad_h": cfg.max_antiguedad_h, "filtro_sma20": cfg.filtro_sma20,
                          "umbral": cfg.umbral, "ordenes_reales": "deshabilitadas (no existe la ruta)"},
                "hora_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    @api.get("/pronostico", tags=["privado"], dependencies=privado)
    def pronostico():
        t0 = time.perf_counter()
        try:
            velas = obtener_velas()
        except ErrorDatos as e:
            raise HTTPException(status_code=503, detail=f"sin dato válido: {e}")
        ultima = velas[-1]
        vars_ = variables([v.close for v in velas])
        estimado = modelo.estimar(vars_)
        return {"activo": cfg.simbolo, "fecha_vela": ultima.fecha, "cierre": ultima.close, "apertura": ultima.open, "maximo": ultima.high, "minimo": ultima.low,
                "volumen": ultima.volumen, "vela_cerrada_utc": ultima.cerrada_utc, "estimado": estimado, "estimado_%": round(100 * estimado, 4),
                "senal_regla": "comprar" if estimado > cfg.umbral else "efectivo", "umbral": cfg.umbral, "filtro_sma20_ok": vars_["dist_sma20"] > 0,
                "variables": vars_, "modelo": {"version": modelo.version, "nombre": modelo.nombre}, "latencia_ms": round(1000 * (time.perf_counter() - t0), 1)}

    @api.get("/estado", tags=["privado"], dependencies=privado)
    def estado():
        return {**agente.estado(), "programador": programador.info() if programador else None}

    @api.post("/ciclo", tags=["privado"], dependencies=privado)
    def ciclo(forzar: bool = False):
        """Corre un ciclo ahora (el programador lo hace solo cada revision_s mientras el agente está activo). Idempotente por vela."""
        try:
            return agente.ciclo(forzar=forzar)
        except ErrorDatos as e:
            raise HTTPException(status_code=503, detail=f"sin dato válido: {e}")

    @api.post("/agente/iniciar", tags=["privado"], dependencies=privado)
    def iniciar():
        return agente.iniciar()

    @api.post("/agente/pausar", tags=["privado"], dependencies=privado)
    def pausar():
        return agente.pausar()

    @api.post("/agente/detener", tags=["privado"], dependencies=privado)
    def detener():
        return agente.detener()

    @api.post("/agente/liquidar", tags=["privado"], dependencies=privado)
    def liquidar():
        try:
            return agente.liquidar()
        except ErrorDatos as e:
            raise HTTPException(status_code=503, detail=f"sin dato válido para liquidar: {e}")

    @api.get("/bitacora", tags=["privado"], dependencies=privado)
    def bitacora(n: int = 60):
        n = max(1, min(n, 500))
        return {"ciclos": registro.ciclos(n), "ordenes": registro.ordenes(n), "errores": registro.errores(n), "eventos": registro.eventos(n)}

    @api.get("/llm", tags=["privado"], dependencies=privado)
    def llm(probar: bool = True, proveedor: str | None = None):
        """Estado del LLM (lo mismo que salud.llm) + modelos instalados del proveedor + una propuesta de prueba con el último pronóstico real,
        con el proveedor indicado (?proveedor=ollama|localia) o el activo. La prueba no toca la cuenta ni la bitácora. ?probar=false → prueba = null."""
        if proveedor is not None and proveedor not in selector.proponentes:
            raise HTTPException(status_code=400, detail=f"proveedor desconocido o sin configurar: {proveedor}")
        quien = selector.proponentes.get(proveedor or selector.actual)
        prueba = None
        if probar:
            if quien is None and proponer is None:
                prueba = {"error": "LLM_MODELO y LOCALIA_CLAVE vacíos: el agente decide solo con la regla"}
            else:
                usar = quien or proponer
                try:
                    ctx = agente.contexto(obtener_velas())
                    p = usar(ctx)
                    p = p if isinstance(p, Propuesta) else Propuesta.model_validate(p)
                    prueba = {"proveedor": getattr(usar, "nombre", None), "modelo": p.modelo_llm, "accion": p.accion, "justificacion": p.justificacion,
                              "latencia_ms": p.latencia_ms, "fecha_vela": p.fecha_vela, "fuente": p.fuente}
                except Exception as e:
                    prueba = {"proveedor": getattr(usar, "nombre", None), "error": f"{type(e).__name__}: {e}"[:600], "latencia_ms": getattr(usar, "ultima_latencia_ms", None)}
        return {**selector.info(), "modelos_instalados": quien.modelos() if quien else [], "prueba": prueba}

    @api.post("/llm/proveedor", tags=["privado"], dependencies=privado)
    def llm_proveedor(nombre: str):
        """Cambia el proveedor activo (ollama | localia) sin reiniciar. 400 si no existe o no está configurado."""
        try:
            p = selector.cambiar(nombre)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        registro.evento("llm", f"proveedor cambiado a {nombre} ({p.modelo})")
        return selector.info()

    @api.get("/comparacion", tags=["privado"], dependencies=privado)
    def comparacion():
        """Resultado de comparar.py (sin LLM / con LLM / comprar y mantener, §16) tal como quedó en datos/comparacion.json."""
        if not os.path.isfile(cfg.ruta_comparacion):
            raise HTTPException(status_code=404, detail="aún no se corre comparar.py")
        with open(cfg.ruta_comparacion, encoding="utf-8") as f:
            d = json.load(f)
        if "parametros" not in d:                      # JSON de antes del 1-dic: costo 0 %, sin deslizamiento ni stop loss / take profit
            d["parametros"] = {"costo": d.get("costo", 0.0), "deslizamiento": 0.0, "stop_loss": None, "take_profit": None,
                               "exposicion_max": None, "umbral": None, "filtro_sma20": None}
        return d

    app.include_router(api)
    if os.path.isdir(PANEL):
        app.mount("/", StaticFiles(directory=PANEL, html=True), name="panel")
    return app
