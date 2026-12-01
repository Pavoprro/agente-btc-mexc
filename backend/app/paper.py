"""Motor Paper: simulador propio con saldo, posición, costo, deslizamiento y precisión del par. Es el ÚNICO sitio donde se "ejecuta" algo,
y solo mueve números en memoria (el registro los guarda en SQLite). No existe ninguna ruta hacia MEXC desde aquí.

Convenciones (§15): 50,000 USDT iniciales, costo 0.10 % por operación (taker de MEXC spot), deslizamiento 0.05 % en contra,
sin apalancamiento ni ventas en corto. Se ejecuta al cierre de la vela diaria, como en el backtest (no hay intrabarra):
comprar paga cierre × (1 + deslizamiento) y vender recibe cierre × (1 − deslizamiento), ambos redondeados a la precisión del precio.
Cada compra deja fijados su precio de entrada y sus niveles de stop loss y take profit (los aplica riesgo.py, no este módulo).
Precisión del par BTCUSDT en MEXC spot: cantidad con 6 decimales (se redondea hacia ABAJO, nunca se compra de más),
precio con 2 decimales, nominal mínimo 1 USDT. Si el efectivo no alcanza para el nominal mínimo, la orden se rechaza
con ErrorPaper("saldo insuficiente")."""
import math
from dataclasses import asdict, dataclass


class ErrorPaper(Exception):
    """La orden no se puede ejecutar en el simulador (saldo insuficiente, sin posición, precio inválido…)."""


@dataclass
class Cuenta:
    efectivo: float
    unidades: float = 0.0
    costos_acum: float = 0.0
    compra_base: float = 0.0        # efectivo que se invirtió en la posición abierta (para la ganancia por operación)
    operaciones_cerradas: int = 0
    operaciones_ganadoras: int = 0
    precio_entrada: float = 0.0     # precio ejecutado de la posición abierta (0.0 sin posición); de aquí salen el stop loss y el take profit


@dataclass(frozen=True)
class Orden:
    lado: str                       # "comprar" | "vender"
    precio: float                   # precio ejecutado (cierre con el deslizamiento en contra)
    cantidad: float
    monto: float                    # cantidad × precio
    costo: float
    efectivo_despues: float
    unidades_despues: float
    ganancia_operacion: float | None = None   # solo en ventas: efectivo tras vender − efectivo invertido
    precio_mercado: float | None = None       # el cierre de la vela (antes del deslizamiento)
    stop_loss_precio: float | None = None     # solo en compras: entrada × (1 − stop_loss); None si el Paper no tiene stop loss
    take_profit_precio: float | None = None   # solo en compras: entrada × (1 + take_profit); None si el Paper no tiene take profit


