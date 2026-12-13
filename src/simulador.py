"""Simula un viaje con un orden de visita ya decidido: tiempos, esperas, costo y violaciones de reglas."""
import config as cfg


def fmt(minutos):
    """Minutos desde medianoche -> 'HH:MM'."""
    return f"{int(minutos // 60):02d}:{int(minutos % 60):02d}"


def _en_alguna(t, ventanas):
    return any(a <= t < b for a, b in ventanas)


def _velocidad(zona_o, zona_d, t):
    """Velocidad del tramo = la mas lenta entre las zonas de origen y destino (criterio conservador)."""
    def v(z):
        if z == "B":
            return cfg.VELOCIDAD["B_PICO"] if _en_alguna(t, cfg.ZONA_B_PROHIBIDO_DESCARGAR) else cfg.VELOCIDAD["B"]
        return cfg.VELOCIDAD[z]
    return min(v(zona_o), v(zona_d))


def _pico_placa(camion, fecha, t0, t1, zonas):
    """True si el camion circula en zona A/B durante el pico y placa de su ultimo digito."""
    digito = int(cfg.FLOTA[camion]["placa"][-1])
    dia = fecha.weekday()                      # lunes = 0
    if dia > 4 or digito not in cfg.PICO_PLACA_DIGITOS[dia]:
        return False
    if not ({"A", "B"} & set(zonas)):
        return False
    return any(t0 < b and t1 > a for a, b in cfg.PICO_PLACA_HORAS)


def _ajustar_descarga(zona, llegada, dur, cajas, tipo):
    """Devuelve (inicio_de_descarga, aviso). Espera si hace falta; aviso si no hay ventana valida."""
    if zona == "A":
        ventanas = list(cfg.ZONA_A_DESCARGA)
        if tipo == "liviano" and cajas <= cfg.ZONA_A_LIVIANO_MAX_CAJAS:
            ventanas.append(cfg.ZONA_A_LIVIANO_TARDE)
        for a, b in sorted(ventanas):
            inicio = max(llegada, a)
            if inicio + dur <= b:              # la descarga completa debe caber en la ventana
                return inicio, None
        return llegada, "no cabe en ninguna ventana de descarga de la Zona A"
    if zona == "B":
        inicio = llegada
        for a, b in sorted(cfg.ZONA_B_PROHIBIDO_DESCARGAR):
            if inicio < b and inicio + dur > a:
                inicio = b                     # espera a que termine la hora pico
        return inicio, None
    return llegada, None


def simular_viaje(orden, cajas, dist_km, camion, fecha, salida_min):
    """orden: mercados en orden de visita (sin la planta). cajas: {mercado: cajas}.
    dist_km(a, b): km por calle entre dos lugares. salida_min: hora de salida en minutos."""
    tipo = cfg.FLOTA[camion]["tipo"]
    ruta = [cfg.PLANTA] + list(orden) + [cfg.PLANTA]
    t, km, paradas, avisos, fin_descarga = salida_min, 0.0, [], [], salida_min

    for o, d in zip(ruta, ruta[1:]):
        zo, zd = cfg.zona_de(o), cfg.zona_de(d)
        dkm = dist_km(o, d)
        dur_tramo = dkm / _velocidad(zo, zd, t) * 60
        if _pico_placa(camion, fecha, t, t + dur_tramo, (zo, zd)):
            avisos.append(f"Pico y placa: {camion} circula {o} -> {d} entre {fmt(t)} y {fmt(t + dur_tramo)}")
        km += dkm
        t += dur_tramo
        if d == cfg.PLANTA:
            break
        dur = cfg.minutos_descarga(cajas[d])
        inicio, aviso = _ajustar_descarga(zd, t, dur, cajas[d], tipo)
        if aviso:
            avisos.append(f"{d}: {aviso} (llegada {fmt(t)}, descarga de {dur:.0f} min)")
        if _pico_placa(camion, fecha, inicio, inicio + dur, (zd,)):
            avisos.append(f"Pico y placa: {camion} descarga en {d} entre {fmt(inicio)} y {fmt(inicio + dur)}")
        paradas.append({"mercado": d, "zona": zd, "cajas": cajas[d], "llegada": fmt(t),
                        "inicio_descarga": fmt(inicio), "fin_descarga": fmt(inicio + dur),
                        "espera_min": round(inicio - t, 1), "fin_min": inicio + dur})
        t = inicio + dur
        fin_descarga = t

    if fin_descarga - salida_min > cfg.MAX_VIAJE_MIN:
        avisos.append(f"Cadena de frio: {fin_descarga - salida_min:.0f} min hasta la ultima entrega (maximo {cfg.MAX_VIAJE_MIN})")
    total_min = t - salida_min
    if total_min > cfg.MAX_JORNADA_MIN:
        avisos.append(f"Jornada: {total_min:.0f} min (maximo {cfg.MAX_JORNADA_MIN})")
    costo = km * cfg.COSTO_KM + total_min / 60 * cfg.COSTO_HORA_CONDUCTOR + cfg.COSTO_FIJO_VIAJE
    return {"camion": camion, "orden": list(orden), "paradas": paradas, "km": round(km, 2),
            "salida": fmt(salida_min), "regreso": fmt(t), "regreso_min": t, "minutos": round(total_min, 1),
            "costo": round(costo, 2), "avisos": avisos}