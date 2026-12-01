"""Replay sin red (§16): recorre una ventana de la serie auditada vela por vela, como el agente las iría viendo día con día,
con el MISMO ciclo, el mismo Paper (50,000 USDT, mismo costo, deslizamiento, stop loss y take profit de la config) y los mismos
controles de riesgo que corren en vivo.
No reimplementa nada: cada vela se procesa con `Agente.ciclo()`; aquí solo se arma la ventana (como la respuesta cruda
de MEXC, con su vela abierta, pasada por `validar`) y se cuentan las métricas sobre la bitácora que deja el ciclo.

Tres usos:
- `replay(...)`              estrategia sin LLM (proponer=None → regla del Avance 5 + riesgo) o con LLM (proponer=ProponenteOllama(cfg)).
- `comprar_y_mantener(...)`  estrategia pasiva: compra todo al cierre de `desde` y liquida al cierre de `hasta`.
- `velas_hasta(...)`         ventana de velas cerradas y validadas que termina en una fila de la serie.

Convención del §9: al terminar se liquida la posición al último cierre, para que las tres estrategias se comparen en efectivo."""
import os
from typing import Callable

import pandas as pd

from .ciclo import Agente
from .config import Config
from .mexc import DIA_MS, Vela, validar
from .modelo import Modelo
from .paper import Paper
from .registro import Registro

AQUI = os.path.dirname(os.path.abspath(__file__))
RUTA_SERIE = os.path.join(AQUI, "..", "modelo", "datos_entrenamiento", "btcusdt_1d_auditado.csv")
RUTA_PARTICIONES = os.path.join(AQUI, "..", "modelo", "datos_entrenamiento", "particiones_avance1.csv")
RESPALDO = "regla (respaldo)"


def serie_auditada(ruta: str | None = None) -> pd.DataFrame:
    """La serie diaria auditada del Avance 5 (cierres de MEXC hasta el corte 2026-11-08), con `fecha` como datetime."""
    return pd.read_csv(ruta or RUTA_SERIE, parse_dates=["fecha"])


def particion_te(ruta: str | None = None) -> dict | None:
    """Fechas de la partición TE del Avance 5 (la que el modelo nunca vio), si el archivo de particiones existe."""
    ruta = ruta or RUTA_PARTICIONES
    if not os.path.exists(ruta):
        return None
    p = pd.read_csv(ruta)
    fila = p[p.conjunto == "TE"]
    if fila.empty:
        return None
    r = fila.iloc[0]
    return {"primera_emision": str(r.primera_emision), "ultima_emision": str(r.ultima_emision)}


def velas_hasta(precios: pd.DataFrame, hasta: int, n: int = 60, max_antiguedad_h: float = 36.0) -> tuple[list[Vela], float]:
    """Las `n` velas de la serie que terminan en la fila `hasta`, armadas como la respuesta cruda de MEXC (más la vela
    abierta del día siguiente) y pasadas por `validar`. Devuelve las velas CERRADAS y el instante "ahora" en segundos
    (media vela abierta después del cierre, como lo vería el agente al día siguiente)."""
    p = precios.iloc[: hasta + 1].tail(n)
    filas = []
    for _, r in p.iterrows():
        a = int(r.fecha.tz_localize("UTC").timestamp() * 1000)
        filas.append([a, str(r.open), str(r.high), str(r.low), str(r.close), str(r.volume), a + DIA_MS - 1, str(r.quote_volume)])
    a = filas[-1][0] + DIA_MS
    filas.append([a, filas[-1][4], filas[-1][4], filas[-1][4], filas[-1][4], "0", a + DIA_MS - 1, "0"])
    ahora_ms = a + DIA_MS // 2
    return validar(filas, "BTCUSDT", "1d", ahora_ms, max_antiguedad_h), ahora_ms / 1000


def max_drawdown_pct(patrimonios: list[float]) -> float:
    """Caída máxima (en %, negativa o 0) desde el máximo previo de la curva."""
    tope, peor = float("-inf"), 0.0
    for p in patrimonios:
        tope = max(tope, p)
        peor = min(peor, 100 * (p / tope - 1))
    return peor


def _metricas_base(cfg: Config, curva: list[dict], cuenta: dict, latencias: list[float]) -> dict:
    final = cuenta["patrimonio"]
    return {"rendimiento_neto_%": 100 * (final / cfg.capital_inicial - 1), "patrimonio_final": final,
            "operaciones": cuenta["operaciones_cerradas"], "win_rate_%": cuenta["win_rate_%"],
            "max_drawdown_%": max_drawdown_pct([cfg.capital_inicial] + [c["patrimonio"] for c in curva]),
            "latencia_media_ms": (sum(latencias) / len(latencias)) if latencias else 0.0, "ciclos": len(curva),
            "costos_totales": cuenta["costos_acum"]}                                    # comisiones pagadas (el deslizamiento ya va en los precios)


