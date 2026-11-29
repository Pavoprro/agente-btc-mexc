"""Comparación del §16: sin LLM (regla del Avance 5 + riesgo) · con LLM (Ollama local o Local IA, + el mismo riesgo) · comprar y
mantener, sobre la misma ventana de la serie auditada y con el mismo simulador Paper (50,000 USDT, costo 0 %). Sin red hacia MEXC;
la estrategia con LLM es la única que llama a algo (el proveedor elegido con --proveedor), y si no responde se omite con su motivo.

Uso (desde backend/):
  python comparar.py --dias 120                    # últimos 120 días de la serie, las tres estrategias (LLM = cfg.llm_proveedor)
  python comparar.py --dias 120 --proveedor localia # la estrategia con LLM usa Local IA (servidor del profesor, solo en la red de la Ibero)
  python comparar.py --dias 120 --sin-llm --figura # sin Ollama, con figura en docs/evidencia/fig_comparacion.png
  python comparar.py --desde 2025-08-20 --hasta 2026-11-08
Escribe el JSON del contrato en cfg.ruta_comparacion (o --salida), más comparacion.csv y comparacion_curvas.csv a su lado."""
import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone

os.environ.setdefault("API_KEY", "clave-local-para-comparar-0000")   # el script no sirve la API; solo necesita cargar la config
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.config import config  # noqa: E402
from app.modelo import Modelo  # noqa: E402
from app.replay import comprar_y_mantener, particion_te, replay, serie_auditada  # noqa: E402

AQUI = os.path.dirname(os.path.abspath(__file__))
RUTA_FIGURA = os.path.join(AQUI, "..", "docs", "evidencia", "fig_comparacion.png")
ETIQUETAS = {"sin_llm": "Sin LLM (regla + riesgo)", "con_llm": "Con LLM ({proveedor} {modelo} + riesgo)", "comprar_y_mantener": "Comprar y mantener"}
COLORES = {"sin_llm": "#257de0", "con_llm": "#f47230", "comprar_y_mantener": "#00b894"}   # paleta categórica fija (azul, naranja, aqua)


# ---- estrategia con LLM: punto de enganche con app/llm.py (import perezoso: puede no existir aún o no haber proveedor) ----
NOMBRES_PROVEEDOR = {"ollama": "Ollama", "localia": "Local IA"}


def proponente_llm(cfg, proveedor: str | None):
    """Devuelve (SelectorLlm listo para usarse como `proponer`, None) o (None, motivo) si la estrategia con LLM no se puede correr.
    `proveedor` = "ollama" | "localia" | None (None = cfg.llm_proveedor, o el primero configurado)."""
    try:
        from app.llm import SelectorLlm
    except Exception as e:  # módulo aún no integrado o dependencia rota
        return None, f"no se pudo importar app.llm.SelectorLlm ({type(e).__name__}: {e})"
    try:
        sel = SelectorLlm(cfg)
    except Exception as e:
        return None, f"no se pudo preparar el selector de LLM ({type(e).__name__}: {e})"
    if not getattr(sel, "proponentes", None):
        return None, "ningún proveedor de LLM configurado (LLM_MODELO vacío y sin LOCALIA_CLAVE): no hay modelo que comparar"
    if proveedor:
        try:
            sel.cambiar(proveedor)
        except Exception as e:
            return None, f"proveedor {proveedor!r} no disponible en la configuración (hay: {', '.join(sel.proponentes)}): {e}"
    info = _info(sel)
    disponible = sel.disponible() if hasattr(sel, "disponible") else info.get("disponible")
    if not disponible:
        return None, f"{NOMBRES_PROVEEDOR.get(info.get('proveedor'), info.get('proveedor'))} no responde ({info.get('url') or 'sin url'}, modelo {info.get('modelo')})"
    return sel, None


def _info(sel) -> dict:
    try:
        return dict(sel.info() or {})
    except Exception:
        return {}


def info_llm(cfg, sel) -> dict:
    """El bloque `llm` del JSON: {proveedor, modelo, version_ollama, hardware}."""
    datos = _info(sel)
    proveedor = datos.get("proveedor") or getattr(sel, "actual", None) or getattr(cfg, "llm_proveedor", "ollama")
    actual = (datos.get("proveedores") or {}).get(proveedor) or {}
    return {"proveedor": proveedor, "modelo": datos.get("modelo") or actual.get("modelo"),
            "version_ollama": datos.get("version_ollama") or datos.get("version") or actual.get("version"),
            "hardware": datos.get("hardware") if datos.get("hardware") is not None else actual.get("hardware")}


