// Los nueve escenarios de error del §15 con el conteo observado en la bitácora cargada y en esta sesión del panel.

import type { Bitacora } from '../api'

export interface Escenario {
  nombre: string
  conteo: number
  nota: string
}

/** Clasifica errores y eventos de la bitácora en los nueve escenarios (tipos exactos del contrato del backend). */
export function contarEscenarios(b: Bitacora | null, duplicados: number, textoDuplicado: string): Escenario[] {
  const n = { api: 0, atrasado: 0, ollama: 0, json: 0, clave: 0, saldo: 0, reinicio: 0, detencion: 0 }
  for (const e of b?.errores ?? []) {
    if (e.tipo === 'datos') {
      if (/atras/i.test(e.detalle)) n.atrasado++
      else n.api++
    } else if (e.tipo === 'llm') n.ollama++
    else if (e.tipo === 'propuesta_invalida') n.json++
    else if (e.tipo === 'paper') n.saldo++
  }
  for (const ev of b?.eventos ?? []) {
    if (ev.tipo === 'acceso_rechazado') n.clave++
    else if (ev.tipo === 'arranque' && /[1-9]\d* ciclos previos/.test(ev.detalle)) n.reinicio++ // el primer arranque (0 ciclos previos) no es un reinicio
    else if (ev.tipo === 'detenido') n.detencion++
  }
  return [
    { nombre: 'API sin respuesta o con límite', conteo: n.api, nota: 'errores de tipo datos' },
    { nombre: 'Dato atrasado', conteo: n.atrasado, nota: 'datos: vela más vieja que el límite' },
    { nombre: 'Ollama detenido', conteo: n.ollama, nota: 'errores de tipo llm; cae a la regla' },
    { nombre: 'JSON inválido', conteo: n.json, nota: 'propuesta fuera de esquema; cae a la regla' },
    { nombre: 'Clave incorrecta', conteo: n.clave, nota: '401 registrados como acceso_rechazado' },
    { nombre: 'Saldo insuficiente', conteo: n.saldo, nota: 'errores de tipo paper' },
    { nombre: 'Evento duplicado', conteo: duplicados, nota: textoDuplicado || 'misma vela pedida dos veces en esta sesión' },
    { nombre: 'Reinicio del backend', conteo: n.reinicio, nota: 'arranques con la cuenta restaurada de SQLite' },
    { nombre: 'Botón de detención', conteo: n.detencion, nota: 'eventos detenido' },
  ]
}

export default function ErroresControlados({ escenarios, entradas }: { escenarios: Escenario[]; entradas: number }) {
  const vistos = escenarios.filter((e) => e.conteo > 0).length
  return (
    <section className="errores">
      <div className="tira-cabeza">
        <h2>Errores controlados: los nueve escenarios del §15</h2>
        <p className="suave">
          {vistos} de 9 observados en las últimas {entradas} entradas de cada tabla de la bitácora (el duplicado se cuenta en esta sesión del panel).
        </p>
      </div>
      <ul className="escenarios">
        {escenarios.map((e) => (
          <li key={e.nombre}>
            <span className={`punto ${e.conteo > 0 ? 'verde' : 'gris'}`} aria-hidden="true"></span>
            <span className="nombre">{e.nombre}</span>
            <span className="conteo">{e.conteo}</span>
            <span className="nota suave">{e.nota}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
