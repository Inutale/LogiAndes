"""Optimizador CVRP: reparte los pedidos en viajes y ordena las visitas.
Dos metodos para comparar: fuerza bruta (exacto) y Clarke-Wright + 2-opt (heuristica)."""
import itertools
import time

import config as cfg
from simulador import simular_viaje


def evaluar_plan(viajes, cajas, urgentes, dist_km, camion, fecha, salida_min):
    """Simula los viajes uno tras otro. Devuelve (clave, resultados); menor clave = mejor plan.
    clave = (avisos de reglas, minuto en que terminan las descargas urgentes, costo): prioridad en ese orden."""
    t, resultados = salida_min, []
    for orden in viajes:
        r = simular_viaje(orden, cajas, dist_km, camion, fecha, t)
        resultados.append(r)
        t = r["regreso_min"]
    avisos = sum(len(r["avisos"]) for r in resultados)
    if t - salida_min > cfg.MAX_JORNADA_MIN:
        avisos += 1
    min_urgentes = round(sum(p["fin_min"] for r in resultados for p in r["paradas"] if urgentes.get(p["mercado"])), 1)
    costo = round(sum(r["costo"] for r in resultados), 2)
    return (avisos, min_urgentes, costo), resultados


def _clave_viaje(r, urgentes):
    """Misma idea que evaluar_plan, pero para un solo viaje (la usa el 2-opt)."""
    min_urg = round(sum(p["fin_min"] for p in r["paradas"] if urgentes.get(p["mercado"])), 1)
    return (len(r["avisos"]), min_urg, r["costo"])


def _particiones(items):
    """Todas las formas de agrupar los items en viajes (particiones de un conjunto)."""
    if not items:
        yield []
        return
    primero, resto = items[0], items[1:]
    for p in _particiones(resto):
        yield [[primero]] + p
        for i in range(len(p)):
            yield p[:i] + [[primero] + p[i]] + p[i + 1:]


def fuerza_bruta(paradas, capacidad, dist_km, camion, fecha, salida_min, max_paradas=6):
    """Solucion exacta: prueba todas las particiones, ordenes de viajes y ordenes de visita."""
    nombres = [p["mercado"] for p in paradas]
    if len(nombres) > max_paradas:
        raise ValueError(f"La fuerza bruta se limita a {max_paradas} paradas")
    cajas = {p["mercado"]: p["cajas"] for p in paradas}
    urgentes = {p["mercado"]: p.get("urgente", False) for p in paradas}
    t0, mejor, evaluados = time.perf_counter(), None, 0
    for part in _particiones(nombres):
        if any(sum(cajas[m] for m in g) > capacidad for g in part):
            continue
        for grupos in itertools.permutations(part):
            for ordenes in itertools.product(*[itertools.permutations(g) for g in grupos]):
                viajes = [list(o) for o in ordenes]
                clave, res = evaluar_plan(viajes, cajas, urgentes, dist_km, camion, fecha, salida_min)
                evaluados += 1
                if mejor is None or clave < mejor[0]:
                    mejor = (clave, viajes, res)
    return {"metodo": "fuerza bruta", "viajes": mejor[1], "clave": mejor[0], "resultados": mejor[2],
            "evaluados": evaluados, "segundos": round(time.perf_counter() - t0, 3)}


def _km_ruta(ruta, dist_km):
    pts = [cfg.PLANTA] + list(ruta) + [cfg.PLANTA]
    return sum(dist_km(a, b) for a, b in zip(pts, pts[1:]))


def _clarke_wright(nombres, cajas, capacidad, dist_km):
    """Une rutas de una parada mientras el ahorro de km sea positivo y quepa en el camion."""
    P = cfg.PLANTA
    rutas = {m: [m] for m in nombres}
    en = {m: m for m in nombres}
    ahorros = sorted(((dist_km(i, P) + dist_km(P, j) - dist_km(i, j), i, j)
                      for i in nombres for j in nombres if i != j), reverse=True)
    for s, i, j in ahorros:
        if s <= 0:
            break
        ri, rj = en[i], en[j]
        if ri == rj or rutas[ri][-1] != i or rutas[rj][0] != j:
            continue
        if sum(cajas[m] for m in rutas[ri] + rutas[rj]) > capacidad:
            continue
        rutas[ri] = rutas[ri] + rutas[rj]
        for m in rutas[rj]:
            en[m] = ri
        del rutas[rj]
    return list(rutas.values())


def _dos_opt(ruta, costo):
    """Mejora el orden de visita invirtiendo tramos mientras baje costo(orden) (puede ser una tupla)."""
    mejor, mejorado = list(ruta), True
    while mejorado:
        mejorado = False
        for i in range(len(mejor) - 1):
            for j in range(i + 1, len(mejor)):
                cand = mejor[:i] + mejor[i:j + 1][::-1] + mejor[j + 1:]
                if costo(cand) < costo(mejor):
                    mejor, mejorado = cand, True
    return mejor


def heuristica(paradas, capacidad, dist_km, camion, fecha, salida_min, con_ventanas=True):
    """Clarke-Wright reparte los pedidos; 2-opt ordena cada viaje; la prioridad de la Politica secc. 9
    (urgentes, luego Zona A, luego mas cajas) decide que viaje sale primero.
    con_ventanas=False: el 2-opt solo mira km (ignora horarios). True: usa el simulador."""
    nombres = [p["mercado"] for p in paradas]
    cajas = {p["mercado"]: p["cajas"] for p in paradas}
    urgentes = {p["mercado"]: p.get("urgente", False) for p in paradas}
    t0 = time.perf_counter()
    grupos = _clarke_wright(nombres, cajas, capacidad, dist_km)
    grupos.sort(key=lambda v: (not any(urgentes[m] for m in v),
                               not any(cfg.zona_de(m) == "A" for m in v),
                               -sum(cajas[m] for m in v)))
    t, viajes = salida_min, []
    for g in grupos:
        if con_ventanas:
            costo = lambda orden, t=t: _clave_viaje(simular_viaje(orden, cajas, dist_km, camion, fecha, t), urgentes)
        else:
            costo = lambda orden: _km_ruta(orden, dist_km)
        orden = _dos_opt(g, costo)
        viajes.append(orden)
        t = simular_viaje(orden, cajas, dist_km, camion, fecha, t)["regreso_min"]
    clave, res = evaluar_plan(viajes, cajas, urgentes, dist_km, camion, fecha, salida_min)
    nombre = "Clarke-Wright + 2-opt" + (" (con ventanas)" if con_ventanas else " (solo km)")
    return {"metodo": nombre, "viajes": viajes, "clave": clave, "resultados": res,
            "evaluados": 1, "segundos": round(time.perf_counter() - t0, 3)}