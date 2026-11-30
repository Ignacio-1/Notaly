"""
Módulo de gestión de datos persistentes.

Maneja la lectura/escritura de archivos JSON para la base de datos de la
aplicación, y la configuración de la ruta de almacenamiento.

Estrategia de escritura segura (anti-corrupción):
  1. Escribir a archivo temporal (.tmp)
  2. Forzar flush + fsync para asegurar escritura física a disco
  3. Verificar que el .tmp es JSON válido releyéndolo
  4. Crear backup del archivo actual (.bak)
  5. Reemplazar atómicamente el archivo original con el .tmp

Estrategia de lectura con recuperación:
  1. Intentar cargar el archivo principal
  2. Si está corrupto, intentar cargar el backup (.bak)
  3. Si el backup también falla, retornar estructura vacía
"""

import json
import logging
import os
import re
import shutil
import sys
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

from .constants import (
    K_COLEGIOS,
    K_CURSOS,
    K_ALUMNOS,
    K_NOMBRE,
    K_DIRECCION,
    K_HORARIOS,
    K_HORARIO,
    K_CLASES,
    K_COMPORTAMIENTOS,
    K_TRABAJOS_GRUPO,
    K_PERIODOS_INTENSIFICACION,
    K_REGIMEN,
    K_DESAPRUEBA_HASTA,
    K_USAR_RECUPERATORIO,
    K_USAR_REDONDEO,
    K_ULTIMA_VERSION_NOVEDADES,
    K_CALIFICACION_APP,
)

logger = logging.getLogger(__name__)

APP_NAME = "Promediador"
DATA_FILENAME = "datos_promedios.json"
AUTO_BACKUP_FILENAME = "copia de seguridad automatica notaly.json"
AUTO_BACKUP_BAK_FILENAME = "copia de seguridad automatica notaly.bak"
LEGACY_AUTO_BACKUP_FILENAME = "backup_notaly_auto.json"
LEGACY_AUTO_BACKUP_BAK_FILENAME = "backup_notaly_auto.bak"
K_AUTO_BACKUP = "auto_backup"
K_AUTO_BACKUP_ULTIMA_FECHA = "ultima_fecha"
K_AUTO_BACKUP_ULTIMA_HORA = "ultima_hora"
K_AUTO_BACKUP_ESTADO = "estado"
K_AUTO_BACKUP_TAMANO_KB = "tamano_kb"
K_AUTO_BACKUP_ERROR = "ultimo_error"


def _get_config_dir() -> Path:
    """
    Obtiene el directorio de configuración apropiado para el SO y lo crea si no existe.

    Returns:
        Path al directorio de configuración de la aplicación.
    """
    # Si Flet o el entorno móvil define una ruta de almacenamiento
    flet_storage = os.getenv("FLET_APP_STORAGE_DATA")
    if flet_storage:
        config_dir = Path(flet_storage) / APP_NAME
        config_dir.mkdir(parents=True, exist_ok=True)
        return config_dir

    if sys.platform == "win32":
        # Windows: C:\Users\<User>\AppData\Roaming\<AppName>
        appdata = Path.home() / "AppData" / "Roaming"
        env_appdata = Path(str(appdata))  # Fallback seguro
        env_val = os.getenv("APPDATA")
        if env_val:
            env_appdata = Path(env_val)
        config_dir = env_appdata / APP_NAME
    elif sys.platform == "darwin":
        # macOS: /Users/<User>/Library/Application Support/<AppName>
        config_dir = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        # Linux, Android y otros: /home/<user>/.config/<AppName>
        config_dir = Path.home() / ".config" / APP_NAME

    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir


# Archivo de configuración que guarda la RUTA de la base de datos.
# Se almacena en una ubicación estándar del sistema operativo.
CONFIG_FILE = _get_config_dir() / "config_path.json"
PREFERENCIAS_FILE = _get_config_dir() / "preferencias.json"



def obtener_ruta_datos_por_defecto() -> str:
    """
    Retorna la ruta absoluta por defecto para el archivo de datos JSON.
    """
    return str(_get_config_dir() / DATA_FILENAME)



