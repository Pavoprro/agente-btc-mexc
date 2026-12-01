"""LLM que propone la acción (§15 paso 3, escalón 3). Dos proveedores, intercambiables sin reiniciar:
  - Ollama local (principal): http://127.0.0.1:11434, /api/chat con `format` = esquema JSON cerrado.
  - "Local IA" (servidor del profesor, solo en la red de la Ibero): gateway HTTPS compatible con OpenAI en https://192.168.4.59:8443,
    /v1/chat/completions con response_format json_object, Bearer con la clave individual y la CA pública del kit (certs/localia-root-ca.crt).
Los dos reciben el mismo contexto resumido (cierre, estimado del modelo de regresión, umbral, señal de la regla, dist_sma20, vol20 y cuenta) y
deben responder SOLO un JSON con accion / simbolo / fecha_vela / justificacion. El backend lo valida con pydantic en ciclo.py; si el proveedor
no responde, el JSON es inválido o tarda demasiado, el ciclo cae a la regla del Avance 5 ("regla (respaldo)") y el fallo queda en la tabla errores.
Se registra proveedor, modelo, versión, hardware y tiempo de respuesta. El LLM NUNCA ve claves ni límites de riesgo ni las 22 variables crudas."""
import ctypes
import json
import os
import platform
import subprocess
import time
from functools import lru_cache

import httpx

from .config import Config

ESQUEMA_PROPUESTA = {  # lo que Ollama usa como `format`: el modelo solo puede responder este objeto
    "type": "object",
    "properties": {"accion": {"type": "string", "enum": ["comprar", "mantener", "vender"]}, "simbolo": {"type": "string"},
                   "fecha_vela": {"type": "string"}, "justificacion": {"type": "string"}},
    "required": ["accion", "simbolo", "fecha_vela", "justificacion"],
}

SISTEMA = (
    "Eres el módulo de decisión de un agente de inversión en modo Paper (simulado) sobre BTC/USDT en MEXC. Recibirás la última vela "
    "cerrada, el rendimiento estimado por un modelo de regresión para mañana, el umbral de la regla, la señal de la regla, la distancia "
    "del cierre a su SMA20, la volatilidad diaria de 20 días, el estado de la cuenta y, si hay posición, su precio de entrada con los niveles "
    "de stop loss y take profit (los aplica el control de riesgo del agente, no tú). Responde SOLO un JSON con exactamente estas claves: "
    '"accion" ("comprar", "mantener" o "vender"), "simbolo" y "fecha_vela" (cópialos tal cual del contexto), "justificacion" (1 o 2 frases, '
    "máximo 200 caracteres, en español, citando las cifras que usaste). Reglas: no puedes comprar si ya estás invertido ni vender si no "
    'tienes posición (en esos casos responde "mantener"); no inventes precios ni cifras; no tienes acceso a límites de riesgo ni a claves '
    "y no puedes cambiarlos: los controles de riesgo del agente revisan tu propuesta después."
)
PERMITIDAS = ("accion", "simbolo", "fecha_vela", "justificacion")


class ErrorLlm(Exception):
    """El proveedor no respondió, respondió con error, rechazó la clave o el modelo no está instalado.
    NO hereda de ValueError: en el ciclo cuenta como tipo "llm" (no "propuesta_invalida")."""


@lru_cache
def hardware() -> dict:
    """CPU, RAM y GPU de esta máquina (donde corre Ollama). Nunca lanza excepción: lo que no se pueda leer queda vacío/None.
    Se calcula una vez por proceso (nvidia-smi tarda)."""
    cpu = ""
    try:
        cpu = platform.processor() or ""
        if platform.system() == "Windows":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                cpu = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip() or cpu
        elif platform.system() == "Linux":
            with open("/proc/cpuinfo", encoding="utf-8", errors="ignore") as f:
                for linea in f:
                    if linea.lower().startswith("model name"):
                        cpu = linea.split(":", 1)[1].strip()
                        break
    except Exception:
        pass
    ram_gb = 0.0
    try:
        import psutil  # opcional; no está en requirements
        ram_gb = psutil.virtual_memory().total / 1024 ** 3
    except Exception:
        try:
            if platform.system() == "Windows":
                class _Mem(ctypes.Structure):
                    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
                m = _Mem(); m.dwLength = ctypes.sizeof(_Mem)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                    ram_gb = m.ullTotalPhys / 1024 ** 3
            else:
                ram_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
        except Exception:
            pass
    gpu = None
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True, timeout=3)
        if r.returncode == 0 and r.stdout.strip():
            nombre, _, mem = r.stdout.strip().splitlines()[0].partition(",")
            gpu = f"{nombre.strip()} ({mem.strip()})" if mem.strip() else nombre.strip()
    except Exception:
        pass
    return {"cpu": cpu, "ram_gb": round(ram_gb, 1), "gpu": gpu}


