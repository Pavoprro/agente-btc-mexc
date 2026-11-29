"""API privada: toda ruta que decida, muestre estado o cambie configuración exige la cabecera X-API-Key.
La clave vive en el servidor (.env); la UI la pide al usuario al abrir, nunca va en el código ni en variables VITE.
Cada rechazo (401) queda en la tabla eventos como "acceso_rechazado" (escenario "clave incorrecta" del §15), sin registrar
la clave recibida ni parte de ella."""
import secrets

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from .config import Config, config

cabecera = APIKeyHeader(name="X-API-Key", auto_error=False)


def _rechazar(request: Request, detalle: str) -> HTTPException:
    registro = getattr(request.app.state, "registro", None)
    if registro is not None:
        try:
            registro.evento("acceso_rechazado", f"clave ausente o incorrecta en {request.url.path}")
        except Exception:
            pass                                               # registrar nunca debe impedir el 401
    return HTTPException(status_code=401, detail=detalle)


def exigir_clave(request: Request, clave: str | None = Security(cabecera)) -> None:
    cfg: Config = getattr(request.app.state, "cfg", None) or config()   # la config de ESTA app (crear_app la deja en app.state); si no, la global
    if not clave:
        raise _rechazar(request, "falta la cabecera X-API-Key")
    if not secrets.compare_digest(clave.encode(), cfg.api_key.encode()):
        raise _rechazar(request, "clave incorrecta")