def _escribir_archivo_seguro(ruta: Path, contenido: str) -> None:
    """
    Escribe contenido a un archivo de forma segura usando escritura atómica.

    Patrón: escribir a .tmp → fsync → verificar → backup .bak → reemplazar original.

    Args:
        ruta: Path destino final del archivo.
        contenido: String con el contenido a escribir.

    Raises:
        IOError/OSError: Si hay errores de escritura en disco.
    """
    ident = f"{os.getpid()}_{threading.get_ident()}"
    ruta_temporal = ruta.parent / f"{ruta.name}.{ident}.tmp"
    ruta_backup = ruta.with_suffix(ruta.suffix + ".bak")

    # Paso 1: Escribir a archivo temporal con flush + fsync
    with open(ruta_temporal, 'w', encoding='utf-8') as f:
        f.write(contenido)
        f.flush()
        os.fsync(f.fileno())

    # Paso 2: Verificar integridad del archivo temporal releyéndolo
    try:
        with open(ruta_temporal, 'r', encoding='utf-8') as f:
            json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        # El archivo temporal está corrupto, no reemplazar el original
        logger.error("Verificación de integridad falló para '%s': %s", ruta_temporal, e)
        ruta_temporal.unlink(missing_ok=True)
        raise IOError(f"El archivo escrito falló la verificación de integridad: {e}") from e

    # Paso 3: Crear backup del archivo actual (si existe)
    if ruta.exists():
        try:
            shutil.copy2(str(ruta), str(ruta_backup))
        except OSError as e:
            # El backup falló, pero no es crítico — continuamos con el guardado
            logger.warning("No se pudo crear backup '%s': %s", ruta_backup, e)

    # Paso 4: Reemplazar atómicamente el original con el temporal (con reintentos breves ante locks de Windows)
    reintentos = 5
    for intento in range(reintentos):
        try:
            os.replace(str(ruta_temporal), str(ruta))
            break
        except (PermissionError, OSError):
            if intento == reintentos - 1:
                ruta_temporal.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def leer_ruta_config() -> str | None:
    """
    Lee la ruta del archivo de datos desde el archivo de configuración.

    Returns:
        La ruta como string si es válida y el archivo existe, None en caso contrario.
    """
    if not CONFIG_FILE.exists():
        return None

    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            path_str = json.load(f)["path"]

        # Verificación de robustez: ¿la ruta guardada todavía existe?
        if Path(path_str).exists():
            return path_str

        logger.warning("La ruta guardada en config ya no existe: %s", path_str)
    except (json.JSONDecodeError, KeyError, FileNotFoundError) as e:
        # El archivo de config está corrupto, no tiene la key, o fue borrado
        # entre el check y el open.
        logger.warning("Error al leer archivo de configuración: %s", e)

    return None


def escribir_ruta_config(ruta_archivo: str) -> None:
    """
    Escribe la ruta del archivo de datos en el archivo de configuración
    de forma segura (escritura atómica).

    Args:
        ruta_archivo: Ruta absoluta al archivo de datos JSON.
    """
    contenido = json.dumps({"path": ruta_archivo})
    _escribir_archivo_seguro(CONFIG_FILE, contenido)
    logger.info("Ruta de datos guardada en config: %s", ruta_archivo)


def cargar_datos(ruta_archivo: str) -> dict:
    """
    Carga los datos desde la ruta especificada, con recuperación automática
    desde backup si el archivo principal está corrupto.

    Args:
        ruta_archivo: Ruta al archivo JSON con los datos.

    Returns:
        Diccionario con los datos cargados, o estructura vacía si no se puede recuperar.
    """
    ruta = Path(ruta_archivo)
    ruta_backup = ruta.with_suffix(ruta.suffix + ".bak")

    # Intento 1: Cargar archivo principal
    datos = _intentar_cargar_archivo(ruta)
    if datos is not None:
        return datos

    # Intento 2: Cargar desde backup
    if ruta_backup.exists():
        logger.warning(
            "Archivo principal corrupto o no encontrado. Intentando recuperar desde backup: %s",
            ruta_backup,
        )
        datos_backup = _intentar_cargar_archivo(ruta_backup)
        if datos_backup is not None:
            # Restaurar el backup como archivo principal
            try:
                shutil.copy2(str(ruta_backup), str(ruta))
                logger.info("Datos recuperados exitosamente desde backup.")
            except OSError as e:
                logger.warning("No se pudo restaurar backup como principal: %s", e)
            return datos_backup

    # Sin datos recuperables: retornar estructura vacía
    if ruta.exists() or ruta_backup.exists():
        logger.error(
            "No se pudieron recuperar datos ni del archivo principal ni del backup. "
            "Creando estructura vacía."
        )
    else:
        logger.info("Archivo de datos no encontrado, creando estructura vacía: %s", ruta_archivo)

    return {K_COLEGIOS: {}}


def _intentar_cargar_archivo(ruta: Path) -> dict | None:
    """
    Intenta cargar un archivo JSON. Retorna None si falla.

    Args:
        ruta: Path al archivo JSON.

    Returns:
        Diccionario con los datos, o None si el archivo no existe o está corrupto.
    """
    if not ruta.exists():
        return None

    try:
        with open(ruta, 'r', encoding='utf-8') as archivo:
            datos = json.load(archivo)

        # Validar estructura mínima esperada
        if not isinstance(datos, dict) or K_COLEGIOS not in datos:
            logger.error(
                "Archivo '%s' tiene estructura inválida (falta clave '%s').",
                ruta, K_COLEGIOS,
            )
            return None

        logger.info("Datos cargados exitosamente desde: %s", ruta)
        return datos
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.error("Archivo corrupto '%s': %s", ruta, e)
        return None
    except FileNotFoundError:
        # Borrado entre el check de exists() y el open()
        return None