def mensaje_usuario(contexto: dict) -> dict:
    """Resumen compacto que ve el modelo: sin variables crudas, sin límites de riesgo, sin claves."""
    return {"activo": contexto["activo"], "fecha_vela": contexto["fecha_vela"], "cierre": contexto["cierre"],
            "estimado_%": round(100 * contexto["estimado"], 3), "umbral_%": round(100 * contexto["umbral"], 3),
            "senal_regla": contexto.get("senal_regla", "comprar" if contexto["estimado"] > contexto["umbral"] else "efectivo"),
            "dist_sma20_%": round(100 * contexto["dist_sma20"], 3) if contexto.get("dist_sma20") is not None else None,
            "vol20_%": round(100 * contexto["vol20"], 3) if contexto.get("vol20") is not None else None,
            "invertido": contexto["invertido"], "unidades": contexto["unidades"], "efectivo": round(contexto["efectivo"], 2),
            "patrimonio": round(contexto["patrimonio"], 2) if contexto.get("patrimonio") is not None else None,
            "niveles": contexto.get("niveles")}


def mensajes(contexto: dict) -> list[dict]:
    return [{"role": "system", "content": SISTEMA},
            {"role": "user", "content": json.dumps(mensaje_usuario(contexto), ensure_ascii=False, separators=(",", ":"))}]


def parsear_propuesta(contenido: str) -> dict:
    """Texto del modelo → dict con solo las claves del esquema. Quita vallas ```json si vienen. ValueError si no es un objeto JSON."""
    texto = contenido.strip()
    if texto.startswith("```"):
        texto = texto.split("\n", 1)[1] if "\n" in texto else texto[3:]
        texto = texto.rsplit("```", 1)[0]
        texto = texto.strip()
    try:
        datos = json.loads(texto)
    except ValueError as e:
        raise ValueError(f"JSON inválido: {e}; texto: {contenido[:300]!r}")
    if not isinstance(datos, dict):
        raise ValueError(f"JSON inválido: se esperaba un objeto y llegó {type(datos).__name__}")
    datos = {k: v for k, v in datos.items() if k in PERMITIDAS}
    if isinstance(datos.get("justificacion"), str) and len(datos["justificacion"]) > 400:   # texto libre: se recorta, no se rechaza
        datos["justificacion"] = datos["justificacion"][:399] + "…"                        # (la acción sí se valida tal cual)
    return datos


class ProponenteBase:
    """Lo común a los dos proveedores: callable(contexto) -> Propuesta, latencia medida, caché de disponibilidad (60 s), info()."""
    nombre = ""           # "ollama" | "localia"
    etiqueta = ""         # para mensajes

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.ultima_latencia_ms: float | None = None
        self._version: str | None = None
        self._disponible: tuple[float, bool] | None = None          # (instante, resultado)

    # ---- lo que define cada proveedor ----
    modelo: str = ""
    url: str = ""

    def version(self) -> str | None: ...
    def modelos(self) -> list[str]: ...
    def _pedir(self, contexto: dict) -> httpx.Response: ...
    def _contenido(self, r: httpx.Response) -> str: ...
    def _hardware(self) -> dict | None: ...

    # ---- común ----
    def disponible(self) -> bool:
        ahora = time.monotonic()
        if self._disponible is None or ahora - self._disponible[0] > 60:
            self._disponible = (ahora, self._sondear())
        return self._disponible[1]

    def _sondear(self) -> bool:
        return self.version() is not None

    @property
    def modelo_llm(self) -> str:
        return f"{self.nombre}:{self.modelo}"

    def info(self) -> dict:
        return {"proveedor": self.nombre, "modelo": self.modelo or None, "url": self.url, "configurado": bool(self.modelo), "disponible": self.disponible(),
                "version": self._version, "hardware": self._hardware(), "ultima_latencia_ms": self.ultima_latencia_ms}

    def __call__(self, contexto: dict):
        from .ciclo import Propuesta  # import perezoso: ciclo.py no depende de este módulo
        self.ultima_latencia_ms = None                                  # se mide aunque falle: el respaldo registra cuánto se esperó
        t0 = time.perf_counter()
        try:
            r = self._pedir(contexto)
        except httpx.HTTPError as e:                                    # ConnectError, ReadTimeout… → tipo "llm" en el ciclo
            self.ultima_latencia_ms = round(1000 * (time.perf_counter() - t0), 1)
            raise ErrorLlm(f"{self.etiqueta} sin respuesta en {self.url} ({type(e).__name__}): {e}") from e
        self.ultima_latencia_ms = round(1000 * (time.perf_counter() - t0), 1)
        self._revisar_estado(r)
        contenido = self._contenido(r)
        datos = parsear_propuesta(contenido)                            # ValueError → "propuesta_invalida"
        return Propuesta(**datos, fuente="llm", latencia_ms=self.ultima_latencia_ms, modelo_llm=self.modelo_llm, respuesta_cruda=contenido[:2000])

    def _revisar_estado(self, r: httpx.Response):
        if r.status_code >= 400:
            raise ErrorLlm(f"{self.etiqueta} respondió {r.status_code}: {r.text[:300]}")