def etiqueta_llm(llm: dict) -> str:
    return ETIQUETAS["con_llm"].format(proveedor=NOMBRES_PROVEEDOR.get(llm["proveedor"], llm["proveedor"]), modelo=llm["modelo"])


# ---- ventana ----
def ventana(precios, args) -> tuple[int, int]:
    if args.desde or args.hasta:
        fechas = [f.strftime("%Y-%m-%d") for f in precios.fecha]
        if args.desde and args.desde not in fechas:
            sys.exit(f"--desde {args.desde} no está en la serie auditada ({fechas[0]} … {fechas[-1]})")
        if args.hasta and args.hasta not in fechas:
            sys.exit(f"--hasta {args.hasta} no está en la serie auditada ({fechas[0]} … {fechas[-1]})")
        hasta = fechas.index(args.hasta) if args.hasta else len(precios) - 1
        desde = fechas.index(args.desde) if args.desde else max(hasta - args.dias + 1, 0)
    else:
        hasta = len(precios) - 1
        desde = hasta - args.dias + 1
    if desde < 60:
        sys.exit(f"la ventana empieza en la fila {desde}: hacen falta 60 velas de historia antes de la primera (empieza en la fila 60 o después)")
    if desde > hasta:
        sys.exit("--desde no puede ser posterior a --hasta")
    return desde, hasta


def fuente_ventana(precios, desde: int) -> str:
    texto = "serie auditada btcusdt_1d_auditado.csv (cierres diarios de MEXC, corte del Avance 5)"
    te = particion_te()
    if te:
        inicio = precios.fecha.iloc[desde].strftime("%Y-%m-%d")
        dentro = inicio >= te["primera_emision"]
        texto += (f"; la ventana cae dentro de la partición TE del Avance 5 ({te['primera_emision']} → {te['ultima_emision']}), que el modelo nunca vio al entrenar"
                  if dentro else f"; OJO: la ventana empieza antes de la partición TE ({te['primera_emision']}): incluye días que el modelo vio al entrenar o validar")
    return texto


# ---- salida ----
def redondear(m: dict) -> dict:
    r = {}
    for k, v in m.items():
        if isinstance(v, float):
            r[k] = round(v, 2 if k == "patrimonio_final" else 4)
        else:
            r[k] = v
    return r


def estrategia_json(clave: str, etiqueta: str, res: dict, con_llm: bool) -> dict:
    m = redondear(res["metricas"])
    if not con_llm:
        m.pop("respaldos", None)
        m.pop("coincide_con_regla_%", None)
    return {"clave": clave, "etiqueta": etiqueta, **m, "curva": [{"fecha": c["fecha"], "patrimonio": round(c["patrimonio"], 2)} for c in res["curva"]]}


def lectura(estrategias: list[dict], dias: int, omitida: str | None) -> str:
    por = {e["clave"]: e for e in estrategias}
    s, b = por["sin_llm"], por["comprar_y_mantener"]
    l = por.get("con_llm")
    orden = sorted(estrategias, key=lambda e: e["rendimiento_neto_%"], reverse=True)
    mejor = orden[0]
    fmt = lambda e: f"{e['etiqueta']}: {e['rendimiento_neto_%']:+.2f} %"
    partes = [f"En la ventana de {dias} días la estrategia con mayor rendimiento neto fue «{mejor['etiqueta']}» ({mejor['rendimiento_neto_%']:+.2f} %); "
              f"{'las tres' if len(estrategias) == 3 else 'las dos'} quedaron así: " + "; ".join(fmt(e) for e in orden) + "."]
    partes.append(f"Sin LLM el agente hizo {s['operaciones']} operaciones cerradas (win rate {f"{s['win_rate_%']:.1f} %" if s['win_rate_%'] is not None else 'n/d'})"
                  f" con una caída máxima de {s['max_drawdown_%']:.2f} %, frente a {b['max_drawdown_%']:.2f} % de comprar y mantener; "
                  f"el riesgo cambió la propuesta en {s['rechazadas']} ciclos" + (f" ({', '.join(f'{k}: {v}' for k, v in s['rechazos_por_motivo'].items())})" if s["rechazos_por_motivo"] else "")
                  + f" y cada ciclo tardó en promedio {s['latencia_media_ms']:.1f} ms.")
    if l:
        partes.append(f"Con LLM ({l['etiqueta']}) hubo {l['operaciones']} operaciones, caída máxima de {l['max_drawdown_%']:.2f} %, "
                      f"{l['rechazadas']} propuestas bloqueadas por el riesgo" + (f" ({', '.join(f'{k}: {v}' for k, v in l['rechazos_por_motivo'].items())})" if l["rechazos_por_motivo"] else "")
                      + f", {l['respaldos']} ciclos cayeron al respaldo de la regla y la propuesta del LLM coincidió con la regla en {l['coincide_con_regla_%']:.1f} % de los ciclos; "
                      f"la latencia media subió a {l['latencia_media_ms']:.0f} ms por ciclo (contra {s['latencia_media_ms']:.1f} ms sin LLM).")
    elif omitida:
        partes.append(f"La estrategia con LLM no se corrió: {omitida}.")
    partes.append("Lectura: el modelo v2 no supera al pronóstico cero en TE (RMSE 0.02244 contra 0.02238), así que la regla solo redistribuye el riesgo "
                  "(está en efectivo parte del tiempo y recorta la caída máxima) y no tiene por qué ganarle a comprar y mantener; "
                  f"una ventana de {dias} días es una sola trayectoria y no es evidencia estadística de que una estrategia sea mejor que otra.")
    return " ".join(partes)