def guardar_datos(ruta_archivo: str, datos: dict) -> None:
    """
    Guarda los datos de forma segura usando escritura atómica con backup.

    Secuencia: escribir .tmp → fsync → verificar → backup .bak → reemplazar.
    Si el proceso se interrumpe en cualquier punto, el archivo original
    o el backup permanecen intactos.

    Args:
        ruta_archivo: Ruta donde se guardará el archivo JSON.
        datos: Diccionario con los datos a persistir.

    Raises:
        FileNotFoundError: Si no se puede crear el directorio padre.
        IOError/OSError: Si hay errores de escritura en disco.
    """
    ruta = Path(ruta_archivo)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    contenido = json.dumps(datos, indent=4, ensure_ascii=False)
    _escribir_archivo_seguro(ruta, contenido)
    logger.info("Datos guardados exitosamente en: %s", ruta_archivo)


def buscar_archivos_datos() -> list[str]:
    """
    Busca archivos de datos de Promediador en ubicaciones comunes del sistema.

    Escanea Documentos, Escritorio, carpeta home y subcarpetas de primer nivel
    buscando archivos llamados 'datos_promedios.json' que tengan la estructura
    válida de la aplicación.

    Returns:
        Lista de rutas absolutas a archivos de datos válidos encontrados.
    """
    encontrados = []
    rutas_a_buscar = set()

    home = Path.home()

    # Carpetas principales donde el usuario podría tener datos
    carpetas_conocidas = [
        home / "Documents",
        home / "Documentos",
        home / "Desktop",
        home / "Escritorio",
        home / "Downloads",
        home / "Descargas",
        home,
    ]

    # En Windows, también revisar las carpetas del perfil
    if sys.platform == "win32":
        user_profile = os.getenv("USERPROFILE")
        if user_profile:
            up = Path(user_profile)
            carpetas_conocidas.extend([
                up / "Documents",
                up / "Desktop",
                up / "Downloads",
            ])

    for carpeta in carpetas_conocidas:
        if carpeta.exists() and carpeta.is_dir():
            rutas_a_buscar.add(carpeta)

    # Buscar en cada carpeta y sus subcarpetas de primer nivel
    for carpeta in rutas_a_buscar:
        # Buscar directamente en la carpeta
        candidato = carpeta / DATA_FILENAME
        if candidato.exists():
            datos = _intentar_cargar_archivo(candidato)
            if datos is not None:
                ruta_str = str(candidato)
                if ruta_str not in encontrados:
                    encontrados.append(ruta_str)

        # Buscar en subcarpetas de primer nivel
        try:
            for subcarpeta in carpeta.iterdir():
                if subcarpeta.is_dir():
                    candidato = subcarpeta / DATA_FILENAME
                    if candidato.exists():
                        datos = _intentar_cargar_archivo(candidato)
                        if datos is not None:
                            ruta_str = str(candidato)
                            if ruta_str not in encontrados:
                                encontrados.append(ruta_str)
        except PermissionError:
            continue

    logger.info("Búsqueda automática encontró %d archivo(s) de datos.", len(encontrados))
    return encontrados