class ProponenteOllama(ProponenteBase):
    """Ollama local. El cliente httpx es inyectable para probar sin red (httpx.MockTransport)."""
    nombre, etiqueta = "ollama", "Ollama"

    def __init__(self, cfg: Config, cliente: httpx.Client | None = None):
        super().__init__(cfg)
        self.modelo, self.url = cfg.llm_modelo, cfg.ollama_url.rstrip("/")
        cabeceras = {"Authorization": f"Bearer {cfg.llm_clave}"} if cfg.llm_clave else {}   # solo si hay gateway con clave
        self.cliente = cliente or httpx.Client(headers=cabeceras)
        if cliente is not None and cabeceras:
            self.cliente.headers.update(cabeceras)

    def version(self) -> str | None:
        """GET /api/version en ≤ 2 s; None si Ollama no responde."""
        try:
            r = self.cliente.get(f"{self.url}/api/version", timeout=2.0)
            r.raise_for_status()
            self._version = r.json().get("version")
        except Exception:
            self._version = None
        return self._version

    def modelos(self) -> list[str]:
        """Nombres de los modelos instalados (GET /api/tags); lista vacía si Ollama no responde."""
        try:
            r = self.cliente.get(f"{self.url}/api/tags", timeout=2.0)
            r.raise_for_status()
            return [m.get("name", "") for m in r.json().get("models", [])]
        except Exception:
            return []

    def _hardware(self) -> dict:
        return dict(hardware())

    def _pedir(self, contexto: dict) -> httpx.Response:
        cuerpo = {"model": self.modelo, "stream": False, "format": ESQUEMA_PROPUESTA,
                  "options": {"temperature": self.cfg.llm_temperatura, "num_predict": 400}, "messages": mensajes(contexto)}
        return self.cliente.post(f"{self.url}/api/chat", json=cuerpo, timeout=self.cfg.llm_timeout_s)

    def _revisar_estado(self, r: httpx.Response):
        if r.status_code == 404:
            raise ErrorLlm(f"modelo {self.modelo!r} no instalado en Ollama (404): corre `ollama pull {self.modelo}`")
        super()._revisar_estado(r)

    def _contenido(self, r: httpx.Response) -> str:
        try:
            return r.json()["message"]["content"]
        except (ValueError, KeyError, TypeError) as e:
            raise ErrorLlm(f"respuesta de Ollama sin message.content: {r.text[:300]} ({e})")


