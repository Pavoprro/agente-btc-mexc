// Movimiento del panel: revelado al entrar en vista, conteo de números y texto que se escribe. Todo respeta prefers-reduced-motion.

import { useEffect, useRef, useState } from 'react'

export const reduceMovimiento = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Devuelve ref y si el elemento ya entró en la vista (una sola vez). */
export function useVisto<T extends HTMLElement>(margen = '0px 0px -8% 0px') {
  const ref = useRef<T | null>(null)
  const [visto, setVisto] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el || visto) return
    if (!('IntersectionObserver' in window)) {
      setVisto(true)
      return
    }
    const obs = new IntersectionObserver(
      (entradas) => {
        if (entradas.some((e) => e.isIntersecting)) {
          setVisto(true)
          obs.disconnect()
        }
      },
      { rootMargin: margen, threshold: 0.08 },
    )
    obs.observe(el)
    return () => obs.disconnect()
  }, [visto, margen])
  return { ref, visto }
}

/** Número que cuenta de 0 al valor la primera vez (600 ms, rAF) y después salta directo; con reduced-motion no anima. */
export function useConteo(valor: number, duracion = 600): number {
  const [mostrado, setMostrado] = useState(reduceMovimiento() ? valor : 0)
  const primera = useRef(true)
  useEffect(() => {
    if (!primera.current || reduceMovimiento()) {
      setMostrado(valor)
      return
    }
    primera.current = false
    const inicio = performance.now()
    let id = 0
    const paso = (t: number) => {
      const p = Math.min(1, (t - inicio) / duracion)
      const e = 1 - Math.pow(1 - p, 3) // ease-out cúbico
      setMostrado(valor * e)
      if (p < 1) id = requestAnimationFrame(paso)
    }
    id = requestAnimationFrame(paso)
    return () => cancelAnimationFrame(id)
  }, [valor, duracion])
  return mostrado
}

/** Texto que se escribe letra por letra; `listo` lo muestra completo (clic encima, reduced-motion o texto nuevo ya escrito). */
export function useEscritura(texto: string, activo: boolean, msPorCaracter = 16) {
  const [n, setN] = useState(0)
  const [completo, setCompleto] = useState(false)
  useEffect(() => {
    setN(0)
    setCompleto(false)
  }, [texto])
  useEffect(() => {
    if (!activo || completo) return
    if (reduceMovimiento()) {
      setN(texto.length)
      setCompleto(true)
      return
    }
    if (n >= texto.length) {
      setCompleto(true)
      return
    }
    const id = window.setTimeout(() => setN((k) => Math.min(texto.length, k + 1 + (texto[k] === ' ' ? 1 : 0))), msPorCaracter)
    return () => clearTimeout(id)
  }, [activo, completo, n, texto, msPorCaracter])
  return { visible: texto.slice(0, n), completo, terminar: () => { setN(texto.length); setCompleto(true) } }
}

/** Marca de color breve cuando cambia un valor (sube: verde, baja: coral), sin mover el layout. */
export function useCambio(valor: number): 'sube' | 'baja' | '' {
  const previo = useRef(valor)
  const [marca, setMarca] = useState<'sube' | 'baja' | ''>('')
  useEffect(() => {
    if (previo.current === valor) return
    setMarca(valor > previo.current ? 'sube' : 'baja')
    previo.current = valor
    const id = window.setTimeout(() => setMarca(''), 900)
    return () => clearTimeout(id)
  }, [valor])
  return marca
}
