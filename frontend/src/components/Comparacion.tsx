// Sección "Comparación de estrategias": tabla de métricas + curvas de patrimonio + lectura, a partir de GET /api/comparacion.

import type { Comparacion as DatosComparacion } from '../api'
import CurvasComparacion from './CurvasComparacion'

export type EstadoComparacion = 'cargando' | 'sin' | 'ok' | 'error'

const num = (x: number, d = 2) => x.toLocaleString('es-MX', { minimumFractionDigits: d, maximumFractionDigits: d })
const pctFirmado = (x: number, d = 2) => `${x > 0 ? '+' : x < 0 ? '−' : ''}${Math.abs(x).toFixed(d)} %`
/** Nombre legible del proveedor con el que se corrió la estrategia con LLM (mismo valor que llm.proveedor en comparacion.json). */
const NOMBRE_PROVEEDOR: Record<string, string> = { ollama: 'Ollama local', localia: 'Local IA (servidor del profe)' }
const hora = (iso: string) => new Date(iso).toLocaleString('es-MX', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
const pctFraccion = (x: number, d = 2) => `${(100 * x).toFixed(d)} %`

/** "comisión 0.10 %, deslizamiento 0.05 %, stop loss 5 %, take profit 10 %": solo los parámetros que el JSON trae. */
function textoParametros(p: NonNullable<DatosComparacion['parametros']>): string {
  const partes: string[] = []
  if (p.costo != null) partes.push(`comisión ${pctFraccion(p.costo)}`)
  if (p.deslizamiento != null) partes.push(`deslizamiento ${pctFraccion(p.deslizamiento)}`)
  if (p.stop_loss != null) partes.push(`stop loss ${pctFraccion(p.stop_loss, 0)}`)
  if (p.take_profit != null) partes.push(`take profit ${pctFraccion(p.take_profit, 0)}`)
  if (p.exposicion_max != null) partes.push(`exposición máxima ${pctFraccion(p.exposicion_max, 0)}`)
  if (p.umbral != null) partes.push(`umbral ${pctFraccion(p.umbral)}`)
  if (p.filtro_sma20 != null) partes.push(p.filtro_sma20 ? 'filtro SMA20 encendido' : 'filtro SMA20 apagado')
  return partes.join(', ')
}

export default function Comparacion({
  datos,
  estado,
  mensajeError,
  onActualizar,
}: {
  datos: DatosComparacion | null
  estado: EstadoComparacion
  mensajeError: string
  onActualizar: () => void
}) {
  const estrategias = datos?.estrategias ?? []
  const conRespaldos = estrategias.some((e) => e.respaldos != null || e['coincide_con_regla_%'] != null)
  const conSalidas = estrategias.some((e) => e.salidas_stop_loss != null || e.salidas_take_profit != null)
  const conCostos = estrategias.some((e) => e.costos_totales != null)
  const parametros = datos?.parametros && textoParametros(datos.parametros)

  return (
    <section className="bitacora comparacion">
      <div className="tira-cabeza">
        <h2>Comparación de estrategias</h2>
        <p className="suave">
          {datos
            ? `${datos.ventana.dias} días, del ${datos.ventana.desde} al ${datos.ventana.hasta} · ${datos.ventana.fuente} · capital ${num(datos.capital_inicial, 0)} USDT, costo ${(100 * datos.costo).toFixed(2)} % · generada ${hora(datos.generado_utc)}`
            : 'las mismas velas, el mismo capital y los mismos límites de riesgo para sin LLM, con LLM y comprar y mantener.'}
        </p>
        <button type="button" className="fantasma" onClick={onActualizar} disabled={estado === 'cargando'}>
          {estado === 'cargando' ? 'Cargando…' : 'Actualizar'}
        </button>
      </div>

      {estado === 'sin' && (
        <p className="ultimo">
          Aún no se corre la comparación: <code>python backend/comparar.py</code>
        </p>
      )}
      {estado === 'error' && <p className="ultimo rojo-texto">{mensajeError}</p>}

      {datos && (
        <>
          {datos.con_llm_omitida && <p className="ultimo">La estrategia con LLM se omitió: {datos.con_llm_omitida}</p>}
          <div className="bitacora-lienzo">
            <table>
              <thead>
                <tr>
                  <th>Estrategia</th>
                  <th>Rendimiento neto</th>
                  <th>Patrimonio final</th>
                  <th>Operaciones</th>
                  <th>Win rate</th>
                  <th>Drawdown máx.</th>
                  <th>Latencia media</th>
                  <th>Rechazadas</th>
                  {conSalidas && <th title="Ventas que ejecutó el riesgo por stop loss / take profit">Salidas SL/TP</th>}
                  {conCostos && <th title="Comisiones y deslizamiento pagados, en USDT">Costos</th>}
                  {conRespaldos && <th>Respaldos</th>}
                  {conRespaldos && <th>Coincide con la regla</th>}
                </tr>
              </thead>
              <tbody>
                {estrategias.map((e) => (
                  <tr key={e.clave}>
                    <td className="motivo">
                      <span className={`muestra ${e.clave}`} aria-hidden="true"></span>
                      {e.etiqueta}
                    </td>
                    <td className={e['rendimiento_neto_%'] >= 0 ? 'sube' : 'baja'}>{pctFirmado(e['rendimiento_neto_%'])}</td>
                    <td>{num(e.patrimonio_final)}</td>
                    <td>{e.operaciones}</td>
                    <td>{e['win_rate_%'] == null ? '—' : `${e['win_rate_%'].toFixed(0)} %`}</td>
                    <td>{pctFirmado(e['max_drawdown_%'])}</td>
                    <td>{e.latencia_media_ms < 10 ? `${e.latencia_media_ms.toFixed(1)} ms` : `${Math.round(e.latencia_media_ms)} ms`}</td>
                    <td
                      title={
                        Object.entries(e.rechazos_por_motivo ?? {})
                          .map(([m, n]) => `${m}: ${n}`)
                          .join(' · ') || 'sin rechazos'
                      }
                    >
                      {e.rechazadas}
                      {e.ciclos ? <span className="suave"> / {e.ciclos}</span> : null}
                    </td>
                    {conSalidas && <td>{e.salidas_stop_loss != null || e.salidas_take_profit != null ? `${e.salidas_stop_loss ?? 0} / ${e.salidas_take_profit ?? 0}` : '—'}</td>}
                    {conCostos && <td>{e.costos_totales != null ? num(e.costos_totales) : '—'}</td>}
                    {conRespaldos && <td>{e.respaldos ?? '—'}</td>}
                    {conRespaldos && <td>{e['coincide_con_regla_%'] != null ? `${e['coincide_con_regla_%'].toFixed(0)} %` : '—'}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {parametros && <p className="ultimo pie-tabla">Misma ventana y mismo Paper: {parametros}.</p>}
          <div className="curvas-lienzo">
            <CurvasComparacion estrategias={estrategias} capitalInicial={datos.capital_inicial} />
          </div>
          <ul className="leyenda" aria-label="Leyenda de las curvas">
            {estrategias.map((e) => (
              <li key={e.clave}>
                <span className={`muestra ${e.clave}`} aria-hidden="true"></span>
                {e.etiqueta}
              </li>
            ))}
            <li>
              <span className="muestra capital" aria-hidden="true"></span>
              capital inicial
            </li>
          </ul>
          {datos.llm && (
            <p className="ultimo">
              LLM de la comparación: <code>{datos.llm.modelo}</code> · {NOMBRE_PROVEEDOR[datos.llm.proveedor] ?? datos.llm.proveedor}
              {datos.llm.version_ollama ? ` ${datos.llm.version_ollama}` : ''}
              {datos.llm.hardware.cpu ? ` · ${datos.llm.hardware.cpu}` : ''}
              {datos.llm.hardware.ram_gb != null ? ` · ${datos.llm.hardware.ram_gb} GB RAM` : ''} · {datos.llm.hardware.gpu ?? 'sin GPU'}
            </p>
          )}
          {datos.lectura && <p className="ultimo lectura">{datos.lectura}</p>}
        </>
      )}
    </section>
  )
}