def escribir_csv(ruta_json: str, estrategias: list[dict]):
    base = os.path.splitext(ruta_json)[0]
    claves = ["clave", "etiqueta", "rendimiento_neto_%", "patrimonio_final", "operaciones", "win_rate_%", "max_drawdown_%", "latencia_media_ms", "ciclos",
              "propuestas_comprar", "propuestas_mantener", "propuestas_vender", "rechazadas", "rechazos_por_motivo", "respaldos", "coincide_con_regla_%"]
    with open(base + ".csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=claves)
        w.writeheader()
        for e in estrategias:
            fila = {k: e.get(k, "") for k in claves}
            fila.update({f"propuestas_{a}": e["propuestas"][a] for a in ("comprar", "mantener", "vender")})
            fila["rechazos_por_motivo"] = ";".join(f"{k}={v}" for k, v in e["rechazos_por_motivo"].items())
            w.writerow(fila)
    with open(base + "_curvas.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fecha"] + [e["clave"] for e in estrategias])
        fechas = [c["fecha"] for c in estrategias[0]["curva"]]
        por = {e["clave"]: {c["fecha"]: c["patrimonio"] for c in e["curva"]} for e in estrategias}
        for fecha in fechas:
            w.writerow([fecha] + [por[e["clave"]].get(fecha, "") for e in estrategias])
    return base + ".csv", base + "_curvas.csv"


def figura(estrategias: list[dict], salida: dict, ruta: str) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
    except ImportError:
        print("matplotlib no está instalado: se omite la figura (pip install -r requirements-dev.txt)")
        return False
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 5), dpi=150)
    for e in estrategias:
        fechas = [datetime.strptime(c["fecha"], "%Y-%m-%d") for c in e["curva"]]
        ax.plot(fechas, [c["patrimonio"] for c in e["curva"]], color=COLORES.get(e["clave"], "#666"), linewidth=2, label=e["etiqueta"])
        ax.annotate(f"{e['rendimiento_neto_%']:+.2f} %", (fechas[-1], e["curva"][-1]["patrimonio"]), xytext=(6, 0), textcoords="offset points",
                    fontsize=9, color="#333", va="center")
    ax.axhline(salida["capital_inicial"], color="#999", linewidth=1, linestyle="--")
    v = salida["ventana"]
    ax.set_title(f"Patrimonio en Paper (50,000 USDT, costo 0 %) · {v['desde']} → {v['hasta']} ({v['dias']} días)", fontsize=11)
    ax.set_ylabel("Patrimonio (USDT)")
    ax.set_xlabel("Fecha (vela diaria UTC)")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:,.0f}"))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    ax.grid(color="#e5e5e5", linewidth=0.8)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    ax.legend(loc="best", frameon=False, fontsize=9)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)
    return True


