// Cliente de la API del backend. La clave vive en sessionStorage mientras la pestaña está abierta; nunca en el código.

/** Hardware que reporta el backend (para dejar constancia de que Ollama corre en esta máquina). */
export interface HardwareLlm {
  cpu: string
  ram_gb: number
  gpu: string | null
}

export type NombreProveedor = 'ollama' | 'localia'

/** Un proveedor de LLM: Ollama en esta máquina (principal) o "Local IA", el servidor del profesor (solo responde en la red de la Ibero). */
export interface InfoProveedor {
  proveedor: string
  modelo: string | null
  url: string
  configurado: boolean
  disponible: boolean
  version: string | null
  hardware: { cpu: string; ram_gb: number | null; gpu: string | null } | null
  ultima_latencia_ms: number | null
}

/** Estado del LLM tal como lo reporta GET /api/salud (público): las claves planas describen al proveedor activo. */
export interface SaludLlm {
  modelo: string | null
  url: string
  configurado: boolean
  disponible: boolean
  version_ollama: string | null
  hardware: HardwareLlm
  ultima_latencia_ms: number | null
  proveedor: NombreProveedor
  proveedores: Record<NombreProveedor, InfoProveedor | null>
}

export interface Salud {
  estado: string
  backend: string
  activo: string
  intervalo: string
  modelo: {
    version: string
    nombre: string
    entradas: number
    variables: string[]
    RMSE_VA: number
    RMSE_cero_VA: number
    RMSE_TE: number | null
    RMSE_cero_TE: number | null
    entrenado_hasta: string
    sha256_datos: string
    seleccion: string
  }
  llm: SaludLlm
  agente: { modo: Modo; ciclos: number; ordenes: number; errores: number; eventos: number }
  paper: {
    capital_inicial: number
    costo: number
    exposicion_max: number
    perdida_diaria_max: number
    max_antiguedad_h: number
    filtro_sma20: boolean
    umbral: number
    ordenes_reales: string
    /** Fracciones (0.0005, 0.05, 0.10); el backend viejo no las manda. */
    deslizamiento?: number
    stop_loss?: number
    take_profit?: number
  }
  hora_utc: string
}

export interface Pronostico {
  activo: string
  fecha_vela: string
  cierre: number
  apertura: number
  maximo: number
  minimo: number
  volumen: number
  vela_cerrada_utc: string
  estimado: number
  'estimado_%': number
  senal_regla: 'comprar' | 'efectivo'
  umbral: number
  filtro_sma20_ok: boolean
  variables: Record<string, number>
  modelo: { version: string; nombre: string }
  latencia_ms: number
}

export type Modo = 'detenido' | 'activo' | 'pausado'
export type Accion = 'comprar' | 'mantener' | 'vender'

export interface Cuenta {
  efectivo: number
  unidades: number
  costos_acum: number
  compra_base: number
  operaciones_cerradas: number
  operaciones_ganadoras: number
  patrimonio: number
  exposicion: number
  precio_valoracion: number | null
  'rendimiento_neto_%': number
  capital_inicial: number
  'win_rate_%': number | null
  /** Plan de la posición abierta, fijado al comprar; null sin posición (ausentes en el backend viejo). */
  precio_entrada?: number | null
  stop_loss_precio?: number | null
  take_profit_precio?: number | null
}

export interface Ciclo {
  fecha_vela: string
  cierre: number
  vela_cerrada_utc: string
  estimado: number
  variables: Record<string, number>
  propuesta: Accion
  fuente: string
  justificacion: string
  accion: Accion
  motivo: string
  bloqueos: string[]
  precio_ejecucion: number | null
  cantidad: number | null
  costo: number | null
  efectivo: number
  unidades: number
  patrimonio: number
  latencia_ms: number
  modelo: string
  llm: string | null
  llm_ms: number | null
  respuesta_llm: string | null
  creado_utc?: string
}

export interface Orden {
  lado: 'comprar' | 'vender'
  precio: number
  cantidad: number
  monto: number
  costo: number
  efectivo_despues?: number
  unidades_despues?: number
  ganancia_operacion: number | null
  fecha_vela?: string
  origen?: string
  creado_utc?: string
  /** Cierre de la vela antes del deslizamiento; el precio ejecutado es `precio`. */
  precio_mercado?: number | null
  /** Solo en compras: salidas fijadas antes de entrar. */
  stop_loss_precio?: number | null
  take_profit_precio?: number | null
}

export interface Estado {
  modo: Modo
  cuenta: Cuenta
  ultimo_ciclo: Ciclo | null
  conteos: { ciclos: number; ordenes: number; errores: number; eventos: number }
  limites: {
    exposicion_max: number
    perdida_diaria_max: number
    max_antiguedad_h: number
    filtro_sma20: boolean
    umbral: number
    costo: number
    nominal_minimo: number
    deslizamiento?: number
    stop_loss?: number
    take_profit?: number
  }
  revision_s: number
}

export interface ResultadoCiclo {
  omitido?: boolean
  duplicado?: boolean
  motivo?: string
  modo?: Modo
  ciclo?: Ciclo
  orden?: Orden | null
}

export interface Bitacora {
  ciclos: Ciclo[]
  ordenes: Orden[]
  errores: { creado_utc: string; fecha_vela: string | null; tipo: string; detalle: string }[]
  eventos: { creado_utc: string; tipo: string; detalle: string }[]
}

/** GET /api/llm (privado): lo mismo que salud.llm más los modelos instalados y, si se pidió, una propuesta de prueba (null con probar=false). */
export type InfoLlm = Salud['llm'] & {
  modelos_instalados: string[]
  prueba: { proveedor?: string; modelo?: string; accion?: Accion; justificacion?: string; latencia_ms?: number; error?: string } | null
}

