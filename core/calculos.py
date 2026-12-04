"""
Módulo de cálculos de calificaciones.

Contiene la lógica para calcular promedios trimestrales, notas finales
con recuperatorio, y el promedio general del alumno.
"""

import math
from decimal import Decimal

from .constants import (
    NOMBRES_TRIMESTRES,
    K_PRINCIPALES,
    K_EXTRAS,
    K_RECUPERATORIO,
    K_ALUMNOS,
    K_CURSOS,
    K_ASISTENCIAS,
    K_NOMBRE,
    K_APELLIDO,
    K_NOMBRE_PILA,
    K_TRIMESTRES,
    K_COMPORTAMIENTOS,
    K_FECHA,
    K_TIPO,
    K_SUBTIPO,
    K_OBSERVACION,
    K_REGIMEN,
    K_DESAPRUEBA_HASTA,
    K_USAR_RECUPERATORIO,
    K_USAR_REDONDEO,
    K_MODO_REDONDEO_PERIODO,
    K_MODO_REDONDEO_ANUAL,
    REDONDEO_ENTERO,
    REDONDEO_EXACTO,
    REDONDEO_TERCIOS,
    REGIMEN_TRIMESTRAL,
    DESAPRUEBA_HASTA_DEFAULT,
    COMPORTAMIENTO_POSITIVO,
    COMPORTAMIENTO_REGULAR,
    COMPORTAMIENTO_NEGATIVO,
    SUBTIPO_MERITORIA,
    SUBTIPO_EJEMPLAR,
    SUBTIPO_REGULAR,
    SUBTIPO_INADECUADO,
    SUBTIPO_GRAVE,
    formatear_nombre_completo,
    formatear_fecha,
    parsear_fecha_para_orden,
    normalizar_regimen,
    normalizar_desaprueba_hasta,
    normalizar_usar_recuperatorio,
    normalizar_usar_redondeo,
    normalizar_modo_redondeo,
    obtener_claves_periodos,
    obtener_corte_aprobacion,
    obtener_nota_minima_aprobacion,
    redondear_2_decimales,
    redondear_tercios,
    aplicar_redondeo,
)


def redondeo_especial(numero: float | None) -> int | None:
    """
    Aplica un redondeo especial: 3.50 -> 4, 3.49 -> 3.
    """
    if numero is None:
        return None
    return math.floor(numero + 0.5)


def calcular_promedio_crudo_trimestre(t_data: dict) -> float | None:
    """
    Calcula el promedio de las notas de un trimestre, ignorando el recuperatorio.
    """
    principales = t_data.get(K_PRINCIPALES, [])
    extras = t_data.get(K_EXTRAS, [])
    # Unificamos todas las notas ignorando las celdas vacías (None)
    notas_validas = [n for n in principales + extras if n is not None]

    if not notas_validas:
        return None  # Es más explícito que 0.0 para "sin notas"
    return sum(notas_validas) / len(notas_validas)


def calcular_nota_final_trimestre(
    t_data: dict,
    *,
    desaprueba_hasta: int = DESAPRUEBA_HASTA_DEFAULT,
    usar_recuperatorio: bool = True,
    usar_redondeo: bool = True,
    modo_redondeo: str | None = None,
) -> float | int | None:
    """
    Calcula la nota FINAL de un período según el umbral configurable (default X=5),
    el modo de redondeo (`modo_redondeo`: 'entero' | 'exacto' | 'tercios', o `usar_redondeo` legacy)
    y la bandera de recuperatorio (default True):
    - 'entero' (usar_redondeo=True): corte X + 0.50; nota final redondeada al entero `floor(n + 0.5)`.
    - 'exacto' (usar_redondeo=False): corte X + 1.00; nota final a 2 decimales (ROUND_HALF_UP).
    - 'tercios': corte X + 1.00; nota final redondeada a .00, .33 o .66.
    - Si desaprueba y recuperatorio está habilitado y cargado (1..10) -> Nota final = nota de recuperación.
    """
    modo = normalizar_modo_redondeo(modo_redondeo, usar_redondeo=usar_redondeo)
    es_entero = modo == REDONDEO_ENTERO
    corte = obtener_corte_aprobacion(desaprueba_hasta, modo_redondeo=modo)
    usar_rec = normalizar_usar_recuperatorio(usar_recuperatorio, default=True)
    promedio_crudo = calcular_promedio_crudo_trimestre(t_data)
    nota_recuperatorio = t_data.get(K_RECUPERATORIO) if isinstance(t_data, dict) else None
    recup_valido = (
        usar_rec
        and nota_recuperatorio is not None
        and isinstance(nota_recuperatorio, (int, float))
        and not isinstance(nota_recuperatorio, bool)
    )

    if promedio_crudo is None:
        if recup_valido:
            rec_int = int(round(nota_recuperatorio))
            return rec_int if es_entero else float(rec_int)
        return None

    if promedio_crudo >= corte:
        return aplicar_redondeo(promedio_crudo, modo)

    # Promedio < corte (desaprobado)
    if recup_valido:
        rec_int = int(round(nota_recuperatorio))
        return rec_int if es_entero else float(rec_int)

    return aplicar_redondeo(promedio_crudo, modo)


