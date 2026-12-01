// El bot "hablando": los siete pasos del ciclo (§15) con el dato real del último ciclo, encendidos uno por uno,
// y la justificación del LLM escribiéndose letra por letra. Misma información que antes, contada en orden.

import { useEffect, useState } from 'react'
import type { Ciclo } from '../api'
import { reduceMovimiento, useEscritura } from '../hooks'
import { ChipBloqueo, ChipFuente, esSalida, modeloCorto } from './chips'

const ACCION_TEXTO = { comprar: 'Comprar', mantener: 'Mantener', vender: 'Vender' }
const pct = (x: number, d = 2) => `${x > 0 ? '+' : x < 0 ? '−' : ''}${Math.abs(100 * x).toFixed(d)} %`
const num = (x: number, d = 2) => x.toLocaleString('es-MX', { minimumFractionDigits: d, maximumFractionDigits: d })
const horaUtc = (iso?: string | null) => (iso ? `${iso.slice(11, 16)} UTC` : '')

const PASOS = ['Observar la vela', 'Validar datos', 'Pronosticar', 'Proponer', 'Riesgo', 'Ejecutar en Paper', 'Registrar']
const ESPERA_MS = 110

export default function Ciclo7({ ciclo, umbral, maxAntiguedadH }: { ciclo: Ciclo; umbral: number; maxAntiguedadH: number }) {
  const [encendidos, setEncendidos] = useState(reduceMovimiento() ? PASOS.length : 0)

  // Cada vez que llega un ciclo nuevo, los pasos se encienden en secuencia.
  useEffect(() => {
    if (reduceMovimiento()) {
      setEncendidos(PASOS.length)
      return
    }
    setEncendidos(0)
    const ids = PASOS.map((_, i) => window.setTimeout(() => setEncendidos(i + 1), 140 + i * ESPERA_MS))
    return () => ids.forEach(clearTimeout)
  }, [ciclo.fecha_vela, ciclo.creado_utc])

  const esLlm = ciclo.fuente === 'llm'
  const texto = esLlm ? ciclo.justificacion : ciclo.fuente.includes('respaldo') ? `Sin LLM en este ciclo (${ciclo.fuente}): ${ciclo.justificacion}` : `Regla del Avance 5: ${ciclo.justificacion}`
  const escritura = useEscritura(texto, encendidos >= 4)
  const senal = ciclo.estimado > umbral ? 'comprar' : 'efectivo'
  const bloqueos = ciclo.bloqueos.filter((b) => !esSalida(b))
  const salidas = ciclo.bloqueos.filter(esSalida)
  const huboOrden = ciclo.precio_ejecucion != null && ciclo.cantidad != null

  const datos = [
    <>
      vela del <strong>{ciclo.fecha_vela}</strong> · cierre <strong>{num(ciclo.cierre)}</strong> USDT · cerró {horaUtc(ciclo.vela_cerrada_utc)}
    </>,
    <>
      60 velas de MEXC validadas · la última cerrada dentro de las {maxAntiguedadH} h permitidas
    </>,
    <>
      estimado <strong className={ciclo.estimado >= 0 ? 'sube' : 'baja'}>{pct(ciclo.estimado, 3)}</strong> contra umbral {pct(umbral)} → regla:{' '}
      <strong>{senal === 'comprar' ? 'comprar' : 'efectivo'}</strong>
    </>,
    <>
      propuesta <strong>{ACCION_TEXTO[ciclo.propuesta].toLowerCase()}</strong> <ChipFuente ciclo={ciclo} />
      {ciclo.llm_ms != null ? <span className="suave"> · {Math.round(ciclo.llm_ms)} ms</span> : null}
    </>,
    <>
      acción final <strong className={`accion ${ciclo.accion}`}>{ACCION_TEXTO[ciclo.accion]}</strong>
      {salidas.map((b) => (
        <span key={b}>
          {' '}
          <ChipBloqueo nombre={b} />
        </span>
      ))}
      {bloqueos.map((b) => (
        <span key={b}>
          {' '}
          <ChipBloqueo nombre={b} />
        </span>
      ))}
      <span className="motivo-paso"> · {ciclo.motivo}</span>
    </>,
    huboOrden ? (
      <>
        orden <strong>{ACCION_TEXTO[ciclo.accion].toLowerCase()}</strong> a {num(ciclo.precio_ejecucion!)} · {ciclo.cantidad!.toFixed(6)} BTC
        {ciclo.costo != null ? <span className="suave"> · costo {num(ciclo.costo)}</span> : null} · patrimonio {num(ciclo.patrimonio)}
      </>
    ) : (
      <>
        sin orden · efectivo {num(ciclo.efectivo)} · posición {ciclo.unidades.toFixed(6)} BTC · patrimonio <strong>{num(ciclo.patrimonio)}</strong>
      </>
    ),
    <>
      guardado en SQLite{ciclo.creado_utc ? ` a las ${horaUtc(ciclo.creado_utc)}` : ''} · ciclo completo en {num(ciclo.latencia_ms, 0)} ms
      {ciclo.llm_ms != null ? `, ${Math.round(ciclo.llm_ms)} del LLM` : ''}
    </>,
  ]

  return (
    <ol className="ciclo7" aria-label="Los siete pasos del último ciclo">
      {PASOS.map((nombre, i) => {
        const on = i < encendidos
        return (
          <li key={nombre} className={`paso${on ? ' on' : ''}`} style={{ transitionDelay: reduceMovimiento() ? '0ms' : `${i * 30}ms` }}>
            <span className="nodo" aria-hidden="true">
              <span className="n">{i + 1}</span>
            </span>
            <div className="cuerpo">
              <span className="titulo">{nombre}</span>
              <span className="dato">{datos[i]}</span>
              {i === 3 && (
                <button type="button" className={`habla${escritura.completo ? ' listo' : ''}`} onClick={escritura.terminar} title={escritura.completo ? undefined : 'clic para mostrar completo'}>
                  <span className="quien">{esLlm ? modeloCorto(ciclo.llm) || 'LLM' : 'regla'}</span>
                  <span className="texto">
                    {escritura.visible}
                    {!escritura.completo && <span className="cursor" aria-hidden="true" />}
                  </span>
                </button>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