class Paper:
    def __init__(self, capital_inicial: float, costo: float = 0.0, precision_cantidad: int = 6, precision_precio: int = 2,
                 nominal_minimo: float = 1.0, cuenta: Cuenta | None = None, deslizamiento: float = 0.0,
                 stop_loss: float | None = None, take_profit: float | None = None):
        if capital_inicial <= 0 or not 0 <= costo < 1 or not 0 <= deslizamiento < 1:
            raise ValueError("capital, costo o deslizamiento inválidos")
        if (stop_loss is not None and not 0 < stop_loss < 1) or (take_profit is not None and take_profit <= 0):
            raise ValueError("stop loss o take profit inválidos")
        self.capital_inicial, self.costo, self.deslizamiento = float(capital_inicial), float(costo), float(deslizamiento)
        self.stop_loss, self.take_profit = stop_loss, take_profit
        self.precision_cantidad, self.precision_precio, self.nominal_minimo = precision_cantidad, precision_precio, nominal_minimo
        self.cuenta = cuenta or Cuenta(efectivo=float(capital_inicial))

    # ---- lectura ----
    def patrimonio(self, precio: float) -> float:
        return self.cuenta.efectivo + self.cuenta.unidades * precio

    @property
    def invertido(self) -> bool:
        return self.cuenta.unidades > 0

    def exposicion(self, precio: float) -> float:
        p = self.patrimonio(precio)
        return (self.cuenta.unidades * precio / p) if p > 0 else 0.0

    def _niveles(self, entrada: float) -> tuple[float | None, float | None]:
        sl = round(entrada * (1 - self.stop_loss), self.precision_precio) if self.stop_loss is not None else None
        tp = round(entrada * (1 + self.take_profit), self.precision_precio) if self.take_profit is not None else None
        return sl, tp

    def niveles(self) -> dict:
        """Precio de entrada y niveles de salida de la posición abierta (todos None sin posición)."""
        if not self.invertido or not self.cuenta.precio_entrada:
            return {"precio_entrada": None, "stop_loss_precio": None, "take_profit_precio": None}
        sl, tp = self._niveles(self.cuenta.precio_entrada)
        return {"precio_entrada": self.cuenta.precio_entrada, "stop_loss_precio": sl, "take_profit_precio": tp}

    def resumen(self, precio: float) -> dict:
        c = self.cuenta
        return {**asdict(c), "patrimonio": self.patrimonio(precio), "exposicion": self.exposicion(precio), "precio_valoracion": precio,
                "rendimiento_neto_%": 100 * (self.patrimonio(precio) / self.capital_inicial - 1), "capital_inicial": self.capital_inicial,
                "win_rate_%": (100 * c.operaciones_ganadoras / c.operaciones_cerradas) if c.operaciones_cerradas else None, **self.niveles()}

    # ---- ejecución (solo en memoria) ----
    def _precio(self, precio: float) -> float:
        if not (isinstance(precio, (int, float)) and math.isfinite(precio) and precio > 0):
            raise ErrorPaper(f"precio inválido: {precio!r}")
        return round(float(precio), self.precision_precio)

    def comprar(self, precio: float, fraccion: float = 1.0) -> Orden:
        """Compra con `fraccion` del efectivo (0 < fraccion ≤ 1) al cierre `precio` más el deslizamiento, descontando el costo antes
        de calcular las unidades. Fija el precio de entrada y, con él, el stop loss y el take profit."""
        mercado = self._precio(precio)
        precio = round(mercado * (1 + self.deslizamiento), self.precision_precio)       # se paga más caro que el cierre
        if not 0 < fraccion <= 1:
            raise ErrorPaper(f"fracción inválida: {fraccion}")
        if self.invertido:
            raise ErrorPaper("ya hay posición abierta: no se compra de más (sin apalancamiento)")
        disponible = self.cuenta.efectivo * fraccion
        bruto = disponible / (1 + self.costo)                       # monto que se puede negociar pagando el costo con el mismo efectivo
        cantidad = math.floor(bruto / precio * 10 ** self.precision_cantidad) / 10 ** self.precision_cantidad
        monto = cantidad * precio
        if cantidad <= 0 or monto < self.nominal_minimo:
            raise ErrorPaper(f"saldo insuficiente: con {disponible:,.2f} USDT no se cubre el nominal mínimo de {self.nominal_minimo} USDT a {precio:,.2f}")
        costo = monto * self.costo
        if monto + costo > self.cuenta.efectivo + 1e-9:
            raise ErrorPaper("la orden excede el efectivo disponible")
        c = self.cuenta
        c.compra_base, c.precio_entrada = monto + costo, precio
        c.efectivo, c.unidades, c.costos_acum = c.efectivo - monto - costo, cantidad, c.costos_acum + costo
        sl, tp = self._niveles(precio)
        return Orden("comprar", precio, cantidad, monto, costo, c.efectivo, c.unidades, precio_mercado=mercado, stop_loss_precio=sl, take_profit_precio=tp)

    def vender(self, precio: float) -> Orden:
        """Vende toda la posición al cierre `precio` menos el deslizamiento. Sin posición no hay nada que vender (ni cortos)."""
        mercado = self._precio(precio)
        precio = round(mercado * (1 - self.deslizamiento), self.precision_precio)       # se recibe menos que el cierre
        if not self.invertido:
            raise ErrorPaper("no hay posición que vender (no se permiten ventas en corto)")
        c = self.cuenta
        cantidad, monto = c.unidades, c.unidades * precio
        costo = monto * self.costo
        neto = monto - costo
        ganancia = neto - c.compra_base
        c.efectivo, c.unidades, c.costos_acum, c.compra_base, c.precio_entrada = c.efectivo + neto, 0.0, c.costos_acum + costo, 0.0, 0.0
        c.operaciones_cerradas += 1
        c.operaciones_ganadoras += int(ganancia > 0)
        return Orden("vender", precio, cantidad, monto, costo, c.efectivo, c.unidades, ganancia, precio_mercado=mercado)