def fusionar_datos(datos_destino: dict, datos_origen: dict) -> dict:
    """
    Fusiona los datos de origen en los datos de destino sin sobrescribir
    información existente.

    Lógica de fusión:
    - Colegios nuevos (que no existen en destino) se agregan completos.
    - Cursos nuevos dentro de un colegio existente se agregan.
    - Alumnos nuevos dentro de un curso existente se agregan con IDs
      consecutivos a partir del último existente.
    - Datos ya existentes NO se sobrescriben.

    Args:
        datos_destino: Diccionario de datos actual (se modifica in-place).
        datos_origen: Diccionario de datos a importar.

    Returns:
        Diccionario con estadísticas de la fusión:
        {"colegios_nuevos": int, "cursos_nuevos": int, "alumnos_nuevos": int}
    """
    stats = {"colegios_nuevos": 0, "cursos_nuevos": 0, "alumnos_nuevos": 0}

    colegios_destino = datos_destino.setdefault(K_COLEGIOS, {})
    colegios_origen = datos_origen.get(K_COLEGIOS, {})

    for nombre_colegio, colegio_data in colegios_origen.items():
        if nombre_colegio not in colegios_destino:
            # Colegio completamente nuevo: copiar entero
            colegios_destino[nombre_colegio] = colegio_data
            stats["colegios_nuevos"] += 1
            # Contar cursos y alumnos incluidos
            for curso_data in colegio_data.get(K_CURSOS, {}).values():
                stats["cursos_nuevos"] += 1
                stats["alumnos_nuevos"] += len(curso_data.get(K_ALUMNOS, {}))
        else:
            # Colegio ya existe: incorporar metadatos si destino carece de ellos o están vacíos
            dir_origen = (colegio_data.get(K_DIRECCION) or "").strip()
            if dir_origen and not (colegios_destino[nombre_colegio].get(K_DIRECCION) or "").strip():
                colegios_destino[nombre_colegio][K_DIRECCION] = colegio_data.get(K_DIRECCION)

            hor_origen = (colegio_data.get(K_HORARIOS) or "").strip()
            if hor_origen and not (colegios_destino[nombre_colegio].get(K_HORARIOS) or "").strip():
                colegios_destino[nombre_colegio][K_HORARIOS] = colegio_data.get(K_HORARIOS)

            if K_REGIMEN in colegio_data and K_REGIMEN not in colegios_destino[nombre_colegio]:
                colegios_destino[nombre_colegio][K_REGIMEN] = colegio_data[K_REGIMEN]
            if K_DESAPRUEBA_HASTA in colegio_data and K_DESAPRUEBA_HASTA not in colegios_destino[nombre_colegio]:
                colegios_destino[nombre_colegio][K_DESAPRUEBA_HASTA] = colegio_data[K_DESAPRUEBA_HASTA]
            if K_USAR_REDONDEO in colegio_data and K_USAR_REDONDEO not in colegios_destino[nombre_colegio]:
                colegios_destino[nombre_colegio][K_USAR_REDONDEO] = colegio_data[K_USAR_REDONDEO]

            # Colegio ya existe: fusionar cursos
            cursos_destino = colegios_destino[nombre_colegio].setdefault(K_CURSOS, {})
            cursos_origen = colegio_data.get(K_CURSOS, {})

            for nombre_curso, curso_data in cursos_origen.items():
                if nombre_curso not in cursos_destino:
                    # Curso nuevo: copiar entero
                    cursos_destino[nombre_curso] = curso_data
                    stats["cursos_nuevos"] += 1
                    stats["alumnos_nuevos"] += len(curso_data.get(K_ALUMNOS, {}))
                else:
                    # Incorporar horario si el destino carece de él o está vacío
                    hor_origen = (curso_data.get(K_HORARIO) or curso_data.get("horarios") or "").strip()
                    if hor_origen and not (cursos_destino[nombre_curso].get(K_HORARIO) or "").strip():
                        cursos_destino[nombre_curso][K_HORARIO] = hor_origen

                    # Incorporar criterios evaluativos si destino carece de ellos (no destructivo)
                    if K_DESAPRUEBA_HASTA in curso_data and K_DESAPRUEBA_HASTA not in cursos_destino[nombre_curso]:
                        cursos_destino[nombre_curso][K_DESAPRUEBA_HASTA] = curso_data[K_DESAPRUEBA_HASTA]
                    if K_USAR_RECUPERATORIO in curso_data and K_USAR_RECUPERATORIO not in cursos_destino[nombre_curso]:
                        cursos_destino[nombre_curso][K_USAR_RECUPERATORIO] = curso_data[K_USAR_RECUPERATORIO]
                    if K_USAR_REDONDEO in curso_data and K_USAR_REDONDEO not in cursos_destino[nombre_curso]:
                        cursos_destino[nombre_curso][K_USAR_REDONDEO] = curso_data[K_USAR_REDONDEO]

                    # Fusionar clases planificadas de forma no destructiva
                    clases_destino = cursos_destino[nombre_curso].setdefault(K_CLASES, {})
                    clases_origen = curso_data.get(K_CLASES, {})
                    if isinstance(clases_origen, dict):
                        for fecha, clase_info in clases_origen.items():
                            if fecha not in clases_destino:
                                clases_destino[fecha] = clase_info

                    # Fusionar trabajos en grupo de forma no destructiva
                    trabajos_destino = cursos_destino[nombre_curso].setdefault(K_TRABAJOS_GRUPO, [])
                    trabajos_origen = curso_data.get(K_TRABAJOS_GRUPO, [])
                    if isinstance(trabajos_origen, list):
                        ids_trabajos_existentes = {t.get("id") for t in trabajos_destino if isinstance(t, dict) and "id" in t}
                        for tr_origen in trabajos_origen:
                            if isinstance(tr_origen, dict):
                                tr_id = tr_origen.get("id")
                                if not tr_id or tr_id not in ids_trabajos_existentes:
                                    trabajos_destino.append(tr_origen)
                                    if tr_id:
                                        ids_trabajos_existentes.add(tr_id)

                    # Fusionar períodos de intensificación de forma no destructiva por ID (SPEC-034)
                    periodos_origen = curso_data.get(K_PERIODOS_INTENSIFICACION, [])
                    if isinstance(periodos_origen, list) and periodos_origen:
                        periodos_destino = cursos_destino[nombre_curso].setdefault(
                            K_PERIODOS_INTENSIFICACION, []
                        )
                        if not isinstance(periodos_destino, list):
                            periodos_destino = []
                            cursos_destino[nombre_curso][K_PERIODOS_INTENSIFICACION] = periodos_destino

                        mapa_periodos_dest = {
                            str(p.get("id")): p
                            for p in periodos_destino
                            if isinstance(p, dict) and p.get("id")
                        }
                        for per_orig in periodos_origen:
                            if not isinstance(per_orig, dict):
                                continue
                            pid = str(per_orig.get("id") or "")
                            if not pid or pid not in mapa_periodos_dest:
                                periodos_destino.append(per_orig)
                                if pid:
                                    mapa_periodos_dest[pid] = per_orig
                            else:
                                per_dest = mapa_periodos_dest[pid]
                                bloq_dest = per_dest.setdefault("bloques", [])
                                if not isinstance(bloq_dest, list):
                                    bloq_dest = []
                                    per_dest["bloques"] = bloq_dest
                                mapa_bloq_dest = {
                                    str(b.get("id")): b
                                    for b in bloq_dest
                                    if isinstance(b, dict) and b.get("id")
                                }
                                for b_orig in per_orig.get("bloques", []) or []:
                                    if not isinstance(b_orig, dict):
                                        continue
                                    bid = str(b_orig.get("id") or "")
                                    if not bid or bid not in mapa_bloq_dest:
                                        bloq_dest.append(b_orig)
                                        if bid:
                                            mapa_bloq_dest[bid] = b_orig
                                    else:
                                        b_dest = mapa_bloq_dest[bid]
                                        if K_DESAPRUEBA_HASTA in b_orig and K_DESAPRUEBA_HASTA not in b_dest:
                                            b_dest[K_DESAPRUEBA_HASTA] = b_orig[K_DESAPRUEBA_HASTA]
                                        evs_dest = b_dest.setdefault("evaluaciones", [])
                                        if not isinstance(evs_dest, list):
                                            evs_dest = []
                                            b_dest["evaluaciones"] = evs_dest
                                        ids_evs_dest = {
                                            str(ev.get("id"))
                                            for ev in evs_dest
                                            if isinstance(ev, dict) and ev.get("id")
                                        }
                                        for ev_orig in b_orig.get("evaluaciones", []) or []:
                                            if not isinstance(ev_orig, dict):
                                                continue
                                            eid = str(ev_orig.get("id") or "")
                                            if not eid or eid not in ids_evs_dest:
                                                evs_dest.append(ev_orig)
                                                if eid:
                                                    ids_evs_dest.add(eid)

                    # Curso ya existe: fusionar alumnos nuevos
                    alumnos_destino = cursos_destino[nombre_curso].setdefault(K_ALUMNOS, {})
                    alumnos_origen = curso_data.get(K_ALUMNOS, {})

                    # Encontrar el próximo ID disponible
                    if alumnos_destino:
                        max_id = max(int(k) for k in alumnos_destino.keys())
                    else:
                        max_id = 0

                    # Mapear alumnos existentes por nombre para preservar y fusionar comportamientos
                    alumnos_por_nombre_destino = {
                        al.get("nombre", "").strip().upper(): al
                        for al in alumnos_destino.values()
                    }

                    for al_data in alumnos_origen.values():
                        nombre_alumno = al_data.get("nombre", "").strip().upper()
                        if nombre_alumno and nombre_alumno in alumnos_por_nombre_destino:
                            # Alumno ya existe: incorporar comportamientos nuevos si existen
                            al_dest = alumnos_por_nombre_destino[nombre_alumno]
                            comps_dest = al_dest.setdefault(K_COMPORTAMIENTOS, [])
                            ids_existentes = {c.get("id") for c in comps_dest if isinstance(c, dict) and "id" in c}
                            for comp_origen in al_data.get(K_COMPORTAMIENTOS, []):
                                if isinstance(comp_origen, dict):
                                    c_id = comp_origen.get("id")
                                    if not c_id or c_id not in ids_existentes:
                                        comps_dest.append(comp_origen)
                                        if c_id:
                                            ids_existentes.add(c_id)
                            continue
                        max_id += 1
                        alumnos_destino[str(max_id)] = al_data
                        stats["alumnos_nuevos"] += 1
                        if nombre_alumno:
                            alumnos_por_nombre_destino[nombre_alumno] = al_data

    logger.info(
        "Fusión completada: %d colegios, %d cursos, %d alumnos nuevos.",
        stats["colegios_nuevos"], stats["cursos_nuevos"], stats["alumnos_nuevos"]
    )
    return stats