def tabla(estrategias: list[dict]):
    cols = [("Estrategia", "etiqueta", 42), ("Rend. %", "rendimiento_neto_%", 9), ("Patrimonio", "patrimonio_final", 12), ("Oper.", "operaciones", 6),
            ("Win %", "win_rate_%", 7), ("DD máx %", "max_drawdown_%", 9), ("Lat. ms", "latencia_media_ms", 9), ("Rechaz.", "rechazadas", 8),
            ("Respaldos", "respaldos", 9), ("Coinc. %", "coincide_con_regla_%", 9)]
    print("".join(f"{t:<{w}}" for t, _, w in cols))
    for e in estrategias:
        celdas = []
        for _, k, w in cols:
            v = e.get(k)
            s = "—" if v is None else (f"{v:,.2f}" if isinstance(v, float) else str(v))
            celdas.append(f"{s:<{w}}")
        print("".join(celdas))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Comparación del §16: sin LLM · con LLM · comprar y mantener, misma ventana y mismo Paper.")
    ap.add_argument("--dias", type=int, default=120, help="últimos N días de la serie auditada (por defecto 120)")
    ap.add_argument("--desde", help="primera vela de la ventana, YYYY-MM-DD (alternativa a --dias)")
    ap.add_argument("--hasta", help="última vela de la ventana, YYYY-MM-DD (por defecto la última de la serie)")
    ap.add_argument("--salida", help="ruta del JSON (por defecto cfg.ruta_comparacion = backend/datos/comparacion.json)")
    ap.add_argument("--sin-llm", action="store_true", help="omite la estrategia con LLM (no se llama a ningún proveedor)")
    ap.add_argument("--proveedor", choices=["ollama", "localia"], help="proveedor del LLM para la estrategia con LLM (por defecto cfg.llm_proveedor)")
    ap.add_argument("--figura", action="store_true", help="genera docs/evidencia/fig_comparacion.png (requiere matplotlib)")
    args = ap.parse_args(argv)

    cfg = config()
    ruta_salida = args.salida or getattr(cfg, "ruta_comparacion", os.path.join(AQUI, "datos", "comparacion.json"))
    precios = serie_auditada()
    desde, hasta = ventana(precios, args)
    f_desde, f_hasta = precios.fecha.iloc[desde].strftime("%Y-%m-%d"), precios.fecha.iloc[hasta].strftime("%Y-%m-%d")
    dias = hasta - desde + 1
    modelo = Modelo(cfg.modelo_version)
    print(f"Ventana: {f_desde} → {f_hasta} ({dias} velas diarias) · modelo {modelo.version} · capital {cfg.capital_inicial:,.0f} USDT · costo {100 * cfg.costo:.2f} %")

    t = time.perf_counter()
    sin = replay(cfg, modelo, precios, desde, hasta)
    print(f"Sin LLM: {len(sin['ciclos'])} ciclos en {time.perf_counter() - t:.1f} s")
    estrategias = [estrategia_json("sin_llm", ETIQUETAS["sin_llm"], sin, con_llm=False)]

    llm, omitida = None, None
    if args.sin_llm:
        omitida = "omitida con --sin-llm: no se llamó a Ollama"
    else:
        p, motivo = proponente_llm(cfg, args.proveedor)
        if p is None:
            omitida = motivo
        else:
            llm = info_llm(cfg, p)
            print(f"Con LLM ({NOMBRES_PROVEEDOR.get(llm['proveedor'], llm['proveedor'])}, modelo {llm['modelo']}): {dias} llamadas al LLM, una por vela…")
            t = time.perf_counter()

            def avance(i, total, fila):
                if i % 10 == 0 or i == total:
                    print(f"  {i}/{total} · {fila['fecha_vela']} · {fila['fuente']} → {fila['propuesta']} → {fila['accion']} · {fila['latencia_ms']:.0f} ms · {time.perf_counter() - t:.0f} s")
            con = replay(cfg, modelo, precios, desde, hasta, proponer=p, progreso=avance)
            estrategias.append(estrategia_json("con_llm", etiqueta_llm(llm), con, con_llm=True))
    if omitida:
        print(f"Con LLM: {omitida}")

    pasiva = comprar_y_mantener(cfg, precios, desde, hasta)
    estrategias.append(estrategia_json("comprar_y_mantener", ETIQUETAS["comprar_y_mantener"], pasiva, con_llm=False))

    salida = {"generado_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "ventana": {"desde": f_desde, "hasta": f_hasta, "dias": dias, "fuente": fuente_ventana(precios, desde)},
              "capital_inicial": cfg.capital_inicial, "costo": cfg.costo, "llm": llm, "estrategias": estrategias,
              "lectura": lectura(estrategias, dias, omitida)}
    if omitida:
        salida["con_llm_omitida"] = omitida
    os.makedirs(os.path.dirname(os.path.abspath(ruta_salida)), exist_ok=True)
    with open(ruta_salida, "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=1)
    csv1, csv2 = escribir_csv(ruta_salida, estrategias)

    print()
    tabla(estrategias)
    print()
    print(salida["lectura"])
    print()
    print(f"JSON: {os.path.abspath(ruta_salida)}\nCSV: {os.path.abspath(csv1)} · {os.path.abspath(csv2)}")
    if args.figura and figura(estrategias, salida, RUTA_FIGURA):
        print(f"Figura: {os.path.abspath(RUTA_FIGURA)}")
    return salida


if __name__ == "__main__":
    main()