def procesar_calificaciones_alumno(
    trimestres_data: dict,
    *,
    regimen: str = REGIMEN_TRIMESTRAL,
    desaprueba_hasta: int = DESAPRUEBA_HASTA_DEFAULT,
    usar_recuperatorio: bool = True,
    usar_redondeo: bool = True,
    modo_redondeo_periodo: str | None = None,
    modo_redondeo_anual: str | None = None,
) -> dict:
    """
    Procesa todas las calificaciones activas de un alumno según el régimen evaluativo
    ('trimestral': 3 períodos; 'cuatrimestral': 2 períodos), umbral de desaprobación,
    recuperatorio opcional y modos de redondeo independientes para períodos y anual.

    En régimen cuatrimestral las notas guardadas en 'Tercer trimestre' no se borran ni
    se computan en el promedio anual.
    """
    claves_periodos = obtener_claves_periodos(regimen)
    umbral = normalizar_desaprueba_hasta(desaprueba_hasta)
    usar_rec = normalizar_usar_recuperatorio(usar_recuperatorio, default=True)
    modo_per = normalizar_modo_redondeo(modo_redondeo_periodo, usar_redondeo=usar_redondeo)
    modo_anu = normalizar_modo_redondeo(modo_redondeo_anual, default=modo_per)

    resultados_finales_trimestrales = []
    resultados_crudos_trimestrales = []

    for nombre_periodo in claves_periodos:
        datos_periodo = (
            trimestres_data.get(nombre_periodo, {}) if isinstance(trimestres_data, dict) else {}
        )
        promedio_final = calcular_nota_final_trimestre(
            datos_periodo,
            desaprueba_hasta=umbral,
            usar_recuperatorio=usar_rec,
            modo_redondeo=modo_per,
        )
        promedio_crudo = calcular_promedio_crudo_trimestre(datos_periodo)
        resultados_finales_trimestrales.append(promedio_final)
        resultados_crudos_trimestrales.append(promedio_crudo)

    promedios_validos_finales = [p for p in resultados_finales_trimestrales if p is not None]
    if promedios_validos_finales:
        suma_dec = sum(Decimal(str(p)) for p in promedios_validos_finales)
        promedio_anual_crudo = suma_dec / Decimal(len(promedios_validos_finales))
        nota_final_total = aplicar_redondeo(promedio_anual_crudo, modo_anu)
    else:
        nota_final_total = None

    return {
        "promedios_crudos_sin_redondear": resultados_crudos_trimestrales,
        "promedios_crudos_redondeados": [aplicar_redondeo(p, modo_per) for p in resultados_crudos_trimestrales],
        "notas_finales_redondeadas": [aplicar_redondeo(p, modo_per) for p in resultados_finales_trimestrales],
        "nota_final_total_redondeada": nota_final_total,
    }


def resumen_asistencia_dia(asistencias_dia: dict) -> dict:
    """
    Calcula el conteo de cada estado para un día específico de asistencia.

    Args:
        asistencias_dia: Diccionario {id_alumno: estado_asistencia}

    Returns:
        Diccionario con conteos: presentes, ausentes, tardes, justificados, total_registrados.
    """
    conteos = {
        "presentes": 0,
        "ausentes": 0,
        "tardes": 0,
        "justificados": 0,
        "total_registrados": 0,
    }
    if not isinstance(asistencias_dia, dict):
        return conteos

    for estado in asistencias_dia.values():
        if estado == "P":
            conteos["presentes"] += 1
            conteos["total_registrados"] += 1
        elif estado == "A":
            conteos["ausentes"] += 1
            conteos["total_registrados"] += 1
        elif estado == "T":
            conteos["tardes"] += 1
            conteos["total_registrados"] += 1
        elif estado == "J":
            conteos["justificados"] += 1
            conteos["total_registrados"] += 1

    return conteos


def resumen_asistencia_curso_filtrado(
    curso_data: dict,
    fecha_desde: str | None = None,
    fecha_hasta: str | None = None,
) -> dict:
    """
    Calcula las estadísticas de asistencia para cada alumno del curso filtrando
    exclusivamente por las fechas comprendidas en el rango [fecha_desde, fecha_hasta].
    Utiliza filtrar_fechas_asistencia para ordenamiento cronológico y normalización defensiva.

    Args:
        curso_data: Diccionario del curso con claves 'alumnos' y 'asistencias'.
        fecha_desde: Fecha inicial del rango (opcional).
        fecha_hasta: Fecha final del rango (opcional).

    Returns:
        Diccionario con estructura:
        {
            "total_fechas": int,
            "fechas": list[str] (ordenadas cronológicamente y filtradas),
            "por_alumno": {
                id_alumno: {
                    "nombre": str,
                    "presentes": int,
                    "ausentes": int,
                    "tardes": int,
                    "justificados": int,
                    "total_dias": int,
                    "porcentaje_asistencia": float | None,
                }
            }
        }
    """
    from .constants import K_ALUMNOS, K_ASISTENCIAS, K_NOMBRE

    alumnos = curso_data.get(K_ALUMNOS, {}) if isinstance(curso_data, dict) else {}
    asistencias = curso_data.get(K_ASISTENCIAS, {}) if isinstance(curso_data, dict) else {}

    todas_las_fechas = list(asistencias.keys())
    fechas_filtradas = filtrar_fechas_asistencia(todas_las_fechas, fecha_desde, fecha_hasta)
    total_fechas = len(fechas_filtradas)

    resumen_alumnos = {}

    for id_alumno, datos_alumno in alumnos.items():
        nombre = datos_alumno.get(K_NOMBRE, "") if isinstance(datos_alumno, dict) else ""
        p = 0
        a = 0
        t = 0
        j = 0

        for fecha in fechas_filtradas:
            dia_dict = asistencias.get(fecha, {})
            estado = dia_dict.get(str(id_alumno)) if isinstance(dia_dict, dict) else None
            if estado == "P":
                p += 1
            elif estado == "A":
                a += 1
            elif estado == "T":
                t += 1
            elif estado == "J":
                j += 1

        total_dias_alumno = p + a + t + j
        if total_dias_alumno > 0:
            porcentaje = round(((p + t) / total_dias_alumno) * 100, 1)
        else:
            porcentaje = None

        resumen_alumnos[str(id_alumno)] = {
            "nombre": nombre,
            "presentes": p,
            "ausentes": a,
            "tardes": t,
            "justificados": j,
            "total_dias": total_dias_alumno,
            "porcentaje_asistencia": porcentaje,
        }

    return {
        "total_fechas": total_fechas,
        "fechas": fechas_filtradas,
        "por_alumno": resumen_alumnos,
    }


def resumen_asistencia_curso(curso_data: dict) -> dict:
    """
    Calcula las estadísticas globales de asistencia para cada alumno del curso.
    Delega en resumen_asistencia_curso_filtrado sin filtro de fechas.
    """
    return resumen_asistencia_curso_filtrado(curso_data, None, None)


