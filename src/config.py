"""Parametros de negocio de LogiAndes. Cada bloque cita su fuente (documento y seccion)."""

def hm(h, m=0):
    """Hora del dia -> minutos desde medianoche (para comparar ventanas facilmente)."""
    return h * 60 + m

# --- Flota (Politica de Despacho, secc. 3) ---
FLOTA = {
    "LA-01": {"tipo": "mediano", "capacidad": 200, "placa": "PBA-1234"},
    "LA-02": {"tipo": "mediano", "capacidad": 200, "placa": "PBC-5671"},
    "LA-03": {"tipo": "liviano", "capacidad": 120, "placa": "PBD-9088"},
}
PLANTA = "Quito Sur"  # Politica secc. 2

# --- Zonas (Reglamento secc. 3). Lo que no esta aqui es Zona C. ---
ZONA_A = {"Central", "San Roque", "San Francisco", "Santa Clara", "Arenas"}
ZONA_B = {"Iñaquito", "La Floresta", "América", "Vicentina"}

def zona_de(nombre_mercado):
    if nombre_mercado in ZONA_A:
        return "A"
    if nombre_mercado in ZONA_B:
        return "B"
    return "C"

# --- Ventanas de descarga (Reglamento secc. 4) ---
ZONA_A_DESCARGA = [(hm(5), hm(9)), (hm(20), hm(22))]
ZONA_A_LIVIANO_TARDE = (hm(14), hm(16))   # solo livianos, hasta 40 cajas
ZONA_A_LIVIANO_MAX_CAJAS = 40
ZONA_B_PROHIBIDO_DESCARGAR = [(hm(7), hm(9)), (hm(17), hm(19))]  # horas pico

# --- Pico y placa de carga (Reglamento secc. 5): zonas A y B, lunes a viernes ---
PICO_PLACA_HORAS = [(hm(6), hm(9, 30)), (hm(16), hm(20))]
PICO_PLACA_DIGITOS = {0: {1, 2}, 1: {3, 4}, 2: {5, 6}, 3: {7, 8}, 4: {9, 0}}  # weekday(): lunes = 0

# --- Velocidades de planificacion en km/h (Reglamento secc. 6) ---
VELOCIDAD = {"A": 12, "B": 20, "B_PICO": 12, "C": 35, "AUTOPISTA": 50}

# --- Tiempos (Politica secc. 5, 6 y 8) ---
DESCARGA_FIJA_MIN = 15
DESCARGA_MIN_POR_10_CAJAS = 1
MAX_VIAJE_MIN = 4 * 60       # cadena de frio
MAX_JORNADA_MIN = 8 * 60

# --- Costos (Politica secc. 7) ---
COSTO_KM = 0.85
COSTO_HORA_CONDUCTOR = 6.50
COSTO_FIJO_VIAJE = 12.00

# --- Multas (Reglamento secc. 8), para advertencias ---
MULTA_DESCARGA_FUERA_HORARIO_A = 230
MULTA_PLACA_RESTRINGIDA = 115
MULTA_DOBLE_FILA_B = 60

def minutos_descarga(cajas):
    return DESCARGA_FIJA_MIN + DESCARGA_MIN_POR_10_CAJAS * cajas / 10