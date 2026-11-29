"""Los nueve escenarios de error del §15 corren de corrido con backend/demostrar_errores.py (el mismo script que genera
docs/evidencia/errores.md), sin red y sin tocar datos/agente.db. Aquí se exige que los nueve den OK con todas sus comprobaciones."""
from demostrar_errores import NOMBRES, config_demo, correr_escenarios, documento_markdown


def test_los_nueve_escenarios_del_15_dan_ok(modelo, precios):
    escenarios = correr_escenarios(modelo, precios, config_demo())
    assert [e["n"] for e in escenarios] == list(range(1, 10)) and [e["escenario"] for e in escenarios] == [NOMBRES[n] for n in range(1, 10)]
    fallas = [(e["n"], c["comprobacion"]) for e in escenarios for c in e["comprobaciones"] if not c["ok"]]
    fallas += [(e["n"], e["excepcion_inesperada"]) for e in escenarios if e["excepcion_inesperada"]]
    assert fallas == [] and all(e["veredicto"] == "OK" for e in escenarios), fallas
    assert all(len(e["comprobaciones"]) >= 4 and e["provocado"] and e["respuesta_del_agente"] and e["registro_sqlite"] and e["prueba_automatizada"] for e in escenarios)
    md = documento_markdown(escenarios, "2026-01-01T00:00:00+00:00", precios)
    assert "9 de 9 escenarios OK" in md and md.count("| **OK** |") == 9
