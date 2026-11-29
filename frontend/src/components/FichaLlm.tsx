// Ficha "LLM": los dos proveedores (Ollama en esta máquina y "Local IA", el servidor del profesor), pestañas para elegir el activo
// sin reiniciar, hardware y latencia, y un botón que le pide al activo una propuesta de prueba.

import type { InfoLlm, InfoProveedor, NombreProveedor, SaludLlm } from '../api'

const ACCION_TEXTO = { comprar: 'Comprar', mantener: 'Mantener', vender: 'Vender' }
const NOMBRES: Record<NombreProveedor, string> = { ollama: 'Ollama local', localia: 'Local IA (servidor del profe)' }
const ORDEN: NombreProveedor[] = ['ollama', 'localia']

/** Un backend sin la ampliación manda solo las claves planas: se arman los proveedores a partir de ellas para no tronar. */
function proveedoresDe(llm: SaludLlm): Record<NombreProveedor, InfoProveedor | null> {
  if (llm.proveedores) return llm.proveedores
  const ollama: InfoProveedor | null = llm.configurado
    ? {
        proveedor: 'ollama',
        modelo: llm.modelo,
        url: llm.url,
        configurado: true,
        disponible: llm.disponible,
        version: llm.version_ollama,
        hardware: llm.hardware ?? null,
        ultima_latencia_ms: llm.ultima_latencia_ms,
      }
    : null
  return { ollama, localia: null }
}

function textoDisponible(nombre: NombreProveedor, p: InfoProveedor): string {
  if (p.disponible) return 'disponible'
  return nombre === 'localia' ? 'no responde desde esta red (solo en la Ibero)' : 'no responde (¿Ollama apagado?)'
}

export default function FichaLlm({
  llm,
  info,
  autenticado,
  probando,
  cambiando,
  errorPrueba,
  onProbar,
  onCambiar,
}: {
  llm: SaludLlm | null
  info: InfoLlm | null
  autenticado: boolean
  probando: boolean
  cambiando: boolean
  errorPrueba: string
  onProbar: () => void
  onCambiar: (nombre: NombreProveedor) => void
}) {
  const proveedores = llm ? proveedoresDe(llm) : null
  const activo: NombreProveedor = llm?.proveedor ?? 'ollama'
  const configurado = !!llm?.configurado
  const hw = llm?.hardware
  const prueba = info?.prueba

  return (
    <article className="ficha">
      <h2>LLM: Ollama local y Local IA</h2>
      {llm && !configurado && <p className="ultimo">Sin LLM: el agente decide solo con la regla (LLM_MODELO vacío en backend/.env).</p>}
      {llm && configurado && autenticado && proveedores && (
        <div className="pestanas" role="group" aria-label="Proveedor activo del LLM">
          {ORDEN.map((nombre) => (
            <button
              key={nombre}
              type="button"
              className={nombre === activo ? '' : 'fantasma'}
              aria-pressed={nombre === activo}
              disabled={cambiando || probando || !proveedores[nombre]}
              onClick={() => nombre !== activo && onCambiar(nombre)}
              title={proveedores[nombre] ? `usar ${NOMBRES[nombre]}` : 'no configurado en backend/.env'}
            >
              {nombre === activo ? `Activo: ${NOMBRES[nombre]}` : NOMBRES[nombre]}
            </button>
          ))}
        </div>
      )}
      {llm && proveedores && (
        <dl>
          {ORDEN.map((nombre) => {
            const p = proveedores[nombre]
            return (
              <div key={nombre} className={nombre === activo && configurado ? 'activo' : ''}>
                <dt>{NOMBRES[nombre]}</dt>
                <dd>
                  {p ? (
                    <>
                      <span className={`punto ${p.disponible ? 'verde' : 'rojo'}`} aria-hidden="true"></span> {textoDisponible(nombre, p)} · <code>{p.modelo ?? '—'}</code> ·{' '}
                      <code>{p.url}</code>
                      {p.version ? ` · v${p.version}` : ''}
                      {p.ultima_latencia_ms != null ? ` · ${Math.round(p.ultima_latencia_ms)} ms` : ''}
                      {info && nombre === activo && info.modelos_instalados.length > 0 && <span className="suave"> · instalados: {info.modelos_instalados.join(', ')}</span>}
                    </>
                  ) : nombre === 'localia' ? (
                    <span className="suave">sin clave en backend/.env</span>
                  ) : (
                    <span className="suave">LLM_MODELO vacío en backend/.env</span>
                  )}
                </dd>
              </div>
            )
          })}
          <div>
            <dt>Hardware</dt>
            <dd>{hw ? `${hw.cpu}${hw.ram_gb != null ? ` · ${hw.ram_gb} GB RAM` : ''} · ${hw.gpu ?? 'sin GPU'}` : 'el backend aún no lo reporta'}</dd>
          </div>
          <div>
            <dt>Última latencia</dt>
            <dd>{llm.ultima_latencia_ms != null ? `${Math.round(llm.ultima_latencia_ms)} ms del proveedor activo` : 'sin llamadas todavía'}</dd>
          </div>
        </dl>
      )}
      {llm && configurado && autenticado && (
        <div className="prueba-llm">
          <button type="button" className="fantasma" onClick={onProbar} disabled={probando || cambiando}>
            {probando ? 'Esperando al modelo…' : `Probar el LLM ahora (${NOMBRES[activo]})`}
          </button>
          {errorPrueba ? (
            <p className="ultimo rojo-texto">{errorPrueba}</p>
          ) : prueba?.error ? (
            <p className="ultimo rojo-texto">Falló la prueba: {prueba.error}</p>
          ) : prueba?.accion ? (
            <p className="ultimo">
              Propuesta de prueba{prueba.modelo ? ` de ${prueba.modelo}` : ''}: <strong>{ACCION_TEXTO[prueba.accion]}</strong>
              {prueba.latencia_ms != null ? ` en ${Math.round(prueba.latencia_ms)} ms` : ''}. {prueba.justificacion ?? ''}
            </p>
          ) : null}
        </div>
      )}
    </article>
  )
}