class ProponenteLocalIA(ProponenteBase):
    """'Local IA', el gateway del profesor: compatible con OpenAI, HTTPS con CA propia, clave individual en Bearer (solo en la red de la Ibero)."""
    nombre, etiqueta = "localia", "Local IA"

    def __init__(self, cfg: Config, cliente: httpx.Client | None = None):
        super().__init__(cfg)
        self.modelo, self.url = cfg.localia_modelo, cfg.localia_url.rstrip("/")
        cabeceras = {"Authorization": f"Bearer {cfg.localia_clave}"} if cfg.localia_clave else {}
        if cliente is None:
            verify = cfg.localia_cert if cfg.localia_cert and os.path.isfile(cfg.localia_cert) else True   # nunca se desactiva la validación TLS
            cliente = httpx.Client(verify=verify, timeout=cfg.localia_timeout_s, headers=cabeceras)
        else:
            cliente.headers.update(cabeceras)
        self.cliente = cliente

    def version(self) -> str | None:
        """El gateway no publica versión: se usa la cabecera Server de /v1/models si la manda; None si no responde."""
        try:
            r = self.cliente.get(f"{self.url}/v1/models", timeout=3.0)
            r.raise_for_status()
            self._version = r.headers.get("server") or r.headers.get("x-version") or "gateway OpenAI-compatible"
        except Exception:
            self._version = None
        return self._version

    def modelos(self) -> list[str]:
        try:
            r = self.cliente.get(f"{self.url}/v1/models", timeout=3.0)
            r.raise_for_status()
            return [m.get("id", "") for m in r.json().get("data", [])]
        except Exception:
            return []

    def _hardware(self) -> dict:
        return {"cpu": "servidor del profesor", "ram_gb": None, "gpu": None}

    def _pedir(self, contexto: dict) -> httpx.Response:
        cuerpo = {"model": self.modelo, "messages": mensajes(contexto), "max_tokens": 400, "stream": False,
                  "temperature": self.cfg.llm_temperatura, "response_format": {"type": "json_object"}}
        return self.cliente.post(f"{self.url}/v1/chat/completions", json=cuerpo, timeout=self.cfg.localia_timeout_s)

    def _revisar_estado(self, r: httpx.Response):
        avisos = {401: "Local IA rechazó la clave (401): revisa LOCALIA_CLAVE en backend/.env", 429: "Local IA: presupuesto por minuto agotado (429)",
                  503: "Local IA ocupado (503)", 504: "Local IA tardó más de 240 s (504)"}
        if r.status_code in avisos:
            raise ErrorLlm(f"{avisos[r.status_code]}: {r.text[:200]}")
        super()._revisar_estado(r)

    def _contenido(self, r: httpx.Response) -> str:
        try:
            return r.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ErrorLlm(f"respuesta de Local IA sin choices[0].message.content: {r.text[:300]} ({e})")


class SelectorLlm:
    """Varios proveedores y uno activo; se cambia sin reiniciar. Callable(contexto) → delega al activo.
    ollama entra si hay LLM_MODELO; localia solo si hay LOCALIA_CLAVE. Sin ninguno, el agente decide solo con la regla (proponer=None)."""

    def __init__(self, cfg: Config, proponentes: dict[str, ProponenteBase] | None = None):
        self.cfg = cfg
        if proponentes is None:
            proponentes = {}
            if cfg.llm_modelo:
                proponentes["ollama"] = ProponenteOllama(cfg)
            if cfg.localia_clave:
                proponentes["localia"] = ProponenteLocalIA(cfg)
        self.proponentes = proponentes
        self.actual = cfg.llm_proveedor if cfg.llm_proveedor in proponentes else (next(iter(proponentes)) if proponentes else cfg.llm_proveedor)
        self._sonda = ProponenteOllama(cfg)                            # informa de Ollama en /api/salud aunque no haya modelo configurado

    @property
    def activo(self) -> ProponenteBase | None:
        return self.proponentes.get(self.actual)

    @property
    def ultima_latencia_ms(self) -> float | None:
        return self.activo.ultima_latencia_ms if self.activo else None

    def cambiar(self, nombre: str) -> ProponenteBase:
        if nombre not in self.proponentes:
            raise ValueError(f"proveedor desconocido o sin configurar: {nombre!r} (disponibles: {', '.join(self.proponentes) or 'ninguno'})")
        self.actual = nombre
        return self.proponentes[nombre]

    def __call__(self, contexto: dict):
        if self.activo is None:
            raise ErrorLlm("ningún proveedor de LLM configurado")
        return self.activo(contexto)

    def info(self) -> dict:
        """El bloque `llm` de /api/salud: el proveedor activo con las claves del contrato + cada proveedor por separado."""
        provs = {n: (self.proponentes[n].info() if n in self.proponentes else None) for n in ("ollama", "localia")}
        i = provs.get(self.actual) or self._sonda.info()               # sin proveedor configurado: se consulta Ollama igual (configurado=False)
        ollama = provs["ollama"] or (i if i["proveedor"] == "ollama" else self._sonda.info())
        return {"proveedor": self.actual, "modelo": i["modelo"] if self.activo else None, "url": i["url"], "configurado": bool(self.proponentes),
                "disponible": i["disponible"], "version_ollama": ollama["version"], "version": i["version"], "hardware": i["hardware"],
                "ultima_latencia_ms": i["ultima_latencia_ms"], "proveedores": provs}
