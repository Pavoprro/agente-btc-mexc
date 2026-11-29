"""Prueba de Local IA (el servidor del profesor) desde la red de la Ibero, como pidió él: al menos dos veces.

Qué hace, en orden:
  1. `--veces` veces (2 por defecto) pide una propuesta de prueba al gateway con el último pronóstico real (GET /api/llm?probar=true&proveedor=localia).
  2. Cambia el proveedor activo del agente a localia, intenta un ciclo (POST /api/ciclo: si la vela de hoy ya se procesó, el backend lo dice y no
     la repite) y regresa al proveedor que estaba (ollama). Se salta con --sin-ciclo.
  3. Escribe docs/evidencia/prueba_localia_ibero.json y agrega un apartado a docs/BITACORA.md (se salta con --sin-bitacora).
Usa el backend que corre en http://localhost:8765 (arrancar.bat o arrancar_fondo.vbs); si no está corriendo, levanta la app en este mismo
proceso, sin programador, sobre la misma base. Nunca imprime claves. Sale con 0 solo si todas las pruebas respondieron.
Uso (desde backend/):  python probar_localia.py [--veces 2] [--sin-ciclo] [--sin-bitacora]     (o doble clic en probar_localia.bat)"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

import httpx

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.normpath(os.path.join(AQUI, ".."))
EVIDENCIA = os.path.join(RAIZ, "docs", "evidencia", "prueba_localia_ibero.json")
BITACORA = os.path.join(RAIZ, "docs", "BITACORA.md")
URL_BACKEND = "http://127.0.0.1:8765"


def ahora_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def cliente_backend(cfg, url: str = URL_BACKEND):
    """Cliente contra el backend en vivo; si no responde, TestClient sobre la app en este proceso (sin programador)."""
    cabeceras = {"X-API-Key": cfg.api_key}
    try:
        httpx.get(url + "/api/salud", timeout=3).raise_for_status()
        return httpx.Client(base_url=url, headers=cabeceras, timeout=cfg.localia_timeout_s + 30), f"backend en vivo en {url}"
    except Exception:
        from fastapi.testclient import TestClient
        from app.main import crear_app
        c = TestClient(crear_app(cfg, programar=False))
        c.headers.update(cabeceras)
        return c, "app levantada en este proceso (el backend no estaba corriendo)"


def _sin_variables(d):
    """Quita el diccionario de 22 variables del ciclo para que la evidencia quede legible."""
    if isinstance(d, dict):
        return {k: _sin_variables(v) for k, v in d.items() if k != "variables"}
    return d


def _resumen_ciclo(resultado: dict) -> str:
    if "error" in resultado:
        return resultado["error"]
    if resultado.get("motivo"):
        return resultado["motivo"]
    return "ciclo nuevo: " + str((resultado.get("ciclo") or {}).get("accion"))


def probar(c, veces: int = 2, ciclo: bool = True) -> dict:
    """Corre las pruebas contra el cliente `c` (ya con la clave en las cabeceras). Devuelve el dict de evidencia, sin claves."""
    res = {"generado_utc": ahora_utc(), "veces": veces, "pruebas": [], "ciclo": None, "proveedor_final": None}
    for i in range(1, veces + 1):
        t0 = time.perf_counter()
        try:
            r = c.get("/api/llm", params={"probar": "true", "proveedor": "localia"})
            d = r.json() if r.status_code == 200 else {"error": f"HTTP {r.status_code}: {r.text[:300]}"}
        except Exception as e:
            d = {"error": f"{type(e).__name__}: {e}"[:300]}
        loc = (d.get("proveedores") or {}).get("localia") or {}
        prueba = d.get("prueba") or {}
        ok = bool(prueba) and "error" not in prueba and "error" not in d
        error = prueba.get("error") or d.get("error")
        res["pruebas"].append({"intento": i, "hora_utc": ahora_utc(), "ok": ok, "url": loc.get("url"), "modelo": loc.get("modelo"),
                               "disponible": loc.get("disponible"), "version": loc.get("version"), "modelos_instalados": d.get("modelos_instalados"),
                               "propuesta": prueba if ok else None, "error": error,
                               "latencia_llm_ms": prueba.get("latencia_ms"), "total_ms": round(1000 * (time.perf_counter() - t0), 1)})
        detalle = f"{prueba.get('accion')} en {prueba.get('latencia_ms')} ms" if ok else error
        print(f"  intento {i}: {'OK' if ok else 'FALLO'} · {loc.get('modelo')} · {detalle}")
    if ciclo and any(p["ok"] for p in res["pruebas"]):
        antes = c.get("/api/salud").json()["llm"]["proveedor"]
        cambio = c.post("/api/llm/proveedor", params={"nombre": "localia"})
        try:
            rc = c.post("/api/ciclo")
            resultado = rc.json() if rc.status_code == 200 else {"error": f"HTTP {rc.status_code}: {rc.text[:300]}"}
        except Exception as e:
            resultado = {"error": f"{type(e).__name__}: {e}"[:300]}
        if antes and antes != "localia":
            c.post("/api/llm/proveedor", params={"nombre": antes})
        res["ciclo"] = {"proveedor_antes": antes, "cambio_http": cambio.status_code, "resultado": _sin_variables(resultado)}
        res["proveedor_final"] = c.get("/api/salud").json()["llm"]["proveedor"]
        print(f"  ciclo con localia: {_resumen_ciclo(resultado)}; proveedor activo al terminar: {res['proveedor_final']}")
    return res


def renglones_bitacora(res: dict) -> str:
    ok = [p for p in res["pruebas"] if p["ok"]]
    fecha = res["generado_utc"][:10]
    partes = []
    for p in res["pruebas"]:
        if p["ok"]:
            pr = p["propuesta"]
            partes.append(f"intento {p['intento']}: `{p['modelo']}` propuso *{pr['accion']}* en {pr['latencia_ms']:,.0f} ms para la vela {pr['fecha_vela']}")
        else:
            partes.append(f"intento {p['intento']}: falló ({p['error']})")
    lineas = [f"\n## {fecha} · Local IA (servidor del profesor) probada en la red de la Ibero con `probar_localia.py`",
              f"- Pruebas al gateway: {len(ok)} de {len(res['pruebas'])} respondieron. " + "; ".join(partes) + "."]
    if res["ciclo"]:
        r = res["ciclo"]["resultado"]
        if "error" in r:
            que = f"falló ({r['error']})"
        elif r.get("duplicado"):
            que = f"{r['motivo']} (idempotencia por vela)"
        elif r.get("omitido"):
            que = r["motivo"]
        else:
            ci = r["ciclo"]
            que = f"ciclo nuevo para la vela {ci['fecha_vela']}: propuesta *{ci['propuesta']}* de `{ci['llm']}` → acción *{ci['accion']}* ({ci['motivo']})"
        lineas.append(f"- Ciclo con el proveedor cambiado a localia: {que}. Proveedor activo al terminar: {res['proveedor_final']}.")
    if ok:
        p = ok[0]
        lineas.append(f"- Gateway: {p['url']}, modelos listados: {', '.join(p['modelos_instalados'] or []) or '?'}; TLS verificado con la CA del kit.")
    lineas.append("- Evidencia: `docs/evidencia/prueba_localia_ibero.json`.")
    return "\n".join(lineas) + "\n"


def guardar(res: dict, ruta_evidencia: str = EVIDENCIA, ruta_bitacora: str | None = BITACORA) -> None:
    os.makedirs(os.path.dirname(ruta_evidencia), exist_ok=True)
    with open(ruta_evidencia, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    if ruta_bitacora:
        with open(ruta_bitacora, "a", encoding="utf-8") as f:
            f.write(renglones_bitacora(res))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--veces", type=int, default=2)
    ap.add_argument("--sin-ciclo", action="store_true")
    ap.add_argument("--sin-bitacora", action="store_true")
    ap.add_argument("--url", default=URL_BACKEND)
    a = ap.parse_args(argv)
    sys.path.insert(0, AQUI)
    from app.config import config
    cfg = config()
    if not cfg.localia_clave:
        print("LOCALIA_CLAVE está vacía en backend/.env: no hay nada que probar.")
        return 2
    c, como = cliente_backend(cfg, a.url)
    print(f"Local IA: {cfg.localia_url} · modelo {cfg.localia_modelo} · {como}")
    print(f"Pidiendo {a.veces} propuestas de prueba (hasta {cfg.localia_timeout_s} s cada una)...")
    res = probar(c, veces=max(1, a.veces), ciclo=not a.sin_ciclo)
    guardar(res, EVIDENCIA, None if a.sin_bitacora else BITACORA)
    ok = sum(p["ok"] for p in res["pruebas"])
    print(f"\n{ok} de {len(res['pruebas'])} pruebas respondieron. Evidencia en {os.path.relpath(EVIDENCIA, RAIZ)}"
          + ("" if a.sin_bitacora else " y apartado agregado a docs/BITACORA.md"))
    if ok < len(res["pruebas"]):
        print("Si el error dice 401: revisar LOCALIA_CLAVE en backend/.env (se transcribió de una foto; un 0 por una O basta para que falle).")
        print("Si dice ConnectTimeout: esta laptop no está en la red de la Ibero o el gateway está apagado.")
    return 0 if ok == len(res["pruebas"]) else 1


if __name__ == "__main__":
    sys.exit(main())
