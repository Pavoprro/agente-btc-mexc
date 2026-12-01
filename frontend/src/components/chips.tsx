// Chips compartidos: fuente de la propuesta (regla / LLM / respaldo) y bloqueos o salidas del riesgo. Valores exactos del backend.

import type { Ciclo } from '../api'

export const PROVEEDOR_CORTO: Record<string, string> = { ollama: 'Ollama', localia: 'Local IA' }

/** "ollama:llama3.2:3b" → "Ollama llama3.2:3b"; "localia:qwen2.5-coder:14b" → "Local IA qwen2.5-coder:14b"; sin prefijo se deja tal cual. */
export function modeloCorto(llm: string | null): string {
  if (!llm) return ''
  const [prefijo, ...resto] = llm.split(':')
  const corto = prefijo ? PROVEEDOR_CORTO[prefijo] : undefined
  return corto && resto.length > 0 ? `${corto} ${resto.join(':')}` : llm
}

/** Chip de la fuente de la propuesta: "regla", "LLM Ollama llama3.2:3b" o "regla (respaldo)". */
export function ChipFuente({ ciclo }: { ciclo: Ciclo }) {
  const esLlm = ciclo.fuente === 'llm'
  const respaldo = ciclo.fuente.includes('respaldo')
  const texto = esLlm ? `LLM ${modeloCorto(ciclo.llm)}`.trim() : ciclo.fuente
  return (
    <span className={`chip${esLlm ? ' llm' : respaldo ? ' respaldo' : ''}`} title={esLlm && ciclo.llm ? `LLM: ${ciclo.llm}` : undefined}>
      {texto}
    </span>
  )
}

/** Nombres legibles de los bloqueos (backend/app/riesgo.py y ciclo.py). stop_loss y take_profit no son bloqueos: son salidas que ejecutó el riesgo. */
export const BLOQUEO_TEXTO: Record<string, string> = {
  dato_atrasado: 'Dato atrasado',
  ya_invertido: 'Ya invertido',
  sin_posicion: 'Sin posición',
  perdida_diaria: 'Pérdida diaria',
  filtro_sma20: 'Filtro SMA20',
  saldo_insuficiente: 'Saldo insuficiente',
  paper: 'Rechazo del simulador',
  propuesta_invalida: 'Propuesta inválida',
  stop_loss: 'Stop loss',
  take_profit: 'Take profit',
}
const SALIDAS = ['stop_loss', 'take_profit']
export const esSalida = (b: string) => SALIDAS.includes(b)

export function ChipBloqueo({ nombre }: { nombre: string }) {
  return <span className={`chip ${esSalida(nombre) ? 'salida' : 'bloqueo'}`}>{BLOQUEO_TEXTO[nombre] ?? nombre}</span>
}