def normalizar_texto(texto: str) -> str:
    """
    Normaliza una cadena de texto eliminando acentos/diacríticos y
    convirtiéndola a minúsculas para comparaciones insensibles a mayúsculas y tildes.
    """
    if not isinstance(texto, str) or not texto:
        return ""
    texto_nfd = unicodedata.normalize("NFD", texto)
    return "".join(c for c in texto_nfd if unicodedata.category(c) != "Mn").lower().strip()


def buscar_entidad_global(
    query: str,
    datos: dict,
    solo_alumnos: bool = False,
    limite: int = 15,
) -> list[dict]:
    """
    Búsqueda predictiva pura y transversal sobre la estructura de datos.
    Localiza colegios, cursos y alumnos omitiendo diferencias entre mayúsculas,
    minúsculas y acentos.

    Args:
        query: Término de búsqueda.
        datos: Diccionario principal con clave 'colegios'.
        solo_alumnos: Si es True, sólo retorna alumnos (comportamiento Desktop).
                      Si es False, busca colegios, cursos y alumnos (omnibox Móvil).
        limite: Cantidad máxima de resultados a retornar.

    Returns:
        Lista de diccionarios con la información de las entidades encontradas.
    """
    if not query or not isinstance(query, str) or not isinstance(datos, dict):
        return []

    q_norm = normalizar_texto(query)
    if not q_norm:
        return []

    resultados = []
    colegios = datos.get(K_COLEGIOS, {})

    if not solo_alumnos:
        # 1. Búsqueda de Colegios
        for nombre_colegio in sorted(colegios.keys()):
            if q_norm in normalizar_texto(nombre_colegio):
                resultados.append({
                    "tipo": "colegio",
                    "nombre": nombre_colegio,
                    "colegio": nombre_colegio,
                })
                if len(resultados) >= limite:
                    return resultados

        # 2. Búsqueda de Cursos
        for nombre_colegio, col_data in colegios.items():
            cursos = col_data.get(K_CURSOS, {})
            for nombre_curso in sorted(cursos.keys()):
                if q_norm in normalizar_texto(nombre_curso):
                    resultados.append({
                        "tipo": "curso",
                        "nombre": nombre_curso,
                        "curso": nombre_curso,
                        "colegio": nombre_colegio,
                    })
                    if len(resultados) >= limite:
                        return resultados

    # 3. Búsqueda de Alumnos
    for nombre_colegio, col_data in colegios.items():
        cursos = col_data.get(K_CURSOS, {})
        for nombre_curso, cur_data in cursos.items():
            alumnos = cur_data.get(K_ALUMNOS, {})
            for id_al, al_data in alumnos.items():
                nombre_alumno = al_data.get(K_NOMBRE, "").strip()

                # Ignorar registros vacíos o guiones
                if not nombre_alumno or nombre_alumno == "-":
                    continue

                nom_norm = normalizar_texto(nombre_alumno)

                # Criterio de coincidencia
                if solo_alumnos:
                    # En modo Desktop: coincide si la query está en nombre_alumno, nombre_curso o nombre_colegio
                    cur_norm = normalizar_texto(nombre_curso)
                    col_norm = normalizar_texto(nombre_colegio)
                    coincide = (q_norm in nom_norm or q_norm in cur_norm or q_norm in col_norm)
                else:
                    # En modo Móvil / Omnibox: coincide con el nombre del alumno
                    # o búsqueda combinada (ej. "Juan 3A")
                    compuesto = f"{nom_norm} {normalizar_texto(nombre_curso)} {normalizar_texto(nombre_colegio)}"
                    coincide = (q_norm in nom_norm or all(palabra in compuesto for palabra in q_norm.split()))

                if coincide:
                    resultados.append({
                        "tipo": "alumno",
                        "id": str(id_al),
                        "nombre": nombre_alumno,
                        "curso": nombre_curso,
                        "colegio": nombre_colegio,
                    })
                    if len(resultados) >= limite:
                        return resultados

    return resultados