def generar_rangos_histograma(desaprueba_hasta: int = DESAPRUEBA_HASTA_DEFAULT) -> list[dict]:
    """
    Genera bloques contiguos y disjuntos sobre la escala 1..10 adaptados al umbral
    `desaprueba_hasta = X` (1..9), garantizando que ningún bloque mezcle notas
    desaprobadas (<= X) y aprobadas (>= X+1).
    Para X = 5 preserva exactamente: '1-3' | '4-5' | '6-7' | '8-10'.
    """
    umbral = normalizar_desaprueba_hasta(desaprueba_hasta)

    def _rango_item(lo: int, hi: int, aprobado: bool, nivel: str, etiqueta_base: str) -> dict:
        key = f"{lo}" if lo == hi else f"{lo}-{hi}"
        rango_txt = f"{lo}" if lo == hi else f"{lo} - {hi}"
        return {
            "key": key,
            "min": lo,
            "max": hi,
            "aprobado": aprobado,
            "nivel": nivel,
            "titulo_pdf": f"{etiqueta_base} ({rango_txt})",
        }

    rangos: list[dict] = []

    # Lado desaprobado [1..umbral]
    if umbral == 1:
        rangos.append(_rango_item(1, 1, False, "fail", "Desaprobado"))
    else:
        mid_d = (umbral + 1) // 2
        rangos.append(_rango_item(1, mid_d, False, "fail", "Insuficiente"))
        rangos.append(_rango_item(mid_d + 1, umbral, False, "warn", "Regular"))

    # Lado aprobado [umbral+1..10]
    a_start = umbral + 1
    a_len = 10 - umbral
    if a_len == 1:
        rangos.append(_rango_item(10, 10, True, "pass", "Destacado"))
    else:
        mid_a = a_start + (a_len // 2) - 1
        rangos.append(_rango_item(a_start, mid_a, True, "good", "Bueno"))
        rangos.append(_rango_item(mid_a + 1, 10, True, "pass", "Destacado"))

    return rangos


def calcular_distribucion_notas(
    alumnos_detalle: list[dict] | None,
    *,
    desaprueba_hasta: int = DESAPRUEBA_HASTA_DEFAULT,
) -> dict:
    """
    Calcula la distribución de frecuencias y porcentajes por rangos de calidad
    adaptados al umbral `desaprueba_hasta` y por notas individuales (1-10).
    Para X = 5 preserva exactamente las claves '1-3', '4-5', '6-7', '8-10'.
    """
    umbral = normalizar_desaprueba_hasta(desaprueba_hasta)
    rangos_meta = generar_rangos_histograma(umbral)

    por_nota = {i: 0 for i in range(1, 11)}
    por_nota_aprobados = {i: 0 for i in range(1, 11)}
    por_nota_desaprobados = {i: 0 for i in range(1, 11)}
    por_rango = {r["key"]: 0 for r in rangos_meta}
    porcentajes_rango = {r["key"]: 0.0 for r in rangos_meta}

    if not isinstance(alumnos_detalle, list) or not alumnos_detalle:
        return {
            "total_evaluados": 0,
            "max_frecuencia_rango": 0,
            "max_frecuencia_nota": 0,
            "por_nota": por_nota,
            "por_nota_aprobados": por_nota_aprobados,
            "por_nota_desaprobados": por_nota_desaprobados,
            "por_rango": por_rango,
            "porcentajes_rango": porcentajes_rango,
            "rangos_meta": rangos_meta,
            "desaprueba_hasta": umbral,
        }

    total_evaluados = 0

    for al in alumnos_detalle:
        if not isinstance(al, dict):
            continue
        condicion = al.get("condicion")
        nota = al.get("nota_final")

        # Excluir alumnos con condición "pendiente" o sin nota final
        if condicion == "pendiente" or nota is None:
            continue

        if not isinstance(nota, (int, float)) or isinstance(nota, bool):
            continue

        nota_int = math.floor(float(nota) + 1e-9)
        if 1 <= nota_int <= 10:
            por_nota[nota_int] += 1
            if condicion == "aprobado" or (condicion != "desaprobado" and nota_int > umbral):
                por_nota_aprobados[nota_int] += 1
            else:
                por_nota_desaprobados[nota_int] += 1
            total_evaluados += 1

            for r in rangos_meta:
                if r["min"] <= nota_int <= r["max"]:
                    por_rango[r["key"]] += 1
                    break

    if total_evaluados > 0:
        for rango_k in por_rango:
            cant = por_rango[rango_k]
            porcentajes_rango[rango_k] = round((cant / total_evaluados) * 100, 1)

    max_frecuencia_rango = max(por_rango.values()) if total_evaluados > 0 else 0
    max_frecuencia_nota = max(por_nota.values()) if total_evaluados > 0 else 0

    return {
        "total_evaluados": total_evaluados,
        "max_frecuencia_rango": max_frecuencia_rango,
        "max_frecuencia_nota": max_frecuencia_nota,
        "por_nota": por_nota,
        "por_nota_aprobados": por_nota_aprobados,
        "por_nota_desaprobados": por_nota_desaprobados,
        "por_rango": por_rango,
        "porcentajes_rango": porcentajes_rango,
        "rangos_meta": rangos_meta,
        "desaprueba_hasta": umbral,
    }


def obtener_estadisticas_curso(
    curso_data: dict,
    periodo_idx: int = 0,
    *,
    regimen: str | None = None,
    desaprueba_hasta: int | None = None,
    usar_recuperatorio: bool | None = None,
    usar_redondeo: bool | None = None,
    modo_redondeo_periodo: str | None = None,
    modo_redondeo_anual: str | None = None,
) -> dict:
    """
    Calcula las estadísticas de rendimiento académico para un curso en un período dado,
    respetando el régimen (trimestral/cuatrimestral), el umbral configurable `desaprueba_hasta`,
    la opción `usar_recuperatorio` y los modos de redondeo de período y anual.
    """
    if not isinstance(curso_data, dict):
        curso_data = {}

    reg = normalizar_regimen(regimen if regimen is not None else curso_data.get(K_REGIMEN, REGIMEN_TRIMESTRAL))
    umbral = normalizar_desaprueba_hasta(
        desaprueba_hasta if desaprueba_hasta is not None else curso_data.get(K_DESAPRUEBA_HASTA, DESAPRUEBA_HASTA_DEFAULT)
    )
    usar_rec = normalizar_usar_recuperatorio(
        usar_recuperatorio if usar_recuperatorio is not None else curso_data.get(K_USAR_RECUPERATORIO, True),
        default=True,
    )
    usar_red_raw = usar_redondeo if usar_redondeo is not None else curso_data.get(K_USAR_REDONDEO, True)
    modo_per = normalizar_modo_redondeo(
        modo_redondeo_periodo if modo_redondeo_periodo is not None else curso_data.get(K_MODO_REDONDEO_PERIODO),
        usar_redondeo=usar_red_raw,
    )
    modo_anu = normalizar_modo_redondeo(
        modo_redondeo_anual if modo_redondeo_anual is not None else curso_data.get(K_MODO_REDONDEO_ANUAL),
        default=modo_per,
    )
    claves_periodos = obtener_claves_periodos(reg)
    periodo_idx = max(0, min(int(periodo_idx), 3))
    es_anual = periodo_idx >= len(claves_periodos)
    modo_activo = modo_anu if es_anual else modo_per
    usar_red = modo_activo == REDONDEO_ENTERO
    nota_min_aprob = obtener_nota_minima_aprobacion(umbral)
    corte = obtener_corte_aprobacion(umbral, modo_redondeo=modo_activo)
    criterio = {
        "regimen": reg,
        "desaprueba_hasta": umbral,
        "aprueba_desde": nota_min_aprob,
        "corte": corte,
        "usar_recuperatorio": usar_rec,
        "usar_redondeo": usar_red,
        "modo_redondeo_periodo": modo_per,
        "modo_redondeo_anual": modo_anu,
    }
    alumnos_dict = curso_data.get(K_ALUMNOS, {})
    if not isinstance(alumnos_dict, dict) or not alumnos_dict:
        return {
            "total_alumnos": 0,
            "aprobados_cant": 0,
            "aprobados_pct": 0.0,
            "desaprobados_cant": 0,
            "desaprobados_pct": 0.0,
            "pendientes_cant": 0,
            "pendientes_pct": 0.0,
            "promedio_curso": None,
            "alumnos_detalle": [],
            "histograma": calcular_distribucion_notas([], desaprueba_hasta=umbral),
            "criterio": criterio,
        }

    def _clave_orden_id(item_tuple):
        id_str = str(item_tuple[0])
        return (0, int(id_str)) if id_str.isdigit() else (1, id_str)

    alumnos_ordenados = sorted(alumnos_dict.items(), key=_clave_orden_id)
    alumnos_detalle = []

    for id_al, datos_al in alumnos_ordenados:
        if not isinstance(datos_al, dict):
            datos_al = {}

        nombre = datos_al.get(K_NOMBRE)
        if not nombre:
            ap = datos_al.get(K_APELLIDO, "")
            nom = datos_al.get(K_NOMBRE_PILA, "")
            nombre = formatear_nombre_completo(ap, nom)
        if not nombre:
            nombre = f"Alumno #{id_al}"

        trimestres = datos_al.get(K_TRIMESTRES, {})
        if not isinstance(trimestres, dict):
            trimestres = {}

        calcs = procesar_calificaciones_alumno(
            trimestres,
            regimen=reg,
            desaprueba_hasta=umbral,
            usar_recuperatorio=usar_rec,
            modo_redondeo_periodo=modo_per,
            modo_redondeo_anual=modo_anu,
        )

        if not es_anual:
            trim_nom = claves_periodos[periodo_idx]
            t_data = trimestres.get(trim_nom, {})
            if not isinstance(t_data, dict):
                t_data = {}
            nota_recup = t_data.get(K_RECUPERATORIO)
            tiene_recup = (
                usar_rec
                and nota_recup is not None
                and isinstance(nota_recup, (int, float))
                and not isinstance(nota_recup, bool)
            )
            tiene_notas = (calcular_promedio_crudo_trimestre(t_data) is not None) or tiene_recup
            nota_final = calcs["notas_finales_redondeadas"][periodo_idx]
        else:
            # Resumen Anual sobre los períodos activos del régimen
            tiene_notas = False
            for t_nom in claves_periodos:
                t_data = trimestres.get(t_nom, {})
                if isinstance(t_data, dict):
                    nota_recup = t_data.get(K_RECUPERATORIO)
                    tiene_recup_p = (
                        usar_rec
                        and nota_recup is not None
                        and isinstance(nota_recup, (int, float))
                        and not isinstance(nota_recup, bool)
                    )
                    if (calcular_promedio_crudo_trimestre(t_data) is not None) or tiene_recup_p:
                        tiene_notas = True
                        break
            nota_final = calcs["nota_final_total_redondeada"]

        if not tiene_notas or nota_final is None:
            condicion = "pendiente"
            nota_final_detalle = None
        elif nota_final >= corte:
            condicion = "aprobado"
            nota_final_detalle = int(nota_final) if usar_red else float(nota_final)
        else:
            condicion = "desaprobado"
            nota_final_detalle = int(nota_final) if usar_red else float(nota_final)

        alumnos_detalle.append({
            "id": str(id_al),
            "nombre": nombre,
            "condicion": condicion,
            "nota_final": nota_final_detalle,
        })

    total_alumnos = len(alumnos_detalle)
    aprobados_cant = len([a for a in alumnos_detalle if a["condicion"] == "aprobado"])
    desaprobados_cant = len([a for a in alumnos_detalle if a["condicion"] == "desaprobado"])
    pendientes_cant = len([a for a in alumnos_detalle if a["condicion"] == "pendiente"])

    aprobados_pct = round((aprobados_cant / total_alumnos) * 100, 1) if total_alumnos > 0 else 0.0
    desaprobados_pct = round((desaprobados_cant / total_alumnos) * 100, 1) if total_alumnos > 0 else 0.0
    pendientes_pct = round((pendientes_cant / total_alumnos) * 100, 1) if total_alumnos > 0 else 0.0

    notas_calificados = [
        a["nota_final"]
        for a in alumnos_detalle
        if a["condicion"] in ("aprobado", "desaprobado") and a["nota_final"] is not None
    ]
    if notas_calificados:
        if usar_red:
            promedio_curso = round(sum(notas_calificados) / len(notas_calificados), 2)
        else:
            promedio_curso = redondear_2_decimales(
                sum(Decimal(str(n)) for n in notas_calificados) / Decimal(len(notas_calificados))
            )
    else:
        promedio_curso = None

    return {
        "total_alumnos": total_alumnos,
        "aprobados_cant": aprobados_cant,
        "aprobados_pct": aprobados_pct,
        "desaprobados_cant": desaprobados_cant,
        "desaprobados_pct": desaprobados_pct,
        "pendientes_cant": pendientes_cant,
        "pendientes_pct": pendientes_pct,
        "promedio_curso": promedio_curso,
        "alumnos_detalle": alumnos_detalle,
        "histograma": calcular_distribucion_notas(alumnos_detalle, desaprueba_hasta=umbral),
        "criterio": criterio,
    }


def obtener_estadisticas_colegio(colegio_data: dict, periodo_idx: int = 0) -> dict:
    """
    Calcula las estadísticas globales e inter-cursos de un colegio para un período dado.
    Evalúa cada alumno con el umbral y configuración de recuperatorio de su propio curso
    bajo el régimen institucional, informando si existen cursos con criterios distintos.
    """
    if not isinstance(colegio_data, dict):
        colegio_data = {}

    regimen_col = normalizar_regimen(colegio_data.get(K_REGIMEN, REGIMEN_TRIMESTRAL))
    umbral_col = normalizar_desaprueba_hasta(
        colegio_data.get(K_DESAPRUEBA_HASTA, DESAPRUEBA_HASTA_DEFAULT)
    )
    usar_red_col = normalizar_usar_redondeo(
        colegio_data.get(K_USAR_REDONDEO, True),
        default=True,
    )
    criterio_col = {
        "regimen": regimen_col,
        "desaprueba_hasta": umbral_col,
        "aprueba_desde": obtener_nota_minima_aprobacion(umbral_col),
        "corte": obtener_corte_aprobacion(umbral_col, usar_redondeo=usar_red_col),
        "usar_redondeo": usar_red_col,
    }

    periodo_idx = max(0, min(int(periodo_idx), 3))
    cursos_dict = colegio_data.get(K_CURSOS, {})
    if not isinstance(cursos_dict, dict) or not cursos_dict:
        return {
            "total_alumnos": 0,
            "total_cursos": 0,
            "aprobados_cant": 0,
            "aprobados_pct": 0.0,
            "desaprobados_cant": 0,
            "desaprobados_pct": 0.0,
            "pendientes_cant": 0,
            "pendientes_pct": 0.0,
            "promedio_colegio": None,
            "por_curso": {},
            "histograma": calcular_distribucion_notas([], desaprueba_hasta=umbral_col),
            "criterio": criterio_col,
            "criterios_por_curso": {},
            "umbrales_heterogeneos": False,
            "criterios_heterogeneos": False,
        }

    por_curso = {}
    criterios_por_curso = {}
    total_alumnos = 0
    aprobados_cant = 0
    desaprobados_cant = 0
    pendientes_cant = 0
    todas_notas = []
    todos_alumnos_detalle = []

    for nombre_curso in sorted(cursos_dict.keys()):
        cur_data = cursos_dict.get(nombre_curso, {})
        cur_umbral = normalizar_desaprueba_hasta(
            cur_data.get(K_DESAPRUEBA_HASTA, DESAPRUEBA_HASTA_DEFAULT)
            if isinstance(cur_data, dict)
            else DESAPRUEBA_HASTA_DEFAULT
        )
        cur_recup = normalizar_usar_recuperatorio(
            cur_data.get(K_USAR_RECUPERATORIO, True) if isinstance(cur_data, dict) else True,
            default=True,
        )
        cur_redondeo = normalizar_usar_redondeo(
            cur_data.get(K_USAR_REDONDEO, True) if isinstance(cur_data, dict) else True,
            default=True,
        )
        stats_curso = obtener_estadisticas_curso(
            cur_data,
            periodo_idx,
            regimen=regimen_col,
            desaprueba_hasta=cur_umbral,
            usar_recuperatorio=cur_recup,
            usar_redondeo=cur_redondeo,
        )
        por_curso[nombre_curso] = stats_curso
        criterios_por_curso[nombre_curso] = stats_curso["criterio"]

        total_alumnos += stats_curso["total_alumnos"]
        aprobados_cant += stats_curso["aprobados_cant"]
        desaprobados_cant += stats_curso["desaprobados_cant"]
        pendientes_cant += stats_curso["pendientes_cant"]

        for al in stats_curso["alumnos_detalle"]:
            todos_alumnos_detalle.append(al)
            if al["condicion"] in ("aprobado", "desaprobado") and al["nota_final"] is not None:
                todas_notas.append(al["nota_final"])

    aprobados_pct = round((aprobados_cant / total_alumnos) * 100, 1) if total_alumnos > 0 else 0.0
    desaprobados_pct = round((desaprobados_cant / total_alumnos) * 100, 1) if total_alumnos > 0 else 0.0
    pendientes_pct = round((pendientes_cant / total_alumnos) * 100, 1) if total_alumnos > 0 else 0.0

    promedio_colegio = (
        round(sum(todas_notas) / len(todas_notas), 2)
        if todas_notas
        else None
    )

    umbrales_distintos = sorted({c["desaprueba_hasta"] for c in criterios_por_curso.values()})
    umbrales_heterogeneos = len(umbrales_distintos) > 1
    criterios_heterogeneos = (
        len(
            {
                (c["desaprueba_hasta"], c["usar_recuperatorio"], c["usar_redondeo"])
                for c in criterios_por_curso.values()
            }
        )
        > 1
    )
    umbral_histograma = umbrales_distintos[0] if len(umbrales_distintos) == 1 else umbral_col

    if criterios_por_curso and not criterios_heterogeneos:
        crit_unif = next(iter(criterios_por_curso.values()))
        criterio_col = {
            "regimen": regimen_col,
            "desaprueba_hasta": crit_unif["desaprueba_hasta"],
            "aprueba_desde": crit_unif["aprueba_desde"],
            "corte": crit_unif["corte"],
            "usar_recuperatorio": crit_unif["usar_recuperatorio"],
            "usar_redondeo": crit_unif["usar_redondeo"],
        }

    return {
        "total_alumnos": total_alumnos,
        "total_cursos": len(por_curso),
        "aprobados_cant": aprobados_cant,
        "aprobados_pct": aprobados_pct,
        "desaprobados_cant": desaprobados_cant,
        "desaprobados_pct": desaprobados_pct,
        "pendientes_cant": pendientes_cant,
        "pendientes_pct": pendientes_pct,
        "promedio_colegio": promedio_colegio,
        "por_curso": por_curso,
        "histograma": calcular_distribucion_notas(
            todos_alumnos_detalle,
            desaprueba_hasta=umbral_histograma,
        ),
        "criterio": criterio_col,
        "criterios_por_curso": criterios_por_curso,
        "umbrales_heterogeneos": umbrales_heterogeneos,
        "criterios_heterogeneos": criterios_heterogeneos,
    }


def procesar_estadisticas_comportamiento(alumnos: dict) -> dict:
    """
    Función pura que totaliza y estructura analíticas sobre las observaciones
    de comportamiento registradas para un conjunto de alumnos.

    Args:
        alumnos: Diccionario {id_str: datos_alumno_dict}.

    Returns:
        Diccionario estructurado con:
        - total_observaciones: int
        - totales_por_tipo: {"positivo": int, "regular": int, "negativo": int}
        - porcentajes_por_tipo: {"positivo": float, "regular": float, "negativo": float}
        - totales_por_subtipo: {"Meritoria": int, "Ejemplar": int, "Regular": int, "Inadecuado": int, "Grave": int}
        - alumnos_por_tipo: {
            "positivo": list[dict],
            "regular": list[dict],
            "negativo": list[dict]
          }
        - todos_los_alumnos: list[dict]  # Alumnos que poseen al menos una observación
    """
    if not isinstance(alumnos, dict):
        alumnos = {}

    totales_tipo = {
        COMPORTAMIENTO_POSITIVO: 0,
        COMPORTAMIENTO_REGULAR: 0,
        COMPORTAMIENTO_NEGATIVO: 0,
    }
    totales_subtipo = {
        SUBTIPO_MERITORIA: 0,
        SUBTIPO_EJEMPLAR: 0,
        SUBTIPO_REGULAR: 0,
        SUBTIPO_INADECUADO: 0,
        SUBTIPO_GRAVE: 0,
    }

    alumnos_por_tipo = {
        COMPORTAMIENTO_POSITIVO: [],
        COMPORTAMIENTO_REGULAR: [],
        COMPORTAMIENTO_NEGATIVO: [],
    }
    todos_alumnos_con_obs = []
    total_observaciones = 0

    # Ordenar alumnos por ID numérico para consistencia
    sorted_ids = sorted(alumnos.keys(), key=lambda x: int(x) if str(x).isdigit() else 9999)

    for al_id in sorted_ids:
        al_data = alumnos.get(al_id)
        if not isinstance(al_data, dict):
            continue
        nombre = al_data.get(K_NOMBRE, f"Alumno #{al_id}")
        raw_obs = al_data.get(K_COMPORTAMIENTOS, [])
        if not isinstance(raw_obs, list):
            raw_obs = []

        obs_alumno = []
        for o in raw_obs:
            if not isinstance(o, dict):
                continue
            tipo = str(o.get(K_TIPO, "")).lower().strip()
            subtipo = str(o.get(K_SUBTIPO, "")).strip()
            fecha = formatear_fecha(str(o.get(K_FECHA, "")).strip())
            observacion = str(o.get(K_OBSERVACION, "")).strip()
            obs_id = str(o.get("id", "")).strip()

            if tipo in totales_tipo:
                totales_tipo[tipo] += 1
            if subtipo in totales_subtipo:
                totales_subtipo[subtipo] += 1

            total_observaciones += 1
            obs_alumno.append({
                "id": obs_id,
                "fecha": fecha,
                "tipo": tipo,
                "subtipo": subtipo,
                "observacion": observacion,
            })

        # Ordenar observaciones del alumno: cronológico descendente (más recientes primero)
        obs_alumno.sort(key=lambda x: parsear_fecha_para_orden(x.get("fecha", "")), reverse=True)

        if obs_alumno:
            entry = {
                "id": str(al_id),
                "nombre": nombre,
                "total": len(obs_alumno),
                "observaciones": obs_alumno,
                "conteo_tipo": {
                    COMPORTAMIENTO_POSITIVO: sum(1 for o in obs_alumno if o["tipo"] == COMPORTAMIENTO_POSITIVO),
                    COMPORTAMIENTO_REGULAR: sum(1 for o in obs_alumno if o["tipo"] == COMPORTAMIENTO_REGULAR),
                    COMPORTAMIENTO_NEGATIVO: sum(1 for o in obs_alumno if o["tipo"] == COMPORTAMIENTO_NEGATIVO),
                },
            }
            todos_alumnos_con_obs.append(entry)

            if entry["conteo_tipo"][COMPORTAMIENTO_POSITIVO] > 0:
                alumnos_por_tipo[COMPORTAMIENTO_POSITIVO].append(entry)
            if entry["conteo_tipo"][COMPORTAMIENTO_REGULAR] > 0:
                alumnos_por_tipo[COMPORTAMIENTO_REGULAR].append(entry)
            if entry["conteo_tipo"][COMPORTAMIENTO_NEGATIVO] > 0:
                alumnos_por_tipo[COMPORTAMIENTO_NEGATIVO].append(entry)

    pct_pos = round((totales_tipo[COMPORTAMIENTO_POSITIVO] / total_observaciones) * 100, 1) if total_observaciones > 0 else 0.0
    pct_reg = round((totales_tipo[COMPORTAMIENTO_REGULAR] / total_observaciones) * 100, 1) if total_observaciones > 0 else 0.0
    pct_neg = round((totales_tipo[COMPORTAMIENTO_NEGATIVO] / total_observaciones) * 100, 1) if total_observaciones > 0 else 0.0

    return {
        "total_observaciones": total_observaciones,
        "totales_por_tipo": totales_tipo,
        "porcentajes_por_tipo": {
            COMPORTAMIENTO_POSITIVO: pct_pos,
            COMPORTAMIENTO_REGULAR: pct_reg,
            COMPORTAMIENTO_NEGATIVO: pct_neg,
        },
        "totales_por_subtipo": totales_subtipo,
        "alumnos_por_tipo": alumnos_por_tipo,
        "todos_los_alumnos": todos_alumnos_con_obs,
    }


def ordenar_fechas_cronologicamente(fechas: list[str]) -> list[str]:
    """
    Ordena una lista de cadenas de fecha de forma cronológica ascendente
    utilizando tuplas (año, mes, día), admitiendo formatos dd-mm-aaaa y yyyy-mm-dd.
    """
    if not fechas:
        return []
    return sorted(fechas, key=lambda f: parsear_fecha_para_orden(f))


def filtrar_fechas_asistencia(
    fechas: list[str],
    fecha_desde: str | None = None,
    fecha_hasta: str | None = None,
) -> list[str]:
    """
    Filtra una lista de fechas restringiéndolas al intervalo cerrado [desde, hasta].
    Si fecha_desde es posterior a fecha_hasta, normaliza automáticamente a (min, max).
    Retorna la sublista ordenada cronológicamente.
    """
    fechas_ordenadas = ordenar_fechas_cronologicamente(fechas)
    if not fecha_desde and not fecha_hasta:
        return fechas_ordenadas

    t_desde = parsear_fecha_para_orden(fecha_desde) if fecha_desde else None
    t_hasta = parsear_fecha_para_orden(fecha_hasta) if fecha_hasta else None

    if t_desde and t_hasta and t_desde > t_hasta:
        t_desde, t_hasta = t_hasta, t_desde

    filtradas = []
    for f in fechas_ordenadas:
        tf = parsear_fecha_para_orden(f)
        if t_desde and tf < t_desde:
            continue
        if t_hasta and tf > t_hasta:
            continue
        filtradas.append(f)

    return filtradas


def obtener_estadisticas_asistencia_curso(
    curso_data: dict,
    fecha_desde: str | None = None,
    fecha_hasta: str | None = None,
) -> dict:
    """
    Calcula las estadísticas de asistencia agregadas y detalladas por alumno para un curso,
    con soporte opcional para filtro de rango cronológico [fecha_desde, fecha_hasta].
    Conforme a SPEC-022 (REQ-UBI-001, REQ-UBI-002, REQ-EST-002, REQ-OPC-001, REQ-OPC-002, REQ-EXC-001, REQ-EXC-002).

    Args:
        curso_data: Diccionario del curso con claves 'alumnos' y 'asistencias'.
        fecha_desde: Cadena 'dd-mm-aaaa' inicial del rango (opcional).
        fecha_hasta: Cadena 'dd-mm-aaaa' final del rango (opcional).

    Returns:
        Diccionario con estructura:
        {
            "clases_dictadas": int,
            "fechas_aplicadas": list[str],
            "total_alumnos": int,
            "totales": {"P": int, "A": int, "T": int, "J": int, "total": int},
            "porcentajes": {"P": float, "A": float, "T": float, "J": float},
            "porcentaje_asistencia_promedio": float | None,
            "alumnos_detalle": list[dict],
        }
    """
    if not isinstance(curso_data, dict):
        curso_data = {}

    alumnos_dict = curso_data.get(K_ALUMNOS, {})
    if not isinstance(alumnos_dict, dict):
        alumnos_dict = {}

    asistencias_dict = curso_data.get(K_ASISTENCIAS, {})
    if not isinstance(asistencias_dict, dict):
        asistencias_dict = {}

    todas_fechas = list(asistencias_dict.keys())
    fechas_filtradas = filtrar_fechas_asistencia(todas_fechas, fecha_desde, fecha_hasta)

    def _clave_orden_id(item_tuple):
        id_str = str(item_tuple[0])
        return (0, int(id_str)) if id_str.isdigit() else (1, id_str)

    alumnos_ordenados = sorted(alumnos_dict.items(), key=_clave_orden_id)

    # Identificar fechas con clases efectivamente dictadas (al menos una marca registrada P, A, T, J)
    fechas_aplicadas = []
    for f in fechas_filtradas:
        dia_dict = asistencias_dict.get(f)
        if isinstance(dia_dict, dict):
            tiene_marca = False
            for aid, _ in alumnos_ordenados:
                marca = str(dia_dict.get(str(aid), "")).upper()
                if not marca and aid in dia_dict:
                    marca = str(dia_dict.get(aid, "")).upper()
                if marca in ("P", "A", "T", "J"):
                    tiene_marca = True
                    break
            if tiene_marca:
                fechas_aplicadas.append(f)

    clases_dictadas = len(fechas_aplicadas)

    totales_curso = {"P": 0, "A": 0, "T": 0, "J": 0, "total": 0}
    alumnos_detalle = []

    for id_al, datos_al in alumnos_ordenados:
        if not isinstance(datos_al, dict):
            datos_al = {}

        nombre = datos_al.get(K_NOMBRE)
        if not nombre:
            ap = datos_al.get(K_APELLIDO, "")
            nom = datos_al.get(K_NOMBRE_PILA, "")
            nombre = formatear_nombre_completo(ap, nom)
        if not nombre:
            nombre = f"Alumno #{id_al}"

        p = 0
        a = 0
        t = 0
        j = 0

        for f in fechas_aplicadas:
            dia_dict = asistencias_dict.get(f, {})
            if isinstance(dia_dict, dict):
                marca = str(dia_dict.get(str(id_al), "")).upper()
                if not marca and id_al in dia_dict:
                    marca = str(dia_dict.get(id_al, "")).upper()

                if marca == "P":
                    p += 1
                elif marca == "A":
                    a += 1
                elif marca == "T":
                    t += 1
                elif marca == "J":
                    j += 1

        total_al = p + a + t + j
        porcentaje_al = round(((p + t) / total_al) * 100, 1) if total_al > 0 else None
        alerta_al = bool(porcentaje_al is not None and porcentaje_al < 75.0)

        totales_curso["P"] += p
        totales_curso["A"] += a
        totales_curso["T"] += t
        totales_curso["J"] += j
        totales_curso["total"] += total_al

        alumnos_detalle.append({
            "id": str(id_al),
            "nombre": nombre,
            "P": p,
            "A": a,
            "T": t,
            "J": j,
            "total": total_al,
            "porcentaje": porcentaje_al,
            "alerta": alerta_al,
        })

    total_marcas = totales_curso["total"]
    porcentajes_curso = {
        "P": round((totales_curso["P"] / total_marcas) * 100, 1) if total_marcas > 0 else 0.0,
        "A": round((totales_curso["A"] / total_marcas) * 100, 1) if total_marcas > 0 else 0.0,
        "T": round((totales_curso["T"] / total_marcas) * 100, 1) if total_marcas > 0 else 0.0,
        "J": round((totales_curso["J"] / total_marcas) * 100, 1) if total_marcas > 0 else 0.0,
    }

    if total_marcas > 0:
        porcentaje_promedio = round(((totales_curso["P"] + totales_curso["T"]) / total_marcas) * 100, 1)
    else:
        porcentaje_promedio = None

    return {
        "clases_dictadas": clases_dictadas,
        "fechas_aplicadas": fechas_aplicadas,
        "total_alumnos": len(alumnos_detalle),
        "totales": totales_curso,
        "porcentajes": porcentajes_curso,
        "porcentaje_asistencia_promedio": porcentaje_promedio,
        "alumnos_detalle": alumnos_detalle,
    }


def obtener_estadisticas_asistencia_colegio(
    colegio_data: dict,
    fecha_desde: str | None = None,
    fecha_hasta: str | None = None,
) -> dict:
    """
    Calcula las estadísticas agregadas de asistencia para todos los cursos de un colegio.
    Conforme a SPEC-022 (REQ-EST-001, REQ-UBI-002, REQ-EXC-001).

    Args:
        colegio_data: Diccionario del colegio con clave 'cursos'.
        fecha_desde: Cadena 'dd-mm-aaaa' inicial del rango (opcional).
        fecha_hasta: Cadena 'dd-mm-aaaa' final del rango (opcional).

    Returns:
        Diccionario con estructura:
        {
            "total_cursos": int,
            "total_alumnos": int,
            "total_clases_registradas": int,
            "totales": {"P": int, "A": int, "T": int, "J": int, "total": int},
            "porcentajes": {"P": float, "A": float, "T": float, "J": float},
            "porcentaje_asistencia_global": float | None,
            "por_curso": dict[str, dict],
        }
    """
    if not isinstance(colegio_data, dict):
        colegio_data = {}

    cursos_dict = colegio_data.get(K_CURSOS, {})
    if not isinstance(cursos_dict, dict):
        cursos_dict = {}

    totales_inst = {"P": 0, "A": 0, "T": 0, "J": 0, "total": 0}
    total_alumnos = 0
    fechas_unicas = set()
    por_curso = {}

    for nom_curso in sorted(cursos_dict.keys()):
        c_data = cursos_dict.get(nom_curso, {})
        stats_c = obtener_estadisticas_asistencia_curso(c_data, fecha_desde, fecha_hasta)

        total_alumnos += stats_c["total_alumnos"]
        for f in stats_c["fechas_aplicadas"]:
            fechas_unicas.add(f)

        t_c = stats_c["totales"]
        totales_inst["P"] += t_c["P"]
        totales_inst["A"] += t_c["A"]
        totales_inst["T"] += t_c["T"]
        totales_inst["J"] += t_c["J"]
        totales_inst["total"] += t_c["total"]

        por_curso[nom_curso] = {
            "total_alumnos": stats_c["total_alumnos"],
            "clases_dictadas": stats_c["clases_dictadas"],
            "P": t_c["P"],
            "A": t_c["A"],
            "T": t_c["T"],
            "J": t_c["J"],
            "total": t_c["total"],
            "porcentaje_asistencia": stats_c["porcentaje_asistencia_promedio"],
        }

    total_marcas = totales_inst["total"]
    porcentajes_inst = {
        "P": round((totales_inst["P"] / total_marcas) * 100, 1) if total_marcas > 0 else 0.0,
        "A": round((totales_inst["A"] / total_marcas) * 100, 1) if total_marcas > 0 else 0.0,
        "T": round((totales_inst["T"] / total_marcas) * 100, 1) if total_marcas > 0 else 0.0,
        "J": round((totales_inst["J"] / total_marcas) * 100, 1) if total_marcas > 0 else 0.0,
    }

    if total_marcas > 0:
        porcentaje_global = round(((totales_inst["P"] + totales_inst["T"]) / total_marcas) * 100, 1)
    else:
        porcentaje_global = None

    return {
        "total_cursos": len(por_curso),
        "total_alumnos": total_alumnos,
        "total_clases_registradas": len(fechas_unicas),
        "totales": totales_inst,
        "porcentajes": porcentajes_inst,
        "porcentaje_asistencia_global": porcentaje_global,
        "por_curso": por_curso,
    }




