# frontend · React + TypeScript + Vite

Panel del agente. En desarrollo, `/api/*` se reenvía al backend (`vite.config.ts`), así que primero arranca el backend en el puerto 8765.
Compilado (`dist/`), lo sirve el propio backend en http://localhost:8765 (eso hace `arrancar.bat`).

```bash
npm install
npm run dev        # http://localhost:5173
npm run build      # revisa tipos (tsc -b) y genera dist/
```

Qué muestra: última vela cerrada y pronóstico (dos cifras grandes), la ficha del agente (modo, patrimonio, efectivo, posición, operaciones,
último ciclo con propuesta → acción de riesgo → motivo, más la **fuente** de la propuesta como chip —regla / LLM Ollama llama3.2:3b /
regla (respaldo)—, la **justificación** completa y los ms que tomó el LLM) con los botones **Iniciar / Pausar / Detener / Correr un ciclo
ahora / Liquidar posición**, la tira SVG de los 20 rendimientos que ve el modelo más el estimado de mañana (`src/components/TiraDias.tsx`,
sin librerías), la bitácora (una línea por vela procesada, de la base SQLite del backend; cada fila tiene **ver justificación**, que
despliega la justificación, la respuesta cruda del LLM y los bloqueos de riesgo), el bloque **Errores controlados** (los nueve escenarios
del §15 con punto verde/gris y el conteo observado en la bitácora cargada: `src/components/ErroresControlados.tsx`; el *evento duplicado*
se cuenta en la sesión del panel cuando *Correr un ciclo ahora* responde `duplicado`), la sección **Comparación de estrategias**
(`GET /api/comparacion`: tabla de sin LLM / con LLM / comprar y mantener con rendimiento neto, patrimonio final, operaciones, win rate,
drawdown máximo, latencia media, rechazadas, respaldos y coincidencia con la regla; curvas de patrimonio en SVG a mano
`src/components/CurvasComparacion.tsx` y el párrafo de lectura; si el JSON no existe avisa que falta correr `python backend/comparar.py`)
y las fichas del modelo, de Paper y riesgo y del **LLM** (`src/components/FichaLlm.tsx`: los dos proveedores, Ollama local y Local IA
—el servidor del profesor, solo en la red de la Ibero—, cada uno con punto verde/rojo, modelo, url, versión y latencia; pestañas para
elegir el activo sin reiniciar (`POST /api/llm/proveedor`); hardware; y el botón **Probar el LLM ahora**, que pide una propuesta de prueba
con `GET /api/llm?probar=true` y muestra acción, justificación y latencia o el error). Si el backend no tiene LLM configurado la ficha lo
dice y el agente decide solo con la regla. Mientras hay sesión, el estado y la bitácora se refrescan solos cada minuto; la comparación se
carga al entrar y con su botón **Actualizar**. En ancho de celular las tablas se desplazan en horizontal sin romper la página.

La clave de la API se escribe en la propia pantalla y se guarda solo en `sessionStorage` de esa pestaña. No hay secretos en el código ni en
variables `VITE_*`. Los límites de riesgo se muestran, no se editan: viven en `backend/.env`.