def leer_preferencia_tema() -> str:
    """
    Lee la preferencia de tema visual almacenada en preferencias.json.
    Retorna 'dark' si está configurado explícitamente; en cualquier otro caso
    (archivo ausente, corrupto o clave inválida), retorna 'light'.
    """
    if not PREFERENCIAS_FILE.exists():
        return "light"

    try:
        with open(PREFERENCIAS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("tema") == "dark":
            return "dark"
    except Exception as e:
        logger.warning("Error al leer preferencia de tema: %s. Aplicando modo claro por defecto.", e)

    return "light"


def guardar_preferencia_tema(tema: str) -> bool:
    """
    Persiste la preferencia de tema ('light' o 'dark') en preferencias.json
    mediante escritura atómica segura. Retorna True si tuvo éxito, False si falló o el valor es inválido.
    """
    if tema not in ("light", "dark"):
        logger.error("Valor de tema inválido: %r. Debe ser 'light' o 'dark'.", tema)
        return False

    try:
        data = {}
        if PREFERENCIAS_FILE.exists():
            try:
                with open(PREFERENCIAS_FILE, "r", encoding="utf-8") as f:
                    contenido_actual = json.load(f)
                if isinstance(contenido_actual, dict):
                    data = contenido_actual
            except Exception:
                data = {}

        data["tema"] = tema
        contenido = json.dumps(data, indent=2, ensure_ascii=False)
        _escribir_archivo_seguro(PREFERENCIAS_FILE, contenido)
        logger.info("Preferencia de tema '%s' guardada exitosamente.", tema)
        return True
    except Exception as e:
        logger.error("Error al guardar preferencia de tema: %s", e)
        return False


def leer_metadatos_auto_backup() -> dict:
    """
    Lee de PREFERENCIAS_FILE la clave 'auto_backup'.
    Si el archivo no existe o la clave no está o está corrupta, retorna:
    {
        "ultima_fecha": None,
        "ultima_hora": None,
        "estado": "",
        "tamano_kb": 0.0,
        "ultimo_error": None,
    }
    """
    defaults = {
        K_AUTO_BACKUP_ULTIMA_FECHA: None,
        K_AUTO_BACKUP_ULTIMA_HORA: None,
        K_AUTO_BACKUP_ESTADO: "",
        K_AUTO_BACKUP_TAMANO_KB: 0.0,
        K_AUTO_BACKUP_ERROR: None,
    }

    if not PREFERENCIAS_FILE.exists():
        return defaults

    try:
        with open(PREFERENCIAS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            meta = data.get(K_AUTO_BACKUP)
            if isinstance(meta, dict):
                resultado = defaults.copy()
                resultado.update({k: v for k, v in meta.items() if k in defaults})
                return resultado
    except Exception as e:
        logger.warning("Error al leer metadatos de auto backup: %s", e)

    return defaults


def guardar_metadatos_auto_backup(
    fecha: str | None = None,
    hora: str | None = None,
    estado: str = "exito",
    tamano_kb: float = 0.0,
    error: str | None = None,
    *,
    ultima_fecha: str | None = None,
    ultima_hora: str | None = None,
    ultimo_error: str | None = None,
) -> bool:
    r"""
    Valida formatos constitucionales (dd-mm-aaaa para fecha con regex r"^\d{2}-\d{2}-\d{4}$",
    hh:mm para hora con regex r"^\d{2}:\d{2}$" y validación estricta de calendario).
    Si no cumplen, retorna False sin corromper ni tocar el archivo.
    Carga el diccionario actual de PREFERENCIAS_FILE (preservando 'tema' y otras claves),
    actualiza 'auto_backup' con las claves indicadas, y guarda atómicamente con
    _escribir_archivo_seguro. Retorna True en éxito, False si ocurre excepción.
    """
    fec = ultima_fecha if fecha is None else fecha
    hor = ultima_hora if hora is None else hora
    err = ultimo_error if error is None else error

    if fec is None or not (isinstance(fec, str) and re.match(r"^\d{2}-\d{2}-\d{4}$", fec)):
        logger.warning("Formato de fecha inválido para metadatos de auto backup: %r", fec)
        return False

    if hor is None or not (isinstance(hor, str) and re.match(r"^\d{2}:\d{2}$", hor)):
        logger.warning("Formato de hora inválido para metadatos de auto backup: %r", hor)
        return False

    try:
        datetime.strptime(fec, "%d-%m-%Y")
        datetime.strptime(hor, "%H:%M")
    except (ValueError, TypeError) as val_err:
        logger.warning("Fecha u hora fuera de rango de calendario: %s", val_err)
        return False

    try:
        data = {}
        if PREFERENCIAS_FILE.exists():
            try:
                with open(PREFERENCIAS_FILE, "r", encoding="utf-8") as f:
                    contenido_actual = json.load(f)
                if isinstance(contenido_actual, dict):
                    data = contenido_actual
            except Exception:
                data = {}

        data[K_AUTO_BACKUP] = {
            K_AUTO_BACKUP_ULTIMA_FECHA: fec,
            K_AUTO_BACKUP_ULTIMA_HORA: hor,
            K_AUTO_BACKUP_ESTADO: estado,
            K_AUTO_BACKUP_TAMANO_KB: float(tamano_kb),
            K_AUTO_BACKUP_ERROR: err,
        }

        contenido = json.dumps(data, indent=2, ensure_ascii=False)
        _escribir_archivo_seguro(PREFERENCIAS_FILE, contenido)
        logger.info("Metadatos de auto backup guardados exitosamente (%s %s).", fec, hor)
        return True
    except Exception as e:
        logger.error("Error al guardar metadatos de auto backup: %s", e)
        return False


def debe_ejecutar_auto_backup(
    datos: dict,
    ultima_fecha_str: str | None,
    fecha_hoy_str: str,
    tiene_cambios_pendientes: bool = False,
) -> bool:
    """
    Determina si corresponde ejecutar el respaldo automático diario (función pura).

    Reglas de negocio:
    - Base vacía: colegios = datos.get(K_COLEGIOS, {}) -> si not colegios (len == 0), retorna False.
    - Primera vez: si not ultima_fecha_str, retorna True.
    - Formato fecha: parsear con datetime.strptime(..., "%d-%m-%Y").date() tanto hoy como ultima_fecha.
    - Si hoy == ultima_fecha:
      Retorna True si tiene_cambios_pendientes es True, o False si tiene_cambios_pendientes es False.
    - Si hoy < ultima_fecha (reloj atrasado):
      logger.warning("Reloj del sistema atrasado...") y retorna False.
    - Si hoy > ultima_fecha:
      Retorna True.
    """
    if not isinstance(datos, dict):
        return False

    colegios = datos.get(K_COLEGIOS, {})
    if not colegios or len(colegios) == 0:
        return False

    if not ultima_fecha_str:
        return True

    try:
        hoy = datetime.strptime(fecha_hoy_str, "%d-%m-%Y").date()
        ultima_fecha = datetime.strptime(ultima_fecha_str, "%d-%m-%Y").date()
    except (ValueError, TypeError) as e:
        logger.warning(
            "Error al parsear fechas en debe_ejecutar_auto_backup (hoy='%s', ultima='%s'): %s",
            fecha_hoy_str,
            ultima_fecha_str,
            e,
        )
        return True

    if hoy == ultima_fecha:
        return bool(tiene_cambios_pendientes)

    if hoy < ultima_fecha:
        logger.warning(
            "Reloj del sistema atrasado (hoy: %s < ultima_fecha: %s). Omitiendo auto backup.",
            fecha_hoy_str,
            ultima_fecha_str,
        )
        return False

    # hoy > ultima_fecha
    return True


def guardar_archivo_auto_backup(ruta_destino: Path, datos: dict) -> tuple[bool, float, str | None]:
    """
    Escribe el archivo de respaldo automático de forma atómica y segura.
    Genera copia de contingencia .bak si el archivo ya existía previamente.

    Retorna:
        tuple[bool, float, str | None]: (éxito, tamano_kb, error_msg)
    """
    try:
        ruta_destino.parent.mkdir(parents=True, exist_ok=True)
        ruta_bak = ruta_destino.with_name(AUTO_BACKUP_BAK_FILENAME)
        if ruta_destino.exists():
            try:
                shutil.copy2(str(ruta_destino), str(ruta_bak))
            except OSError as e:
                logger.warning("No se pudo crear copia de contingencia .bak '%s': %s", ruta_bak, e)

        contenido = json.dumps(datos, indent=2, ensure_ascii=False)
        _escribir_archivo_seguro(ruta_destino, contenido)
        tamano_kb = round(ruta_destino.stat().st_size / 1024, 2)
        return True, tamano_kb, None
    except Exception as e:
        logger.error("Error al guardar archivo de auto backup en '%s': %s", ruta_destino, e)
        return False, 0.0, str(e)


def leer_ultima_version_novedades() -> str | None:
    """
    Lee de PREFERENCIAS_FILE la última versión cuyo cartel de novedades ya fue visto.
    Retorna None si nunca se registró (usuario previo a SPEC-036 o primer inicio).
    """
    if not PREFERENCIAS_FILE.exists():
        return None
    try:
        with open(PREFERENCIAS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            val = data.get(K_ULTIMA_VERSION_NOVEDADES)
            if isinstance(val, str) and val.strip():
                return val.strip()
    except Exception as e:
        logger.warning("Error al leer versión de novedades vistas: %s", e)
    return None


def guardar_ultima_version_novedades(version: str) -> bool:
    """
    Persiste de forma atómica la versión de novedades vista en PREFERENCIAS_FILE,
    preservando 'tema', 'auto_backup' y demás preferencias del usuario.
    """
    ver = (version or "").strip()
    if not ver:
        return False
    try:
        data: dict = {}
        if PREFERENCIAS_FILE.exists():
            try:
                with open(PREFERENCIAS_FILE, "r", encoding="utf-8") as f:
                    contenido_actual = json.load(f)
                if isinstance(contenido_actual, dict):
                    data = contenido_actual
            except Exception:
                data = {}
        data[K_ULTIMA_VERSION_NOVEDADES] = ver
        contenido = json.dumps(data, indent=2, ensure_ascii=False)
        _escribir_archivo_seguro(PREFERENCIAS_FILE, contenido)
        return True
    except Exception as e:
        logger.error("Error al guardar versión de novedades vistas: %s", e)
        return False


def leer_estado_calificacion_app() -> dict:
    """
    Lee de PREFERENCIAS_FILE el estado persistente del aviso de calificación en Play Store.
    Retorna un diccionario normalizado si no existe o está incompleto.
    """
    default: dict = {
        "calificado": False,
        "aperturas": 0,
        "primera_fecha": None,
        "ultimo_aviso_fecha": None,
    }
    if not PREFERENCIAS_FILE.exists():
        return default
    try:
        with open(PREFERENCIAS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            raw = data.get(K_CALIFICACION_APP)
            if isinstance(raw, dict):
                aperturas = raw.get("aperturas", 0)
                try:
                    aperturas_int = max(0, int(aperturas))
                except (TypeError, ValueError):
                    aperturas_int = 0
                primera_fecha = raw.get("primera_fecha")
                ultimo_aviso = raw.get("ultimo_aviso_fecha")
                return {
                    "calificado": bool(raw.get("calificado", False)),
                    "aperturas": aperturas_int,
                    "primera_fecha": primera_fecha if isinstance(primera_fecha, str) and primera_fecha.strip() else None,
                    "ultimo_aviso_fecha": ultimo_aviso if isinstance(ultimo_aviso, str) and ultimo_aviso.strip() else None,
                }
    except Exception as e:
        logger.warning("Error al leer estado de calificación de la app: %s", e)
    return default


def guardar_estado_calificacion_app(estado: dict) -> bool:
    """
    Persiste de forma atómica el estado del aviso de calificación en PREFERENCIAS_FILE,
    preservando 'tema', 'auto_backup', novedades y demás preferencias del usuario.
    """
    if not isinstance(estado, dict):
        return False
    try:
        data: dict = {}
        if PREFERENCIAS_FILE.exists():
            try:
                with open(PREFERENCIAS_FILE, "r", encoding="utf-8") as f:
                    contenido_actual = json.load(f)
                if isinstance(contenido_actual, dict):
                    data = contenido_actual
            except Exception:
                data = {}
        data[K_CALIFICACION_APP] = {
            "calificado": bool(estado.get("calificado", False)),
            "aperturas": max(0, int(estado.get("aperturas", 0))),
            "primera_fecha": estado.get("primera_fecha"),
            "ultimo_aviso_fecha": estado.get("ultimo_aviso_fecha"),
        }
        contenido = json.dumps(data, indent=2, ensure_ascii=False)
        _escribir_archivo_seguro(PREFERENCIAS_FILE, contenido)
        return True
    except Exception as e:
        logger.error("Error al guardar estado de calificación de la app: %s", e)
        return False
