// Curvas de patrimonio de las tres estrategias de comparar.py (sin LLM / con LLM / comprar y mantener). SVG puro, sin librerías.

import type { Estrategia } from '../api'

const ANCHO = 1000
const ALTO = 300
const MARGEN = { arriba: 18, abajo: 40, izq: 78, der: 18 }

const num0 = (x: number) => x.toLocaleString('es-MX', { maximumFractionDigits: 0 })

export default function CurvasComparacion({ estrategias, capitalInicial }: { estrategias: Estrategia[]; capitalInicial: number }) {
  // Eje X: la unión ordenada de fechas de todas las curvas (normalmente son las mismas para las tres).
  const fechas = [...new Set(estrategias.flatMap((e) => e.curva.map((p) => p.fecha)))].sort()
  const valores = estrategias.flatMap((e) => e.curva.map((p) => p.patrimonio))
  if (fechas.length < 2 || valores.length === 0) return <p className="ultimo">La comparación no trae curvas de patrimonio.</p>

  const minimo = Math.min(...valores, capitalInicial)
  const maximo = Math.max(...valores, capitalInicial)
  const holgura = Math.max(1, (maximo - minimo) * 0.06)
  const yMin = minimo - holgura
  const yMax = maximo + holgura
  const anchoUtil = ANCHO - MARGEN.izq - MARGEN.der
  const altoUtil = ALTO - MARGEN.arriba - MARGEN.abajo
  const x = (i: number) => MARGEN.izq + (i / (fechas.length - 1)) * anchoUtil
  const y = (v: number) => MARGEN.arriba + ((yMax - v) / (yMax - yMin)) * altoUtil
  const indice = new Map(fechas.map((f, i) => [f, i]))
  const primera = fechas[0] ?? ''
  const ultima = fechas[fechas.length - 1] ?? ''
  const media = fechas[Math.floor((fechas.length - 1) / 2)] ?? ''

  const trazo = (e: Estrategia) =>
    e.curva.map((p, k) => `${k === 0 ? 'M' : 'L'}${x(indice.get(p.fecha) ?? 0).toFixed(1)} ${y(p.patrimonio).toFixed(1)}`).join(' ')

  const rejilla = [maximo, (maximo + minimo) / 2, minimo]
  const resumen = estrategias.map((e) => `${e.etiqueta}: ${num0(e.patrimonio_final)} USDT`).join('; ')

  return (
    <svg viewBox={`0 0 ${ANCHO} ${ALTO}`} className="curvas-svg" role="img" aria-label={`Patrimonio de ${primera} a ${ultima} por estrategia. ${resumen}`}>
      <title>
        Patrimonio por estrategia, de {primera} a {ultima}
      </title>
      {rejilla.map((v, i) => (
        <g key={i}>
          <line x1={MARGEN.izq} x2={ANCHO - MARGEN.der} y1={y(v)} y2={y(v)} className="eje" />
          <text x={MARGEN.izq - 10} y={y(v) + 4} textAnchor="end" className="tick">
            {num0(v)}
          </text>
        </g>
      ))}
      <line x1={MARGEN.izq} x2={ANCHO - MARGEN.der} y1={y(capitalInicial)} y2={y(capitalInicial)} className="capital">
        <title>capital inicial: {num0(capitalInicial)} USDT</title>
      </line>
      {estrategias.map((e) => (
        <path key={e.clave} d={trazo(e)} className={`curva ${e.clave}`} fill="none" pathLength={1}>
          <title>
            {e.etiqueta}: termina en {num0(e.patrimonio_final)} USDT
          </title>
        </path>
      ))}
      <line x1={MARGEN.izq} x2={ANCHO - MARGEN.der} y1={ALTO - MARGEN.abajo} y2={ALTO - MARGEN.abajo} className="eje" />
      <text x={x(0)} y={ALTO - 14} textAnchor="start" className="tick">
        {primera}
      </text>
      <text x={x(indice.get(media) ?? 0)} y={ALTO - 14} textAnchor="middle" className="tick">
        {media}
      </text>
      <text x={x(fechas.length - 1)} y={ALTO - 14} textAnchor="end" className="tick">
        {ultima}
      </text>
    </svg>
  )
}
