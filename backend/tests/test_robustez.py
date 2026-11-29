"""Robustez para dejar el agente prendido días: el registro serializa el acceso a SQLite entre el hilo del programador y la API,
el programador sobrevive aunque ni la bitácora se deje escribir, /api/estado dice si el hilo sigue vivo, y una vela cuenta como
cerrada solo un minuto después de su cierre (reloj local adelantado)."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.ciclo import Programador
from app.main import crear_app
from app.mexc import DIA_MS, ErrorDatos, MARGEN_CIERRE_MS, validar
from app.registro import Registro
from tests.conftest import CLAVE, velas_crudas, velas_validas


def test_registro_serializa_hilos_y_no_confirma_a_medias(cfg):
    reg = Registro(":memory:", cfg.capital_inicial)
    dentro, suelta = threading.Event(), threading.Event()

    def transaccion_larga():                                   # como guardar_ciclo a medias: con el cerrojo tomado y un INSERT sin confirmar
        with reg._cerrojo:
            reg.con.execute("INSERT INTO eventos (creado_utc, tipo, detalle) VALUES ('x', 'ciclo', 'a medias')")
            dentro.set(); suelta.wait(2)
            reg.con.rollback()                                 # la transacción falla: no debe quedar nada de ella
    h = threading.Thread(target=transaccion_larga)
    h.start()
    assert dentro.wait(2)
    t0 = time.perf_counter()
    otro = threading.Thread(target=lambda: reg.evento("prueba", "desde otro hilo"))
    otro.start(); otro.join(0.3)
    assert otro.is_alive()                                     # el evento (que hace commit) espera a que termine la transacción del otro hilo
    suelta.set(); h.join(2); otro.join(2)
    assert not otro.is_alive() and time.perf_counter() - t0 >= 0.25
    tipos = [e["tipo"] for e in reg.eventos()]
    assert "prueba" in tipos and "ciclo" not in tipos          # el commit del otro hilo no confirmó la transacción fallida
    assert all(getattr(getattr(Registro, n), "__wrapped__", None) is not None for n in ("evento", "error", "guardar_ciclo", "guardar_orden", "cambiar_modo", "ciclos"))


def test_programador_sobrevive_si_ni_la_bitacora_se_deja_escribir():
    class RegRoto:
        def error(self, *a):
            raise RuntimeError("database is locked")

    class AgenteRoto:
        reg = RegRoto()
        def ciclo(self):
            raise RuntimeError("falla cualquiera")
    p = Programador(AgenteRoto(), revision_s=0.01)
    p.iniciar()
    time.sleep(0.15)
    assert p.hilo.is_alive() and p.info()["vivo"] and p.info()["ultima_revision_utc"] is not None
    p.parar(); p.hilo.join(1)
    assert not p.hilo.is_alive() and p.info()["vivo"] is False


def test_estado_informa_si_el_programador_vive(cfg, modelo, precios):
    velas, ahora = velas_validas(precios, 60)
    app = crear_app(cfg, modelo, obtener_velas=lambda: velas, registro=Registro(":memory:", cfg.capital_inicial), programar=True, reloj=lambda: ahora)
    with TestClient(app) as c:
        e = c.get("/api/estado", headers=CLAVE).json()
        assert e["programador"]["vivo"] is True and e["programador"]["revision_s"] == cfg.revision_s
    e2 = TestClient(crear_app(cfg, modelo, obtener_velas=lambda: velas, registro=Registro(":memory:", cfg.capital_inicial), programar=False, reloj=lambda: ahora)).get("/api/estado", headers=CLAVE).json()
    assert e2["programador"] is None


def test_vela_cuenta_como_cerrada_solo_un_minuto_despues(precios):
    filas = velas_crudas(precios, 60, incluir_abierta=False)
    cierre_ultima = filas[-1][0] + DIA_MS                     # el instante exacto del cierre de la última vela
    assert MARGEN_CIERRE_MS == 60_000
    justo = validar(filas, "BTCUSDT", "1d", cierre_ultima + 30_000, 36)
    assert justo[-1].apertura_ms == filas[-2][0]              # medio minuto después: todavía no se toma
    ya = validar(filas, "BTCUSDT", "1d", cierre_ultima + MARGEN_CIERRE_MS, 36)
    assert ya[-1].apertura_ms == filas[-1][0]                 # al minuto sí
    with pytest.raises(ErrorDatos):
        validar(filas[-10:], "BTCUSDT", "1d", cierre_ultima + MARGEN_CIERRE_MS, 36)   # pocas velas sigue siendo error