def replay(cfg: Config, modelo: Modelo, precios: pd.DataFrame, desde: int, hasta: int, proponer: Callable[[dict], object] | None = None,
           registro: Registro | None = None, al_terminar_liquidar: bool = True, n_velas: int = 60,
           progreso: Callable[[int, int, dict], None] | None = None) -> dict:
    """Recorre las filas `desde`..`hasta` (inclusive) de la serie: por cada vela arma su ventana, crea un Agente sobre el
    mismo Registro (la cuenta se encadena en SQLite, como en vivo), lo inicia si no está activo y llama a `ciclo()`.
    `proponer=None` es la estrategia sin LLM; con `ProponenteOllama(cfg)` es la estrategia con LLM (mismo riesgo).
    Al final, si hay posición, se liquida al último cierre (§9). `progreso(i, total, fila)` se llama tras cada vela."""
    if not 0 <= desde <= hasta < len(precios):
        raise ValueError(f"ventana inválida: desde={desde}, hasta={hasta}, filas={len(precios)}")
    reg = registro or Registro(":memory:", cfg.capital_inicial)
    filas, curva, coincidencias = [], [], 0
    ag = None
    total = hasta - desde + 1
    for i, idx in enumerate(range(desde, hasta + 1), start=1):
        velas, ahora = velas_hasta(precios, idx, n_velas, cfg.max_antiguedad_h)
        ag = Agente(cfg, modelo, reg, lambda v=velas: v, proponer=proponer, reloj=lambda a=ahora: a)
        if reg.modo() != "activo":
            ag.iniciar()
        invertido_antes = ag.paper.invertido
        r = ag.ciclo()
        if r.get("omitido") or r.get("duplicado"):
            raise RuntimeError(f"el replay no pudo procesar la vela {velas[-1].fecha}: {r.get('motivo')}")
        fila = r["ciclo"]
        # ¿La propuesta coincide con lo que habría dicho la regla del Avance 5 en esa misma situación?
        coincidencias += int(ag.regla(fila["estimado"], fila["fecha_vela"], invertido_antes).accion == fila["propuesta"])
        filas.append(fila)
        curva.append({"fecha": fila["fecha_vela"], "patrimonio": fila["patrimonio"]})
        if progreso:
            progreso(i, total, fila)
    liquidacion = None
    if al_terminar_liquidar and ag is not None and ag.paper.invertido:
        liquidacion = ag.liquidar()["orden"]
        curva[-1]["patrimonio"] = ag.paper.patrimonio(ag.ultimo_precio)     # el último punto queda ya liquidado (mismo cierre)
    cuenta = ag.paper.resumen(ag.ultimo_precio)
    propuestas = {a: sum(f["propuesta"] == a for f in filas) for a in ("comprar", "mantener", "vender")}
    motivos: dict[str, int] = {}
    for f in filas:
        for b in f["bloqueos"]:
            motivos[b] = motivos.get(b, 0) + 1
    errores = reg.errores(10_000)
    metricas = {**_metricas_base(cfg, curva, cuenta, [f["latencia_ms"] for f in filas]),
                "propuestas": propuestas, "rechazadas": sum(f["propuesta"] != f["accion"] for f in filas), "rechazos_por_motivo": motivos,
                "respaldos": sum(f["fuente"] == RESPALDO for f in filas),
                "salidas_stop_loss": motivos.get("stop_loss", 0), "salidas_take_profit": motivos.get("take_profit", 0),
                "errores_por_tipo": {t: sum(e["tipo"] == t for e in errores) for t in sorted({e["tipo"] for e in errores})},
                "coincide_con_regla_%": (100 * coincidencias / len(filas)) if filas else 0.0}
    return {"curva": curva, "ciclos": filas, "ordenes": reg.ordenes(10_000), "errores": errores, "liquidacion": liquidacion,
            "cuenta_final": cuenta, "metricas": metricas}


def comprar_y_mantener(cfg: Config, precios: pd.DataFrame, desde: int, hasta: int) -> dict:
    """Estrategia pasiva con el mismo Paper: compra todo al cierre de `desde`, valora cada cierre y liquida al cierre de `hasta`."""
    if not 0 <= desde <= hasta < len(precios):
        raise ValueError(f"ventana inválida: desde={desde}, hasta={hasta}, filas={len(precios)}")
    paper = Paper(cfg.capital_inicial, cfg.costo, cfg.precision_cantidad, 2, cfg.nominal_minimo, deslizamiento=cfg.deslizamiento)   # sin SL/TP: es pasiva
    tramo = precios.iloc[desde: hasta + 1]
    cierres = [float(c) for c in tramo.close]
    fechas = [f.strftime("%Y-%m-%d") for f in tramo.fecha]
    compra = paper.comprar(cierres[0], cfg.exposicion_max).__dict__
    curva = [{"fecha": f, "patrimonio": paper.patrimonio(c)} for f, c in zip(fechas, cierres)]
    venta = paper.vender(cierres[-1]).__dict__
    curva[-1]["patrimonio"] = paper.patrimonio(cierres[-1])
    cuenta = paper.resumen(cierres[-1])
    metricas = {**_metricas_base(cfg, curva, cuenta, []), "latencia_media_ms": 0.0,
                "propuestas": {"comprar": 1, "mantener": max(len(curva) - 1, 0), "vender": 0}, "rechazadas": 0, "rechazos_por_motivo": {}}
    return {"curva": curva, "ciclos": [], "ordenes": [{**compra, "fecha_vela": fechas[0], "origen": "compra_inicial"}, {**venta, "fecha_vela": fechas[-1], "origen": "liquidar"}],
            "errores": [], "liquidacion": venta, "cuenta_final": cuenta, "metricas": metricas}