export type ClaveEstrategia = 'sin_llm' | 'con_llm' | 'comprar_y_mantener'

export interface PuntoCurva {
  fecha: string
  patrimonio: number
}

/** Una estrategia de backend/comparar.py (JSON de backend/datos/comparacion.json). */
export interface Estrategia {
  clave: ClaveEstrategia
  etiqueta: string
  'rendimiento_neto_%': number
  patrimonio_final: number
  operaciones: number
  'win_rate_%': number | null
  'max_drawdown_%': number
  latencia_media_ms: number
  ciclos: number
  propuestas: Record<Accion, number>
  rechazadas: number
  rechazos_por_motivo: Record<string, number>
  curva: PuntoCurva[]
  respaldos?: number
  'coincide_con_regla_%'?: number
  /** Comisiones + deslizamiento pagados y salidas por riesgo (JSON nuevos; los viejos no los traen). */
  costos_totales?: number
  salidas_stop_loss?: number
  salidas_take_profit?: number
}

/** Parámetros del Paper con los que se corrió la comparación (fracciones), si el JSON los trae. */
export interface ParametrosComparacion {
  costo?: number
  deslizamiento?: number
  stop_loss?: number
  take_profit?: number
  exposicion_max?: number
  umbral?: number
  filtro_sma20?: boolean
}

export interface Comparacion {
  generado_utc: string
  ventana: { desde: string; hasta: string; dias: number; fuente: string }
  capital_inicial: number
  costo: number
  /** Proveedor con el que se corrió la estrategia con LLM; version_ollama y ram_gb pueden venir null (Local IA no reporta versión ni hardware). */
  llm: { proveedor: string; modelo: string; version_ollama: string | null; hardware: { cpu: string; ram_gb: number | null; gpu: string | null } } | null
  estrategias: Estrategia[]
  lectura: string
  con_llm_omitida?: string
  parametros?: ParametrosComparacion
}

export class ErrorApi extends Error {
  status: number
  constructor(status: number, mensaje: string) {
    super(mensaje)
    this.status = status
  }
}

const BASE = '/api'

/** La clave puede llegar una sola vez en el fragmento de la URL (#clave=…), que nunca viaja al servidor:
 *  así arrancar.bat abre el panel ya autenticado en la misma máquina. Se guarda y se borra de la barra. */
export function claveInicial(): string {
  const m = location.hash.match(/clave=([^&]+)/)
  if (m && m[1]) {
    const clave = decodeURIComponent(m[1])
    guardarClave(clave)
    history.replaceState(null, '', location.pathname)
    return clave
  }
  try {
    return sessionStorage.getItem('clave') ?? ''
  } catch {
    return ''
  }
}

export function guardarClave(clave: string) {
  try {
    sessionStorage.setItem('clave', clave)
  } catch {
    /* sin sessionStorage: la clave solo vive en memoria */
  }
}

export function olvidarClave() {
  try {
    sessionStorage.removeItem('clave')
  } catch {
    /* nada */
  }
}

async function pedir<T>(ruta: string, clave?: string, metodo: 'GET' | 'POST' = 'GET'): Promise<T> {
  const cabeceras: Record<string, string> = { Accept: 'application/json' }
  if (clave) cabeceras['X-API-Key'] = clave
  let r: Response
  try {
    r = await fetch(BASE + ruta, { method: metodo, headers: cabeceras })
  } catch {
    throw new ErrorApi(0, 'No hay conexión con el backend. Arranca arrancar.bat o uvicorn en el puerto 8765.')
  }
  const cuerpo = await r.json().catch(() => ({}))
  if (!r.ok) {
    // FastAPI manda detail como texto; en un 422 de validación es una lista de objetos, que se serializa para no perder el motivo.
    const detalle: unknown = cuerpo.detail
    throw new ErrorApi(r.status, detalle == null ? r.statusText : typeof detalle === 'string' ? detalle : JSON.stringify(detalle))
  }
  return cuerpo as T
}

export const api = {
  salud: () => pedir<Salud>('/salud'),
  pronostico: (clave: string) => pedir<Pronostico>('/pronostico', clave),
  estado: (clave: string) => pedir<Estado>('/estado', clave),
  bitacora: (clave: string, n = 40) => pedir<Bitacora>(`/bitacora?n=${n}`, clave),
  ciclo: (clave: string, forzar = false) => pedir<ResultadoCiclo>(`/ciclo?forzar=${forzar}`, clave, 'POST'),
  iniciar: (clave: string) => pedir<Estado>('/agente/iniciar', clave, 'POST'),
  pausar: (clave: string) => pedir<Estado>('/agente/pausar', clave, 'POST'),
  detener: (clave: string) => pedir<Estado>('/agente/detener', clave, 'POST'),
  llm: (clave: string, probar = false, proveedor?: NombreProveedor) => pedir<InfoLlm>(`/llm?probar=${probar}${proveedor ? `&proveedor=${proveedor}` : ''}`, clave),
  /** Cambia el proveedor activo sin reiniciar el backend; devuelve el bloque llm de /api/salud ya actualizado. */
  llmProveedor: (clave: string, nombre: NombreProveedor) => pedir<Salud['llm']>(`/llm/proveedor?nombre=${nombre}`, clave, 'POST'),
  /** 404 = todavía no se corre backend/comparar.py (el panel lo muestra como aviso, no como error). */
  comparacion: (clave: string) => pedir<Comparacion>('/comparacion', clave),
  liquidar: (clave: string) => pedir<Estado & { liquidado: boolean; motivo?: string; orden?: Orden }>('/agente/liquidar', clave, 'POST'),
}
