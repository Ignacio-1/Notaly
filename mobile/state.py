"""
Módulo de estado global para la aplicación móvil Notaly.
Centraliza la lógica de persistencia, navegación y manipulación de datos.
"""

import os
import json
import math
import random
import re
import copy
import shutil
from datetime import datetime, date, timedelta
import logging
from pathlib import Path
from typing import Callable, Any

import threading
import time

from core import gestor_datos
from core import gestor_planillas
from core.constants import (
    K_COLEGIOS,
    K_CURSOS,
    K_ALUMNOS,
    K_NOMBRE,
    K_DIRECCION,
    K_HORARIOS,
    K_HORARIO,
    K_CLASES,
    K_TEMA,
    K_TRIMESTRES,
    K_PRINCIPALES,
    K_EXTRAS,
    K_RECUPERATORIO,
    K_NOMBRES_COLUMNAS,
    K_ASISTENCIAS,
    NOMBRES_TRIMESTRES,
    NOMBRES_COLUMNAS_DEFAULT,
    ESTADO_PRESENTE,
    ESTADO_AUSENTE,
    ESTADO_TARDE,
    ESTADO_JUSTIFICADO,
    ESTADOS_ASISTENCIA,
    NUM_PRINCIPALES,
    NUM_EXTRAS,
    K_REGIMEN,
    K_DESAPRUEBA_HASTA,
    K_USAR_RECUPERATORIO,
    K_USAR_REDONDEO,
    K_MODO_REDONDEO_PERIODO,
    K_MODO_REDONDEO_ANUAL,
    REDONDEO_ENTERO,
    REGIMEN_TRIMESTRAL,
    REGIMEN_CUATRIMESTRAL,
    DESAPRUEBA_HASTA_DEFAULT,
    MIN_NOTAS_PERIODO,
    MAX_NOTAS_PERIODO,
    DEFAULT_NOTAS_PERIODO,
    TRIM_3,
    VERSION_NOVEDADES_ACTUAL,
    CALIFICACION_MIN_APERTURAS,
    CALIFICACION_MIN_DIAS_USO,
    CALIFICACION_COOLDOWN_DIAS,
    CALIFICACION_PROBABILIDAD,
    crear_nombres_columnas_default,
    crear_trimestre_vacio,
    crear_trimestres_vacios,
    normalizar_regimen,
    normalizar_desaprueba_hasta,
    normalizar_usar_recuperatorio,
    normalizar_usar_redondeo,
    normalizar_modo_redondeo,
    obtener_claves_periodos,
    obtener_notas_periodo_ordenadas,
    aplicar_notas_periodo_ordenadas,
    K_COMPORTAMIENTOS,
    K_FECHA,
    K_TIPO,
    K_SUBTIPO,
    K_OBSERVACION,
    COMPORTAMIENTO_POSITIVO,
    COMPORTAMIENTO_REGULAR,
    COMPORTAMIENTO_NEGATIVO,
    SUBTIPO_MERITORIA,
    SUBTIPO_EJEMPLAR,
    SUBTIPO_REGULAR,
    SUBTIPO_INADECUADO,
    SUBTIPO_GRAVE,
    FORMATO_FECHA,
    FORMATO_HORA,
    FORMATO_FECHA_HORA,
    formatear_fecha,
    parsear_fecha_para_orden,
    K_TRABAJOS_GRUPO,
    K_GRUPOS,
    K_INTEGRANTES,
    K_NOTA_GRUPO,
    K_TEMAS,
    K_CON_TEMAS,
    K_PERIODOS_INTENSIFICACION,
    INTENSIF_ASIST_PRESENTE,
    INTENSIF_ASIST_AUSENTE,
    INTENSIF_RES_PENDIENTE,
)
from core.intensificacion import (
    calcular_estadisticas_intensificacion_colegio,
    calcular_estadisticas_intensificacion_curso,
    calcular_resultado_evaluacion,
    obtener_alumnos_desaprobados_anual,
    obtener_candidatos_importacion,
    obtener_nombre_alumno_intensificacion,
    resumen_conteo_intensificacion_curso,
    tiene_datos_intensificacion_colegio,
    tiene_datos_intensificacion_curso,
    validar_fecha_intensificacion,
    validar_nota_intensificacion,
)
from core.calculos import (
    procesar_calificaciones_alumno,
    resumen_asistencia_dia,
    resumen_asistencia_curso,
    obtener_estadisticas_curso,
    obtener_estadisticas_colegio,
    procesar_estadisticas_comportamiento,
    obtener_estadisticas_asistencia_curso,
    obtener_estadisticas_asistencia_colegio,
)
from mobile.theme import ThemeTokens, get_tokens

logger = logging.getLogger(__name__)

_REGEX_FECHA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _es_fecha_iso_valida(fecha_str: str) -> bool:
    """Valida que la cadena cumpla estrictamente con el formato ISO 'YYYY-MM-DD' y fecha de calendario válida."""
    if not isinstance(fecha_str, str) or not _REGEX_FECHA_ISO.match(fecha_str):
        return False
    try:
        y, m, d = (int(x) for x in fecha_str.split("-"))
        date(y, m, d)
        return True
    except Exception:
        return False


class AppState:
    """Manejador de estado global y reactivo para la versión móvil."""

    def __init__(self, on_change: Callable[[], None] | None = None, data_path: str | None = None):
        self.on_change = on_change
        self.on_backup_restored: Callable[[], None] | None = None
        self.data_path = data_path or gestor_datos.leer_ruta_config() or gestor_datos.obtener_ruta_datos_por_defecto()
        self.data: dict = {K_COLEGIOS: {}}

        # Estado de navegación
        self.current_screen = "colegios"  # "colegios", "cursos", "notas", "asistencias", "estadisticas"
        self.origen_pantalla: str = "colegios"
        self.estadisticas_nivel: str = "colegio"  # "colegio" o "curso"
        self.estadisticas_periodo: int = 0  # 0: 1° Trim, 1: 2° Trim, 2: 3° Trim, 3: Resumen Anual
        self.selected_colegio: str | None = None
        self.selected_curso: str | None = None
        self.selected_alumno_id: str | None = None
        self.pending_alumno_focus: bool = False
        self.active_trimestre: int = 0  # 0: 1° Trim, 1: 2° Trim, 2: 3° Trim, 3: Resumen Anual
        self.asistencia_fecha: str = datetime.now().strftime("%Y-%m-%d")
        self.footer_tab: str = "inicio"  # "inicio", "planillas", "estadisticas"
        self.curso_roster_version: int = 0

        # Filtros de asistencia en estadísticas (SPEC-022 / REQ-EVT-001 / REQ-EVT-002)
        self.estadisticas_asistencia_fecha_desde: str | None = None
        self.estadisticas_asistencia_fecha_hasta: str | None = None
        self.estadisticas_asistencia_todas_fechas: bool = True
        self.estadisticas_intensif_periodo_id: str = "todos"

        # Pila LIFO de historial de navegación (SPEC-020 / PLAN-020)
        self.navigation_history: list[dict] = []
        self.MAX_HISTORY_DEPTH: int = 30

        # Filtros de búsqueda
        self.search_query_colegios: str = ""
        self.search_query_cursos: str = ""

        # Control de cambios pendientes
        self.has_unsaved_changes: bool = False
        self.has_unsaved_asistencias: bool = False

        # Sistema de Auto-Guardado Reactivo Asíncrono con Debounce
        self.save_status: str = "saved"  # "saved", "saving", "idle"
        self.on_save_status_change: Callable[[str], None] | None = None
        self._debounce_timer: threading.Timer | None = None
        self._save_lock: threading.Lock = threading.Lock()
        self._pending_save_event: threading.Event = threading.Event()

        # Preferencia de tema visual (Claro / Oscuro)
        self.theme_mode: str = gestor_datos.leer_preferencia_tema()

        # Sistema de Respaldo Automático Diario Local (SPEC-015)
        self._auto_backup_lock: threading.Lock = threading.Lock()
        self._is_auto_backing_up: bool = False
        self._auto_backup_thread: threading.Thread | None = None
        self._latest_auto_backup_path: Path | None = None

        # Cargar datos iniciales
        self.load_data()

    @property
    def is_dark_mode(self) -> bool:
        """Indica si el modo oscuro está activo."""
        return self.theme_mode == "dark"

    @property
    def tokens(self) -> ThemeTokens:
        """Retorna el conjunto de tokens de diseño semánticos del tema activo."""
        return get_tokens(self.theme_mode)

    def toggle_theme(self) -> str:
        """
        Alterna el tema visual entre 'light' y 'dark'.
        Asegura el volcado previo de cualquier cambio pendiente en debounce
        antes de realizar la conmutación y persistir la nueva preferencia.
        """
        if self.has_unsaved_changes or self.has_unsaved_asistencias:
            self.flush_auto_save()

        self.theme_mode = "dark" if self.theme_mode == "light" else "light"
        gestor_datos.guardar_preferencia_tema(self.theme_mode)
        return self.theme_mode

    def set_save_status(self, status: str):
        """Actualiza el estado de persistencia y notifica a los oyentes de la UI."""
        self.save_status = status
        if self.on_save_status_change:
            try:
                self.on_save_status_change(status)
            except Exception as e:
                logger.error("Error al notificar on_save_status_change: %s", e)

    def trigger_auto_save(self, delay: float = 0.3):
        """
        Programa un guardado asíncrono con debounce (retraso en segundos).
        Cancela cualquier temporizador previo si entran nuevos cambios.
        """
        self.has_unsaved_changes = True
        self.has_unsaved_asistencias = True
        self.set_save_status("saving")

        with self._save_lock:
            if self._debounce_timer is not None:
                self._debounce_timer.cancel()
                self._debounce_timer = None

            def _background_save_worker():
                self._execute_save_to_disk()

            self._debounce_timer = threading.Timer(delay, _background_save_worker)
            self._debounce_timer.daemon = True
            self._debounce_timer.start()

    def flush_auto_save(self) -> bool:
        """
        Fuerza la persistencia inmediata de cualquier cambio pendiente en memoria.
        Cancela temporizadores activos de debounce y ejecuta la escritura sincrónica.
        """
        with self._save_lock:
            if self._debounce_timer is not None:
                self._debounce_timer.cancel()
                self._debounce_timer = None

        if self.has_unsaved_changes or self.has_unsaved_asistencias:
            return self._execute_save_to_disk()
        return True

    def _execute_save_to_disk(self) -> bool:
        """Persiste de forma atómica en disco y actualiza el estado visual."""
        try:
            gestor_datos.guardar_datos(self.data_path, self.data)
            self.has_unsaved_changes = False
            self.has_unsaved_asistencias = False
            self.set_save_status("saved")
            self.notify()
            if "PYTEST_CURRENT_TEST" not in os.environ:
                self.verificar_y_ejecutar_auto_backup_en_background(tiene_cambios_recientes=True)
            return True
        except Exception as e:
            logger.error("Error al persistir datos automáticamente: %s", e)
            self.set_save_status("saved")
            return False

    def notify(self):
        """Notifica a la interfaz que el estado ha cambiado para refrescar la UI."""
        if self.on_change:
            self.on_change()

    def load_data(self, path: str | None = None):
        """Carga los datos desde el archivo especificado o por defecto."""
        with self._save_lock:
            if self._debounce_timer is not None:
                self._debounce_timer.cancel()
                self._debounce_timer = None
        if path:
            self.data_path = path
            gestor_datos.escribir_ruta_config(path)
        self.data = gestor_datos.cargar_datos(self.data_path)
        self.curso_roster_version += 1
        self.has_unsaved_changes = False
        self.has_unsaved_asistencias = False
        self.set_save_status("saved")
        self.notify()
        if "PYTEST_CURRENT_TEST" not in os.environ:
            self.verificar_y_ejecutar_auto_backup_en_background(tiene_cambios_recientes=False)

    def save_data(self) -> bool:
        """Guarda los datos en disco de forma segura e inmediata."""
        with self._save_lock:
            if self._debounce_timer is not None:
                self._debounce_timer.cancel()
                self._debounce_timer = None
        return self._execute_save_to_disk()

    @property
    def colegio_activo(self) -> str | None:
        """Alias para el colegio seleccionado actual."""
        return self.selected_colegio

    @colegio_activo.setter
    def colegio_activo(self, valor: str | None):
        self.selected_colegio = valor

    @property
    def curso_activo(self) -> str | None:
        """Alias para el curso seleccionado actual."""
        return self.selected_curso

    @curso_activo.setter
    def curso_activo(self, valor: str | None):
        self.selected_curso = valor

    # =========================================================================
    # --- GESTIÓN DE HISTORIAL DE NAVEGACIÓN LIFO (SPEC-020) ---
    # =========================================================================

    def push_history(self, screen: str | None = None) -> None:
        """
        Captura el estado docente activo saliente en la pila cronológica LIFO.
        Evita apilar si el último cuadro es idéntico al actual y trunca la base
        si se excede MAX_HISTORY_DEPTH (30 cuadros).
        """
        frame = {
            "screen": screen if screen is not None else self.current_screen,
            "selected_colegio": self.selected_colegio,
            "selected_curso": self.selected_curso,
            "selected_alumno_id": self.selected_alumno_id,
            "footer_tab": self.footer_tab,
            "active_trimestre": self.active_trimestre,
            "asistencia_fecha": self.asistencia_fecha,
            "estadisticas_nivel": self.estadisticas_nivel,
            "estadisticas_periodo": self.estadisticas_periodo,
            "origen_pantalla": self.origen_pantalla,
        }

        if self.navigation_history and self.navigation_history[-1] == frame:
            return

        if len(self.navigation_history) >= self.MAX_HISTORY_DEPTH:
            self.navigation_history.pop(0)

        self.navigation_history.append(frame)

    def pop_history(self) -> dict | None:
        """
        Extrae y restaura el último cuadro de la pila LIFO.
        Aplica fallback defensivo si la entidad referenciada (colegio o curso)
        ya no existe en self.data, restableciendo el contexto docente.
        Retorna el cuadro restaurado o None si la pila está vacía.
        """
        if not self.navigation_history:
            return None

        frame = self.navigation_history.pop()

        # Fallback defensivo ante entidades eliminadas
        colegios_existentes = self.data.get(K_COLEGIOS, {})
        col = frame.get("selected_colegio")
        cur = frame.get("selected_curso")

        if col and col not in colegios_existentes:
            frame["screen"] = "colegios"
            frame["selected_colegio"] = None
            frame["selected_curso"] = None
            frame["selected_alumno_id"] = None
        elif col and cur:
            cursos_existentes = colegios_existentes.get(col, {}).get(K_CURSOS, {})
            if cur not in cursos_existentes:
                frame["screen"] = "cursos"
                frame["selected_curso"] = None
                frame["selected_alumno_id"] = None
        elif col and not cur and frame.get("screen") in ("notas", "asistencias", "grupos", "intensificacion"):
            if col in colegios_existentes:
                frame["screen"] = "cursos"
                frame["selected_curso"] = None
                frame["selected_alumno_id"] = None
            else:
                frame["screen"] = "colegios"
                frame["selected_colegio"] = None
                frame["selected_curso"] = None
                frame["selected_alumno_id"] = None

        # Restaurar variables de AppState
        self.current_screen = frame["screen"]
        self.selected_colegio = frame.get("selected_colegio")
        self.selected_curso = frame.get("selected_curso")
        self.selected_alumno_id = frame.get("selected_alumno_id")
        if "footer_tab" in frame:
            self.footer_tab = frame["footer_tab"]
        if "active_trimestre" in frame:
            self.active_trimestre = frame["active_trimestre"]
        if "asistencia_fecha" in frame:
            self.asistencia_fecha = frame["asistencia_fecha"]
        if "estadisticas_nivel" in frame:
            self.estadisticas_nivel = frame["estadisticas_nivel"]
        if "estadisticas_periodo" in frame:
            self.estadisticas_periodo = frame["estadisticas_periodo"]
        if "origen_pantalla" in frame:
            self.origen_pantalla = frame["origen_pantalla"]

        return frame

    def can_pop(self) -> bool:
        """Indica si existen cuadros previos en la pila de navegación."""
        return len(self.navigation_history) > 0

    def clear_history(self) -> None:
        """Vacía completamente la pila de navegación."""
        self.navigation_history = []

    def peek_history(self) -> dict | None:
        """Consulta el cuadro superior sin extraerlo, o None si está vacía."""
        if not self.navigation_history:
            return None
        return self.navigation_history[-1]

    def buscar_global(self, query: str, limite: int = 15) -> list[dict]:
        """
        Ejecuta la búsqueda predictiva transversal sobre toda la estructura de datos.
        Localiza colegios, cursos y alumnos.
        """
        return gestor_datos.buscar_entidad_global(
            query=query,
            datos=self.data,
            solo_alumnos=False,
            limite=limite,
        )

    def seleccionar_resultado_busqueda(
        self,
        resultado: dict,
        on_navigate: Callable[[str], None] | None = None,
    ):
        """
        Maneja la selección de una entidad desde el buscador global.
        Guarda el cuadro saliente antes de cambiar contexto y delega en `on_navigate`
        sin sobrescribir prematuramente `current_screen` (B4).
        """
        tipo = resultado.get("tipo")
        colegio = resultado.get("colegio")
        curso = resultado.get("curso")
        alumno_id = resultado.get("id")

        destino: str | None = None
        if tipo == "colegio":
            destino = "cursos"
        elif tipo == "curso":
            destino = "notas"
        elif tipo == "alumno":
            destino = "notas"

        if not destino:
            return

        if on_navigate:
            self.push_history()

        if tipo == "colegio":
            self.selected_colegio = colegio
            self.selected_curso = None
            self.search_query_cursos = ""
            self.selected_alumno_id = None
            self.pending_alumno_focus = False
        elif tipo == "curso":
            self.selected_colegio = colegio
            self.selected_curso = curso
            self.selected_alumno_id = None
            self.pending_alumno_focus = False
        elif tipo == "alumno":
            self.selected_colegio = colegio
            self.selected_curso = curso
            self.selected_alumno_id = str(alumno_id) if alumno_id is not None else None
            self.pending_alumno_focus = alumno_id is not None

        if on_navigate:
            on_navigate(destino)
        else:
            self.current_screen = destino
            self.notify()

    # =========================================================================
    # --- GESTIÓN DE COLEGIOS ---
    # =========================================================================

    def get_colegios(self) -> list[str]:
        """Retorna la lista de nombres de colegios (filtrados por búsqueda si existe)."""
        colegios = list(self.data.get(K_COLEGIOS, {}).keys())
        if self.search_query_colegios.strip():
            query = self.search_query_colegios.strip().lower()
            colegios = [c for c in colegios if query in c.lower()]
        return sorted(colegios)

    def get_regimen_colegio(self, nombre: str | None = None) -> str:
        """Retorna el régimen institucional ('trimestral' o 'cuatrimestral'). Default legacy: 'trimestral'."""
        col = nombre or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return REGIMEN_TRIMESTRAL
        return normalizar_regimen(self.data[K_COLEGIOS][col].get(K_REGIMEN))

    def get_desaprueba_hasta_colegio(self, nombre: str | None = None) -> int:
        """Retorna el umbral de desaprobación por defecto del colegio (1..9, default 5)."""
        col = nombre or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return DESAPRUEBA_HASTA_DEFAULT
        return normalizar_desaprueba_hasta(self.data[K_COLEGIOS][col].get(K_DESAPRUEBA_HASTA))

    def get_usar_redondeo_colegio(self, nombre: str | None = None) -> bool:
        """Retorna la sugerencia de redondeo automático del colegio (default True)."""
        return self.get_modo_redondeo_periodo_colegio(nombre) == REDONDEO_ENTERO

    def get_modo_redondeo_periodo_colegio(self, nombre: str | None = None) -> str:
        """Retorna el modo de redondeo sugerido del colegio para períodos ('entero'|'exacto'|'tercios')."""
        col = nombre or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return REDONDEO_ENTERO
        col_dict = self.data[K_COLEGIOS][col]
        return normalizar_modo_redondeo(
            col_dict.get(K_MODO_REDONDEO_PERIODO),
            usar_redondeo=col_dict.get(K_USAR_REDONDEO, True),
            default=REDONDEO_ENTERO,
        )

    def get_modo_redondeo_anual_colegio(self, nombre: str | None = None) -> str:
        """Retorna el modo de redondeo sugerido del colegio para el promedio anual."""
        col = nombre or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return REDONDEO_ENTERO
        col_dict = self.data[K_COLEGIOS][col]
        per_default = self.get_modo_redondeo_periodo_colegio(col)
        return normalizar_modo_redondeo(col_dict.get(K_MODO_REDONDEO_ANUAL), default=per_default)

    def contar_notas_tercer_trimestre_colegio(self, nombre: str | None = None) -> int:
        """Cuenta cuántos alumnos del colegio tienen al menos una nota cargada en el 3° Trimestre."""
        col = nombre or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return 0
        total = 0
        cursos_dict = self.data[K_COLEGIOS][col].get(K_CURSOS, {}) or {}
        for cur_data in cursos_dict.values():
            if not isinstance(cur_data, dict):
                continue
            for al_data in (cur_data.get(K_ALUMNOS, {}) or {}).values():
                if not isinstance(al_data, dict):
                    continue
                t3 = (al_data.get(K_TRIMESTRES, {}) or {}).get(TRIM_3, {}) or {}
                princ = t3.get(K_PRINCIPALES) or []
                ext = t3.get(K_EXTRAS) or []
                rec = t3.get(K_RECUPERATORIO)
                if any(v is not None for v in princ) or any(v is not None for v in ext) or rec is not None:
                    total += 1
        return total

    def add_colegio(
        self,
        nombre: str,
        direccion: str = "",
        horarios: str = "",
        *,
        regimen: str = REGIMEN_TRIMESTRAL,
        desaprueba_hasta: int = DESAPRUEBA_HASTA_DEFAULT,
        usar_redondeo: bool = True,
        modo_redondeo_periodo: str | None = None,
        modo_redondeo_anual: str | None = None,
    ) -> tuple[bool, str]:
        """Crea un nuevo colegio con dirección, horarios, régimen, umbral y redondeo sugerido."""
        nombre = nombre.strip()
        if not nombre:
            return False, "El nombre del colegio no puede estar vacío."
        if nombre in self.data.setdefault(K_COLEGIOS, {}):
            return False, f"El colegio '{nombre}' ya existe."

        modo_per = normalizar_modo_redondeo(modo_redondeo_periodo, usar_redondeo=usar_redondeo)
        modo_anu = normalizar_modo_redondeo(modo_redondeo_anual, default=modo_per)
        self.data[K_COLEGIOS][nombre] = {
            K_CURSOS: {},
            K_DIRECCION: (direccion or "").strip(),
            K_HORARIOS: (horarios or "").strip(),
            K_REGIMEN: normalizar_regimen(regimen),
            K_DESAPRUEBA_HASTA: normalizar_desaprueba_hasta(desaprueba_hasta),
            K_USAR_REDONDEO: modo_per == REDONDEO_ENTERO,
            K_MODO_REDONDEO_PERIODO: modo_per,
            K_MODO_REDONDEO_ANUAL: modo_anu,
        }
        self.save_data()
        return True, "Colegio creado exitosamente."

    def update_colegio(
        self,
        nombre_actual: str,
        nuevo_nombre: str,
        direccion: str = "",
        horarios: str = "",
        *,
        regimen: str | None = None,
        desaprueba_hasta: int | None = None,
        usar_redondeo: bool | None = None,
        modo_redondeo_periodo: str | None = None,
        modo_redondeo_anual: str | None = None,
    ) -> tuple[bool, str]:
        """
        Actualiza el nombre, dirección, horarios, régimen y umbral default de un colegio.
        Cambiar el régimen NUNCA borra las notas del 3° trimestre (quedan resguardadas ocultas).
        """
        nombre_actual = (nombre_actual or "").strip()
        nuevo_nombre = (nuevo_nombre or "").strip()
        direccion = (direccion or "").strip()
        horarios = (horarios or "").strip()

        if not nombre_actual or nombre_actual not in self.data.get(K_COLEGIOS, {}):
            return False, "El colegio especificado no existe."
        if not nuevo_nombre:
            return False, "El nombre no puede estar vacío."

        # Validar colisión de nombre si cambia (insensible a mayúsculas/minúsculas)
        if nuevo_nombre.lower() != nombre_actual.lower():
            nombres_existentes = {k.lower(): k for k in self.data[K_COLEGIOS].keys()}
            if nuevo_nombre.lower() in nombres_existentes:
                return False, f"Ya existe un colegio con el nombre '{nuevo_nombre}'."

        col_dict = self.data[K_COLEGIOS][nombre_actual]
        col_dict[K_DIRECCION] = direccion
        col_dict[K_HORARIOS] = horarios
        if regimen is not None:
            reg_norm = normalizar_regimen(regimen)
            col_dict[K_REGIMEN] = reg_norm
            if reg_norm == REGIMEN_CUATRIMESTRAL and self.selected_colegio in (nombre_actual, nuevo_nombre):
                if self.active_trimestre == 2:
                    self.active_trimestre = 0
                if self.estadisticas_periodo == 2:
                    self.estadisticas_periodo = 0
        if desaprueba_hasta is not None:
            col_dict[K_DESAPRUEBA_HASTA] = normalizar_desaprueba_hasta(desaprueba_hasta)
        if modo_redondeo_periodo is not None:
            modo_per = normalizar_modo_redondeo(modo_redondeo_periodo)
            col_dict[K_MODO_REDONDEO_PERIODO] = modo_per
            col_dict[K_USAR_REDONDEO] = modo_per == REDONDEO_ENTERO
        elif usar_redondeo is not None:
            usar_red = normalizar_usar_redondeo(usar_redondeo, default=True)
            col_dict[K_USAR_REDONDEO] = usar_red
            col_dict[K_MODO_REDONDEO_PERIODO] = normalizar_modo_redondeo(usar_red)
        if modo_redondeo_anual is not None:
            col_dict[K_MODO_REDONDEO_ANUAL] = normalizar_modo_redondeo(modo_redondeo_anual)

        # Si cambió el nombre (incluso por diferencias de mayúsculas/minúsculas o palabras distintas)
        if nuevo_nombre != nombre_actual:
            self.data[K_COLEGIOS][nuevo_nombre] = self.data[K_COLEGIOS].pop(nombre_actual)
            if self.selected_colegio == nombre_actual:
                self.selected_colegio = nuevo_nombre

        self.curso_roster_version += 1
        self.save_data()
        self.notify()
        return True, "Colegio actualizado exitosamente."

    def get_colegio_data(self, nombre: str | None = None) -> dict:
        """Retorna un diccionario con los datos del colegio especificado (o el seleccionado)."""
        col = nombre or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return {}
        col_dict = self.data[K_COLEGIOS][col]
        modo_per = self.get_modo_redondeo_periodo_colegio(col)
        modo_anu = self.get_modo_redondeo_anual_colegio(col)
        return {
            K_NOMBRE: col,
            K_DIRECCION: col_dict.get(K_DIRECCION, ""),
            K_HORARIOS: col_dict.get(K_HORARIOS, ""),
            K_REGIMEN: normalizar_regimen(col_dict.get(K_REGIMEN)),
            K_DESAPRUEBA_HASTA: normalizar_desaprueba_hasta(col_dict.get(K_DESAPRUEBA_HASTA)),
            K_USAR_REDONDEO: modo_per == REDONDEO_ENTERO,
            K_MODO_REDONDEO_PERIODO: modo_per,
            K_MODO_REDONDEO_ANUAL: modo_anu,
            K_CURSOS: col_dict.get(K_CURSOS, {}),
        }

    def rename_colegio(self, nombre_viejo: str, nombre_nuevo: str) -> tuple[bool, str]:
        """Renombra un colegio existente."""
        nombre_nuevo = nombre_nuevo.strip()
        if not nombre_nuevo:
            return False, "El nombre no puede estar vacío."
        if nombre_viejo == nombre_nuevo:
            return True, ""
        if nombre_nuevo in self.data[K_COLEGIOS]:
            return False, f"Ya existe un colegio con el nombre '{nombre_nuevo}'."

        self.data[K_COLEGIOS][nombre_nuevo] = self.data[K_COLEGIOS].pop(nombre_viejo)
        if self.selected_colegio == nombre_viejo:
            self.selected_colegio = nombre_nuevo
        self.save_data()
        return True, "Colegio renombrado exitosamente."

    def delete_colegio(self, nombre: str) -> tuple[bool, str]:
        """Elimina un colegio."""
        if nombre in self.data.get(K_COLEGIOS, {}):
            del self.data[K_COLEGIOS][nombre]
            if self.selected_colegio == nombre:
                self.selected_colegio = None
                self.selected_curso = None
            self.save_data()
            return True, "Colegio eliminado exitosamente."
        return False, "El colegio no existe."

    # =========================================================================
    # --- GESTIÓN DE CURSOS ---
    # =========================================================================

    def get_cursos(self, nombre_colegio: str | None = None) -> list[str]:
        """Retorna la lista de cursos del colegio activo."""
        colegio = nombre_colegio or self.selected_colegio
        if not colegio or colegio not in self.data.get(K_COLEGIOS, {}):
            return []
        cursos = list(self.data[K_COLEGIOS][colegio].get(K_CURSOS, {}).keys())
        if self.search_query_cursos.strip():
            query = self.search_query_cursos.strip().lower()
            cursos = [c for c in cursos if query in c.lower()]
        return sorted(cursos)

    def add_curso(
        self,
        nombre_colegio: str,
        nombre_curso: str,
        cantidad_alumnos: int = 0,
        horario: str = "",
        *,
        cantidad_notas: int = DEFAULT_NOTAS_PERIODO,
        desaprueba_hasta: int | None = None,
        usar_recuperatorio: bool = True,
        usar_redondeo: bool | None = None,
        modo_redondeo_periodo: str | None = None,
        modo_redondeo_anual: str | None = None,
    ) -> tuple[bool, str]:
        """
        Crea un nuevo curso dentro de un colegio con cantidad inicial de alumnos, horario,
        cantidad inicial de notas por período (1..8), umbral de desaprobación (heredado del
        colegio si se omite) y bandera opcional de recuperatorio.
        """
        nombre_curso = nombre_curso.strip()
        if not nombre_curso:
            return False, "El nombre del curso no puede estar vacío."

        if not isinstance(cantidad_alumnos, int) or isinstance(cantidad_alumnos, bool):
            try:
                if isinstance(cantidad_alumnos, float) and not cantidad_alumnos.is_integer():
                    return False, "La cantidad de alumnos debe ser un número entero."
                cantidad_alumnos = int(cantidad_alumnos)
            except Exception:
                return False, "La cantidad de alumnos debe ser un número entero."
        if cantidad_alumnos < 0:
            return False, "La cantidad de alumnos no puede ser negativa."

        try:
            n_notas = int(cantidad_notas)
        except (ValueError, TypeError):
            n_notas = DEFAULT_NOTAS_PERIODO
        n_notas = max(MIN_NOTAS_PERIODO, min(MAX_NOTAS_PERIODO, n_notas))

        colegio_data = self.data.setdefault(K_COLEGIOS, {}).setdefault(nombre_colegio, {K_CURSOS: {}})
        cursos_dict = colegio_data.setdefault(K_CURSOS, {})

        if nombre_curso in cursos_dict:
            return False, f"El curso '{nombre_curso}' ya existe en este colegio."

        umbral_default_col = normalizar_desaprueba_hasta(colegio_data.get(K_DESAPRUEBA_HASTA))
        umbral_curso = (
            umbral_default_col
            if desaprueba_hasta is None
            else normalizar_desaprueba_hasta(desaprueba_hasta, default=umbral_default_col)
        )
        recup_curso = normalizar_usar_recuperatorio(usar_recuperatorio, default=True)
        modo_per_col = self.get_modo_redondeo_periodo_colegio(nombre_colegio)
        modo_anu_col = self.get_modo_redondeo_anual_colegio(nombre_colegio)
        if modo_redondeo_periodo is not None:
            modo_per_curso = normalizar_modo_redondeo(modo_redondeo_periodo, default=modo_per_col)
        elif usar_redondeo is not None:
            modo_per_curso = normalizar_modo_redondeo(usar_redondeo, default=modo_per_col)
        else:
            modo_per_curso = modo_per_col
        modo_anu_curso = (
            normalizar_modo_redondeo(modo_redondeo_anual, default=modo_per_curso)
            if modo_redondeo_anual is not None
            else (modo_anu_col if modo_redondeo_periodo is None and usar_redondeo is None else modo_per_curso)
        )
        redondeo_curso = modo_per_curso == REDONDEO_ENTERO

        alumnos_dict = {}
        if cantidad_alumnos > 0:
            alumnos_dict = {
                str(i): {
                    K_NOMBRE: "",
                    K_TRIMESTRES: crear_trimestres_vacios(num_notas=n_notas),
                }
                for i in range(1, cantidad_alumnos + 1)
            }

        cursos_dict[nombre_curso] = {
            K_ALUMNOS: alumnos_dict,
            K_ASISTENCIAS: {},
            K_NOMBRES_COLUMNAS: {
                t: crear_nombres_columnas_default(n_notas) for t in NOMBRES_TRIMESTRES
            },
            K_HORARIO: (horario or "").strip(),
            K_CLASES: {},
            K_DESAPRUEBA_HASTA: umbral_curso,
            K_USAR_RECUPERATORIO: recup_curso,
            K_USAR_REDONDEO: redondeo_curso,
            K_MODO_REDONDEO_PERIODO: modo_per_curso,
            K_MODO_REDONDEO_ANUAL: modo_anu_curso,
        }
        self.save_data()
        return True, "Curso creado exitosamente."

    def get_desaprueba_hasta_curso(self, colegio: str | None = None, curso: str | None = None) -> int:
        """Retorna el umbral de desaprobación (1..9) del curso. Default legacy: 5."""
        curso_dict = self.get_curso_data(colegio, curso)
        return normalizar_desaprueba_hasta(curso_dict.get(K_DESAPRUEBA_HASTA), default=DESAPRUEBA_HASTA_DEFAULT)

    def get_usar_recuperatorio_curso(self, colegio: str | None = None, curso: str | None = None) -> bool:
        """Indica si el curso utiliza instancia de Recuperatorio. Default legacy: True."""
        curso_dict = self.get_curso_data(colegio, curso)
        return normalizar_usar_recuperatorio(curso_dict.get(K_USAR_RECUPERATORIO), default=True)

    def get_usar_redondeo_curso(self, colegio: str | None = None, curso: str | None = None) -> bool:
        """Indica si el curso utiliza redondeo automático al entero en períodos. Default legacy: True."""
        return self.get_modo_redondeo_periodo_curso(colegio, curso) == REDONDEO_ENTERO

    def get_modo_redondeo_periodo_curso(self, colegio: str | None = None, curso: str | None = None) -> str:
        """Retorna el modo de redondeo de períodos del curso ('entero'|'exacto'|'tercios')."""
        curso_dict = self.get_curso_data(colegio, curso)
        return normalizar_modo_redondeo(
            curso_dict.get(K_MODO_REDONDEO_PERIODO),
            usar_redondeo=curso_dict.get(K_USAR_REDONDEO, True),
            default=REDONDEO_ENTERO,
        )

    def get_modo_redondeo_anual_curso(self, colegio: str | None = None, curso: str | None = None) -> str:
        """Retorna el modo de redondeo del promedio anual del curso ('entero'|'exacto'|'tercios')."""
        curso_dict = self.get_curso_data(colegio, curso)
        per_default = self.get_modo_redondeo_periodo_curso(colegio, curso)
        return normalizar_modo_redondeo(curso_dict.get(K_MODO_REDONDEO_ANUAL), default=per_default)

    def get_config_evaluativa_curso(self, colegio: str | None = None, curso: str | None = None) -> dict:
        """Retorna la configuración evaluativa consolidada del curso y su colegio."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        reg = self.get_regimen_colegio(c_col)
        claves = obtener_claves_periodos(reg)
        modo_per = self.get_modo_redondeo_periodo_curso(c_col, c_cur)
        modo_anu = self.get_modo_redondeo_anual_curso(c_col, c_cur)
        return {
            K_REGIMEN: reg,
            K_DESAPRUEBA_HASTA: self.get_desaprueba_hasta_curso(c_col, c_cur),
            K_USAR_RECUPERATORIO: self.get_usar_recuperatorio_curso(c_col, c_cur),
            K_USAR_REDONDEO: modo_per == REDONDEO_ENTERO,
            K_MODO_REDONDEO_PERIODO: modo_per,
            K_MODO_REDONDEO_ANUAL: modo_anu,
            "notas_por_periodo": {
                k: len(self.get_nombres_columnas(c_col, c_cur, k)) for k in claves
            },
        }

    def contar_notas_cargadas_curso(self, colegio: str | None = None, curso: str | None = None) -> int:
        """Cuenta cuántas calificaciones individuales (regulares o recuperatorio) hay cargadas en el curso."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return 0
        total = 0
        for al_data in (curso_dict.get(K_ALUMNOS, {}) or {}).values():
            if not isinstance(al_data, dict):
                continue
            trims = al_data.get(K_TRIMESTRES, {}) or {}
            for t_key in NOMBRES_TRIMESTRES:
                t_val = trims.get(t_key, {}) or {}
                princ = t_val.get(K_PRINCIPALES) or []
                ext = t_val.get(K_EXTRAS) or []
                total += sum(1 for v in princ if v is not None)
                total += sum(1 for v in ext if v is not None)
                if t_val.get(K_RECUPERATORIO) is not None:
                    total += 1
        return total

    def contar_notas_recuperatorio_curso(self, colegio: str | None = None, curso: str | None = None) -> int:
        """Cuenta cuántas calificaciones de recuperatorio existen cargadas en el curso."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return 0
        total = 0
        for al_data in (curso_dict.get(K_ALUMNOS, {}) or {}).values():
            if not isinstance(al_data, dict):
                continue
            trims = al_data.get(K_TRIMESTRES, {}) or {}
            for t_key in NOMBRES_TRIMESTRES:
                t_val = trims.get(t_key, {}) or {}
                if t_val.get(K_RECUPERATORIO) is not None:
                    total += 1
        return total

    def update_curso_config(
        self,
        colegio: str | None = None,
        curso: str | None = None,
        *,
        desaprueba_hasta: int | None = None,
        usar_recuperatorio: bool | None = None,
        usar_redondeo: bool | None = None,
        modo_redondeo_periodo: str | None = None,
        modo_redondeo_anual: str | None = None,
        horario: str | None = None,
    ) -> tuple[bool, str]:
        """
        Actualiza umbral de desaprobación, uso de recuperatorio, redondeo y/u horario de un curso.
        Desactivar el recuperatorio NUNCA elimina las notas de recuperatorio previas.
        """
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return False, "Curso no encontrado."
        if desaprueba_hasta is not None:
            curso_dict[K_DESAPRUEBA_HASTA] = normalizar_desaprueba_hasta(desaprueba_hasta)
        if usar_recuperatorio is not None:
            curso_dict[K_USAR_RECUPERATORIO] = normalizar_usar_recuperatorio(usar_recuperatorio, default=True)
        if modo_redondeo_periodo is not None:
            modo_per = normalizar_modo_redondeo(modo_redondeo_periodo)
            curso_dict[K_MODO_REDONDEO_PERIODO] = modo_per
            curso_dict[K_USAR_REDONDEO] = modo_per == REDONDEO_ENTERO
        elif usar_redondeo is not None:
            usar_red = normalizar_usar_redondeo(usar_redondeo, default=True)
            curso_dict[K_USAR_REDONDEO] = usar_red
            curso_dict[K_MODO_REDONDEO_PERIODO] = normalizar_modo_redondeo(usar_red)
        if modo_redondeo_anual is not None:
            curso_dict[K_MODO_REDONDEO_ANUAL] = normalizar_modo_redondeo(modo_redondeo_anual)
        if horario is not None:
            curso_dict[K_HORARIO] = (horario or "").strip()
        self.curso_roster_version += 1
        self.save_data()
        return True, "Configuración del curso actualizada."

    def rename_curso(self, nombre_colegio: str, nombre_viejo: str, nombre_nuevo: str) -> tuple[bool, str]:
        """Renombra un curso."""
        nombre_nuevo = nombre_nuevo.strip()
        if not nombre_nuevo:
            return False, "El nombre no puede estar vacío."
        if nombre_viejo == nombre_nuevo:
            return True, ""
        cursos = self.data[K_COLEGIOS][nombre_colegio][K_CURSOS]
        if nombre_nuevo in cursos:
            return False, f"Ya existe un curso llamado '{nombre_nuevo}' en este colegio."

        cursos[nombre_nuevo] = cursos.pop(nombre_viejo)
        if self.selected_curso == nombre_viejo:
            self.selected_curso = nombre_nuevo
        self.save_data()
        return True, "Curso renombrado exitosamente."

    def delete_curso(self, nombre_colegio: str, nombre_curso: str) -> tuple[bool, str]:
        """Elimina un curso de un colegio."""
        cursos = self.data.get(K_COLEGIOS, {}).get(nombre_colegio, {}).get(K_CURSOS, {})
        if nombre_curso in cursos:
            del cursos[nombre_curso]
            if self.selected_curso == nombre_curso:
                self.selected_curso = None
            self.save_data()
            return True, "Curso eliminado exitosamente."
        return False, "El curso no existe."

    def get_horario_curso(self, colegio: str | None = None, curso: str | None = None) -> str:
        """Retorna el horario en texto libre del curso especificado o activo (cadena vacía por defecto)."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        if not c_col or not c_cur:
            return ""
        curso_dict = self.get_curso_data(c_col, c_cur)
        return str(curso_dict.get(K_HORARIO, curso_dict.get("horarios", "")) or "").strip()

    def set_horario_curso(
        self,
        horario: str,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str]:
        """
        Actualiza el horario del curso. Aplica .strip().
        Si auto_save=True, dispara trigger_auto_save(delay=0.4); si False, ejecuta save_data().
        Retorna (True, 'Horario actualizado.') o (False, 'Curso no encontrado.').
        """
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return False, "Curso no encontrado."
        curso_dict[K_HORARIO] = (horario or "").strip()
        if auto_save:
            self.trigger_auto_save(delay=0.4)
        else:
            self.save_data()
        return True, "Horario actualizado."

    def get_clases_curso(self, colegio: str | None = None, curso: str | None = None) -> dict[str, dict]:
        """
        Retorna el diccionario de clases planificadas {fecha_iso: {K_TEMA: str}} del curso.
        Normaliza y asegura que siempre retorne un diccionario con valores sanitizados.
        """
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return {}
        clases = curso_dict.setdefault(K_CLASES, {})
        if not isinstance(clases, dict):
            clases = {}
            curso_dict[K_CLASES] = clases
        res = {}
        for f, c in clases.items():
            if isinstance(c, dict):
                res[f] = {K_TEMA: str(c.get(K_TEMA, "") or "").strip()}
            else:
                res[f] = {K_TEMA: str(c or "").strip()}
        return res

    def set_clase_tema(
        self,
        fecha_iso: str,
        tema: str,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str]:
        """
        Agrega o actualiza una clase planificada para la fecha indicada con el tema especificado.
        Si auto_save=True, dispara trigger_auto_save(delay=0.4); si False, ejecuta save_data().
        Retorna (True, 'Clase actualizada.') o (False, 'Curso no encontrado.').
        """
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return False, "Curso no encontrado."
        clases = curso_dict.setdefault(K_CLASES, {})
        if not isinstance(clases, dict):
            clases = {}
            curso_dict[K_CLASES] = clases
        clases[fecha_iso] = {K_TEMA: (tema or "").strip()}
        if auto_save:
            self.trigger_auto_save(delay=0.4)
        else:
            self.save_data()
        return True, "Clase actualizada."

    def delete_clase_planificada(
        self,
        fecha_iso: str,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str]:
        """
        Elimina una fecha del cronograma de clases del curso.
        Si auto_save=True, dispara trigger_auto_save(delay=0.4); si False, ejecuta save_data().
        Retorna (True, 'Clase eliminada.') o (False, 'Clase no encontrada.').
        """
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return False, "Curso no encontrado."
        clases = curso_dict.get(K_CLASES, {})
        if fecha_iso in clases:
            del clases[fecha_iso]
            if auto_save:
                self.trigger_auto_save(delay=0.4)
            else:
                self.save_data()
            return True, "Clase eliminada."
        return False, "Clase no encontrada."

    # ==========================================
    # --- Módulo de Trabajos en Grupo ---
    # ==========================================

    def get_trabajos_grupo_curso(self, colegio: str | None = None, curso: str | None = None) -> list[dict]:
        """
        Retorna la lista de trabajos en grupo del curso.
        Garantiza que la estructura sea una lista de diccionarios sanitizados.
        """
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return []
        trabajos = curso_dict.setdefault(K_TRABAJOS_GRUPO, [])
        if not isinstance(trabajos, list):
            trabajos = []
            curso_dict[K_TRABAJOS_GRUPO] = trabajos
        return trabajos

    def get_trabajo_grupo(self, trabajo_id: str, colegio: str | None = None, curso: str | None = None) -> dict | None:
        """Retorna un trabajo en grupo específico por ID o None si no existe."""
        trabajos = self.get_trabajos_grupo_curso(colegio, curso)
        for t in trabajos:
            if isinstance(t, dict) and str(t.get("id")) == str(trabajo_id):
                return t
        return None

    def create_trabajo_grupo(
        self,
        titulo: str,
        grupos_data: list[dict],
        temas: list[str] | None = None,
        con_temas: bool = False,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str, dict | None]:
        """
        Crea un nuevo trabajo en grupo para el curso.
        Retorna (True, 'Trabajo en grupo creado.', nuevo_trabajo) o (False, error, None).
        """
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return False, "Curso no encontrado.", None

        trabajos = curso_dict.setdefault(K_TRABAJOS_GRUPO, [])
        if not isinstance(trabajos, list):
            trabajos = []
            curso_dict[K_TRABAJOS_GRUPO] = trabajos

        ahora = datetime.now()
        timestamp_str = ahora.strftime("%Y%m%d_%H%M%S")
        nuevo_id = f"tg_{timestamp_str}_{len(trabajos) + 1}"
        fecha_iso = ahora.strftime("%Y-%m-%d")

        nuevo_trabajo = {
            "id": nuevo_id,
            "titulo": (titulo or f"Trabajo Grupal N° {len(trabajos) + 1}").strip(),
            K_FECHA: fecha_iso,
            K_CON_TEMAS: bool(con_temas),
            K_TEMAS: list(temas or []),
            K_GRUPOS: list(grupos_data or []),
        }

        trabajos.append(nuevo_trabajo)

        if auto_save:
            self.trigger_auto_save(delay=0.4)
        else:
            self.save_data()

        return True, "Trabajo en grupo creado.", nuevo_trabajo

    def update_grupo_trabajo(
        self,
        trabajo_id: str,
        grupo_id: str,
        nombre: str | None = None,
        tema: str | None = None,
        nota: int | float | None = None,
        observacion: str | None = None,
        integrantes: list[str] | None = None,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str]:
        """
        Actualiza los datos de un grupo específico.
        REGLA ESTRICTA DE AISLAMIENTO: La nota se guarda únicamente en grupo['nota']
        y NUNCA modifica 'trimestres' en alumnos.
        """
        trabajo = self.get_trabajo_grupo(trabajo_id, colegio, curso)
        if not trabajo:
            return False, "Trabajo no encontrado."

        grupos = trabajo.get(K_GRUPOS, [])
        grupo_target = None
        for g in grupos:
            if isinstance(g, dict) and str(g.get("id")) == str(grupo_id):
                grupo_target = g
                break

        if not grupo_target:
            return False, "Grupo no encontrado."

        if nombre is not None:
            grupo_target["nombre"] = str(nombre).strip()
        if tema is not None:
            grupo_target[K_TEMA] = str(tema).strip()
        if nota is not None:
            if nota == "" or nota is None:
                grupo_target[K_NOTA_GRUPO] = None
            else:
                try:
                    grupo_target[K_NOTA_GRUPO] = int(round(float(nota)))
                except (ValueError, TypeError):
                    grupo_target[K_NOTA_GRUPO] = None
        elif nota is None and "nota" in grupo_target and nota == "":
            grupo_target[K_NOTA_GRUPO] = None

        if observacion is not None:
            grupo_target[K_OBSERVACION] = str(observacion).strip()
        if integrantes is not None:
            grupo_target[K_INTEGRANTES] = [str(i) for i in integrantes]

        if auto_save:
            self.trigger_auto_save(delay=0.4)
        else:
            self.save_data()

        return True, "Grupo actualizado."

    def delete_trabajo_grupo(
        self,
        trabajo_id: str,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str]:
        """Elimina un trabajo en grupo completo por ID."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return False, "Curso no encontrado."

        trabajos = curso_dict.get(K_TRABAJOS_GRUPO, [])
        idx_eliminar = -1
        for i, t in enumerate(trabajos):
            if isinstance(t, dict) and str(t.get("id")) == str(trabajo_id):
                idx_eliminar = i
                break

        if idx_eliminar >= 0:
            trabajos.pop(idx_eliminar)
            if auto_save:
                self.trigger_auto_save(delay=0.4)
            else:
                self.save_data()
            return True, "Trabajo en grupo eliminado."

        return False, "Trabajo no encontrado."

    def mover_alumno_grupo(
        self,
        trabajo_id: str,
        alumno_id: str,
        grupo_destino_id: str,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str]:
        """
        Mueve a un alumno de su grupo actual a grupo_destino_id dentro del mismo trabajo.
        Si grupo_destino_id es 'none' o '', retira al alumno de su grupo actual sin agregarlo a otro.
        """
        trabajo = self.get_trabajo_grupo(trabajo_id, colegio, curso)
        if not trabajo:
            return False, "Trabajo no encontrado."

        al_str = str(alumno_id)
        grupos = trabajo.get(K_GRUPOS, [])

        # Remover de grupos existentes
        for g in grupos:
            if isinstance(g, dict):
                ints = g.get(K_INTEGRANTES, [])
                if al_str in ints:
                    ints.remove(al_str)

        # Si hay grupo destino, añadirlo
        if grupo_destino_id and grupo_destino_id != "none":
            for g in grupos:
                if isinstance(g, dict) and str(g.get("id")) == str(grupo_destino_id):
                    ints = g.setdefault(K_INTEGRANTES, [])
                    if al_str not in ints:
                        ints.append(al_str)
                    break

        if auto_save:
            self.trigger_auto_save(delay=0.4)
        else:
            self.save_data()

        return True, "Alumno reasignado."

    def add_grupo_a_trabajo(
        self,
        trabajo_id: str,
        nombre: str = "",
        tema: str = "",
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str, dict | None]:
        """Añade un nuevo grupo manual a un trabajo en grupo existente."""
        trabajo = self.get_trabajo_grupo(trabajo_id, colegio, curso)
        if not trabajo:
            return False, "Trabajo no encontrado.", None

        grupos = trabajo.setdefault(K_GRUPOS, [])
        ids_existentes = {str(g.get("id")) for g in grupos if isinstance(g, dict)}
        num = 1
        while str(num) in ids_existentes:
            num += 1
        nuevo_id = str(num)

        nuevo_grupo = {
            "id": nuevo_id,
            "nombre": (nombre or f"Grupo {nuevo_id}").strip(),
            K_TEMA: (tema or "").strip(),
            K_INTEGRANTES: [],
            K_NOTA_GRUPO: None,
            K_OBSERVACION: "",
        }
        grupos.append(nuevo_grupo)

        if auto_save:
            self.trigger_auto_save(delay=0.4)
        else:
            self.save_data()

        return True, "Grupo añadido.", nuevo_grupo

    def get_resumen_planificaciones_institucion(self, colegio: str | None = None) -> list[dict]:
        """
        Retorna un resumen estructurado de las planificaciones de todos los cursos de la institución.
        Descarta defensivamente fechas malformadas o anómalas.
        Ordena las clases en forma cronológica ascendente.
        Si el colegio es None o no existe, o no tiene cursos, retorna lista vacía [].
        """
        col = colegio or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return []

        cursos_dict = self.data[K_COLEGIOS][col].get(K_CURSOS, {})
        if not cursos_dict:
            return []

        cursos = sorted(list(cursos_dict.keys()))
        resumen = []

        from mobile.components.planificacion_dialog import format_fecha_badge

        for nom_curso in cursos:
            horario = self.get_horario_curso(col, nom_curso)
            clases_dict = self.get_clases_curso(col, nom_curso)

            # Filtrado defensivo de claves de fecha
            fechas_validas = [f for f in clases_dict.keys() if _es_fecha_iso_valida(f)]

            clases_ordenadas = []
            for fecha_iso in sorted(fechas_validas):
                clase_val = clases_dict[fecha_iso]
                tema = str(clase_val.get(K_TEMA, "") if isinstance(clase_val, dict) else clase_val or "").strip()
                clases_ordenadas.append({
                    "fecha_iso": fecha_iso,
                    "tema": tema,
                    "fecha_badge": format_fecha_badge(fecha_iso),
                })

            resumen.append({
                "curso": nom_curso,
                "horario": horario,
                "total_clases": len(clases_ordenadas),
                "clases": clases_ordenadas,
            })

        return resumen

    # =========================================================================
    # --- GESTIÓN DE ALUMNOS Y PLANILLA DE NOTAS ---
    # =========================================================================

    def get_curso_data(self, colegio: str | None = None, curso: str | None = None) -> dict:
        """Obtiene el diccionario del curso activo."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        if not c_col or not c_cur:
            return {}
        return self.data.get(K_COLEGIOS, {}).get(c_col, {}).get(K_CURSOS, {}).get(c_cur, {})

    def get_alumnos(self, colegio: str | None = None, curso: str | None = None) -> dict:
        """Retorna el diccionario de alumnos del curso ordenado por ID numérico."""
        curso_dict = self.get_curso_data(colegio, curso)
        alumnos = curso_dict.get(K_ALUMNOS, {})
        # Retornar dict ordenado por ID numérico
        return {str(k): alumnos[str(k)] for k in sorted(alumnos.keys(), key=lambda x: int(x) if x.isdigit() else 9999)}

    def _resolver_clave_trimestre(self, trimestre: str | int | None = None) -> str:
        """Resuelve un índice o nombre de período a la clave interna histórica."""
        if isinstance(trimestre, int) and 0 <= trimestre < len(NOMBRES_TRIMESTRES):
            return NOMBRES_TRIMESTRES[trimestre]
        if isinstance(trimestre, str) and trimestre in NOMBRES_TRIMESTRES:
            return trimestre
        trim_idx = self.active_trimestre if 0 <= self.active_trimestre < len(NOMBRES_TRIMESTRES) else 0
        return NOMBRES_TRIMESTRES[trim_idx]

    def get_nombres_columnas(self, colegio: str | None = None, curso: str | None = None, trimestre: str | int | None = None) -> list[str]:
        """
        Retorna los nombres de las columnas configuradas (1 a 8, por defecto 4) para el período dado.
        Soporta tanto estructura de diccionario por período como lista plana legacy.
        """
        curso_dict = self.get_curso_data(colegio, curso)
        raw_cols = curso_dict.get(K_NOMBRES_COLUMNAS)
        trim_nom = self._resolver_clave_trimestre(trimestre)

        if isinstance(raw_cols, dict):
            cols = raw_cols.get(trim_nom)
        elif isinstance(raw_cols, list) and len(raw_cols) >= MIN_NOTAS_PERIODO:
            cols = raw_cols
        else:
            cols = None

        if not isinstance(cols, list) or len(cols) < MIN_NOTAS_PERIODO:
            return list(NOMBRES_COLUMNAS_DEFAULT)

        recortadas = list(cols[:MAX_NOTAS_PERIODO])
        defaults = crear_nombres_columnas_default(len(recortadas))
        return [str(c).strip() or defaults[i] for i, c in enumerate(recortadas)]

    def set_nombres_columnas(self, nombres: list[str], colegio: str | None = None, curso: str | None = None, trimestre: str | int | None = None) -> None:
        """Actualiza los nombres (y cantidad 1..8) de las columnas del curso para el período indicado."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return

        trim_nom = self._resolver_clave_trimestre(trimestre)
        raw_cols = curso_dict.setdefault(K_NOMBRES_COLUMNAS, {})
        if not isinstance(raw_cols, dict):
            curso_dict[K_NOMBRES_COLUMNAS] = {t: list(NOMBRES_COLUMNAS_DEFAULT) for t in NOMBRES_TRIMESTRES}
            raw_cols = curso_dict[K_NOMBRES_COLUMNAS]

        lista_in = list(nombres or [])[:MAX_NOTAS_PERIODO]
        if not lista_in:
            lista_in = [NOMBRES_COLUMNAS_DEFAULT[0]]
        n_nuevo = max(MIN_NOTAS_PERIODO, min(MAX_NOTAS_PERIODO, len(lista_in)))
        defaults = crear_nombres_columnas_default(n_nuevo)
        cleaned = [str(lista_in[i]).strip() or defaults[i] for i in range(n_nuevo)]

        old_len = len(self.get_nombres_columnas(colegio, curso, trim_nom))
        raw_cols[trim_nom] = cleaned

        if n_nuevo != old_len:
            for al_data in (curso_dict.get(K_ALUMNOS, {}) or {}).values():
                if not isinstance(al_data, dict):
                    continue
                t_data = al_data.setdefault(K_TRIMESTRES, {}).setdefault(trim_nom, crear_trimestre_vacio(old_len))
                vals = obtener_notas_periodo_ordenadas(t_data, num_notas=old_len)
                if n_nuevo > len(vals):
                    vals.extend([None] * (n_nuevo - len(vals)))
                aplicar_notas_periodo_ordenadas(t_data, vals[:n_nuevo])

        self.curso_roster_version += 1
        self.has_unsaved_changes = True
        self.notify()

    def contar_alumnos_con_nota_en_columna(
        self,
        col_idx: int,
        colegio: str | None = None,
        curso: str | None = None,
        trimestre: str | int | None = None,
    ) -> int:
        """Cuenta cuántos alumnos tienen calificación cargada en la columna `col_idx` del período."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict or col_idx < 0:
            return 0
        trim_nom = self._resolver_clave_trimestre(trimestre)
        n_cols = len(self.get_nombres_columnas(colegio, curso, trim_nom))
        if col_idx >= n_cols:
            return 0
        total = 0
        for al_data in (curso_dict.get(K_ALUMNOS, {}) or {}).values():
            if not isinstance(al_data, dict):
                continue
            t_data = (al_data.get(K_TRIMESTRES, {}) or {}).get(trim_nom, {}) or {}
            vals = obtener_notas_periodo_ordenadas(t_data, num_notas=n_cols)
            if col_idx < len(vals) and vals[col_idx] is not None:
                total += 1
        return total

    def aplicar_cambios_columnas_periodo(
        self,
        columnas_config: list[dict],
        colegio: str | None = None,
        curso: str | None = None,
        trimestre: str | int | None = None,
    ) -> tuple[bool, str]:
        """
        Aplica renombrado, adición (máx 8) y eliminación (mín 1) de columnas del período,
        remapeando las notas de todos los alumnos según `orig_idx` sin alterar recuperatorios
        ni las demás columnas existentes.
        """
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return False, "Curso no encontrado."
        if not isinstance(columnas_config, list) or len(columnas_config) < MIN_NOTAS_PERIODO:
            return False, f"Debe existir al menos {MIN_NOTAS_PERIODO} nota por período."
        if len(columnas_config) > MAX_NOTAS_PERIODO:
            return False, f"El máximo permitido es {MAX_NOTAS_PERIODO} notas por período."

        trim_nom = self._resolver_clave_trimestre(trimestre)
        old_cols = self.get_nombres_columnas(colegio, curso, trim_nom)
        old_len = len(old_cols)

        n_nuevo = len(columnas_config)
        defaults = crear_nombres_columnas_default(n_nuevo)
        nuevos_nombres: list[str] = []
        orig_indices: list[int | None] = []
        for i, item in enumerate(columnas_config):
            nom = str((item or {}).get("nombre", "")).strip() or defaults[i]
            orig = (item or {}).get("orig_idx")
            if isinstance(orig, int) and not isinstance(orig, bool) and 0 <= orig < old_len:
                orig_indices.append(orig)
            else:
                orig_indices.append(None)
            nuevos_nombres.append(nom)

        raw_cols = curso_dict.setdefault(K_NOMBRES_COLUMNAS, {})
        if not isinstance(raw_cols, dict):
            curso_dict[K_NOMBRES_COLUMNAS] = {t: list(NOMBRES_COLUMNAS_DEFAULT) for t in NOMBRES_TRIMESTRES}
            raw_cols = curso_dict[K_NOMBRES_COLUMNAS]
        raw_cols[trim_nom] = nuevos_nombres

        for al_data in (curso_dict.get(K_ALUMNOS, {}) or {}).values():
            if not isinstance(al_data, dict):
                continue
            t_data = al_data.setdefault(K_TRIMESTRES, {}).setdefault(trim_nom, crear_trimestre_vacio(old_len))
            old_vals = obtener_notas_periodo_ordenadas(t_data, num_notas=old_len)
            new_vals = [
                old_vals[orig_i] if (orig_i is not None and 0 <= orig_i < len(old_vals)) else None
                for orig_i in orig_indices
            ]
            aplicar_notas_periodo_ordenadas(t_data, new_vals)

        self.curso_roster_version += 1
        self.save_data()
        return True, "Notas del período actualizadas."

    def add_alumno(self, apellido_o_nombre: str, nombre_pila: str = "", colegio: str | None = None, curso: str | None = None) -> tuple[bool, str]:
        """Agrega un nuevo alumno al curso admitiendo apellido y nombre por separado o nombre compuesto."""
        from core.constants import formatear_nombre_completo, separar_nombre_completo, K_APELLIDO, K_NOMBRE_PILA
        ap_in = apellido_o_nombre.strip()
        nom_in = nombre_pila.strip()
        if not nom_in and not ap_in:
            return False, "El apellido o nombre del alumno no puede estar vacío."
        
        if nom_in:
            ap = ap_in
            nom = nom_in
            nombre_completo = formatear_nombre_completo(ap, nom)
        else:
            nombre_completo = ap_in
            ap, nom = separar_nombre_completo(ap_in)
        
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return False, "Curso no encontrado."

        alumnos = curso_dict.setdefault(K_ALUMNOS, {})
        # Próximo ID disponible
        next_id = 1
        if alumnos:
            numeric_ids = [int(k) for k in alumnos.keys() if k.isdigit()]
            if numeric_ids:
                next_id = max(numeric_ids) + 1

        trimestres_init = {
            t: crear_trimestre_vacio(len(self.get_nombres_columnas(colegio, curso, t)))
            for t in NOMBRES_TRIMESTRES
        }

        alumnos[str(next_id)] = {
            K_NOMBRE: nombre_completo,
            K_APELLIDO: ap,
            K_NOMBRE_PILA: nom,
            K_TRIMESTRES: trimestres_init,
        }
        self.curso_roster_version += 1
        self.save_data()
        return True, f"Alumno '{nombre_completo}' agregado exitosamente con ID #{next_id}."

    def rename_alumno(self, id_al: str, nuevo_apellido_o_nombre: str, nuevo_nombre_pila: str = "", colegio: str | None = None, curso: str | None = None, auto_save: bool = False) -> tuple[bool, str]:
        """Renombra un alumno permitiendo apellido y nombre por separado."""
        from core.constants import formatear_nombre_completo, separar_nombre_completo, K_APELLIDO, K_NOMBRE_PILA
        ap_in = nuevo_apellido_o_nombre.strip()
        nom_in = nuevo_nombre_pila.strip()
        if not nom_in and not ap_in:
            return False, "El nombre o apellido no puede estar vacío."

        if nom_in:
            ap = ap_in
            nom = nom_in
            nombre_completo = formatear_nombre_completo(ap, nom)
        else:
            nombre_completo = ap_in
            ap, nom = separar_nombre_completo(ap_in)

        curso_dict = self.get_curso_data(colegio, curso)
        if curso_dict and id_al in curso_dict.get(K_ALUMNOS, {}):
            alumno = curso_dict[K_ALUMNOS][id_al]
            alumno[K_NOMBRE] = nombre_completo
            alumno[K_APELLIDO] = ap
            alumno[K_NOMBRE_PILA] = nom
            self.curso_roster_version += 1
            if auto_save:
                self.trigger_auto_save(delay=0.6)
            else:
                self.save_data()
            return True, "Nombre de alumno actualizado."
        return False, "Alumno no encontrado."

    def delete_alumno(self, id_al: str, colegio: str | None = None, curso: str | None = None) -> tuple[bool, str]:
        """Elimina un alumno y reordena los IDs consecutivos y asistencias."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict or id_al not in curso_dict.get(K_ALUMNOS, {}):
            return False, "Alumno no encontrado."

        # Eliminar alumno
        del curso_dict[K_ALUMNOS][id_al]

        # Reordenar IDs restantes
        ids_viejos_ordenados = sorted(curso_dict[K_ALUMNOS].keys(), key=int)
        alumnos_reordenados = {}
        for nuevo_id, viejo_id in enumerate(ids_viejos_ordenados, start=1):
            alumnos_reordenados[str(nuevo_id)] = curso_dict[K_ALUMNOS][viejo_id]
        curso_dict[K_ALUMNOS] = alumnos_reordenados

        # Reordenar IDs en asistencias
        asistencias = curso_dict.get(K_ASISTENCIAS, {})
        mapa_ids = {str(viejo_id): str(nuevo_id) for nuevo_id, viejo_id in enumerate(ids_viejos_ordenados, start=1)}
        nuevas_asistencias = {}
        for fecha, registros_dia in asistencias.items():
            nuevos_registros = {}
            if isinstance(registros_dia, dict):
                for viejo_id, estado in registros_dia.items():
                    if str(viejo_id) in mapa_ids:
                        nuevos_registros[mapa_ids[str(viejo_id)]] = estado
            nuevas_asistencias[fecha] = nuevos_registros
        curso_dict[K_ASISTENCIAS] = nuevas_asistencias
        self._remapear_intensificacion(curso_dict, mapa_ids, conservar_eliminados=True)

        self.curso_roster_version += 1
        self.save_data()
        return True, "Alumno eliminado y orden actualizado."

    def _remapear_asistencias_y_grupos(
        self,
        curso_dict: dict,
        mapa_ids: dict[str, str],
    ) -> None:
        """Actualiza las referencias de IDs de alumnos en asistencias y trabajos en grupo."""
        from core.constants import K_TRABAJOS_GRUPO, K_GRUPOS, K_INTEGRANTES

        asistencias = curso_dict.get(K_ASISTENCIAS, {})
        nuevas_asistencias = {}
        if isinstance(asistencias, dict):
            for fecha, registros_dia in asistencias.items():
                nuevos_registros = {}
                if isinstance(registros_dia, dict):
                    for viejo_id, estado in registros_dia.items():
                        v_str = str(viejo_id)
                        if v_str in mapa_ids:
                            nuevos_registros[mapa_ids[v_str]] = estado
                nuevas_asistencias[fecha] = nuevos_registros
        curso_dict[K_ASISTENCIAS] = nuevas_asistencias

        trabajos = curso_dict.get(K_TRABAJOS_GRUPO, [])
        if isinstance(trabajos, list):
            for trabajo in trabajos:
                if not isinstance(trabajo, dict):
                    continue
                grupos = trabajo.get(K_GRUPOS, [])
                if not isinstance(grupos, list):
                    continue
                for grupo in grupos:
                    if not isinstance(grupo, dict):
                        continue
                    integrantes = grupo.get(K_INTEGRANTES, [])
                    if isinstance(integrantes, list):
                        grupo[K_INTEGRANTES] = [
                            mapa_ids[str(aid)]
                            for aid in integrantes
                            if str(aid) in mapa_ids
                        ]
        self._remapear_intensificacion(curso_dict, mapa_ids, conservar_eliminados=False)

    def _remapear_intensificacion(
        self,
        curso_dict: dict,
        mapa_ids: dict[str, str],
        *,
        conservar_eliminados: bool = True,
    ) -> None:
        """Actualiza referencias de alumno_id en periodos_intensificacion al reordenar o eliminar alumnos."""
        periodos = curso_dict.get(K_PERIODOS_INTENSIFICACION, [])
        if not isinstance(periodos, list):
            return
        for per in periodos:
            if not isinstance(per, dict):
                continue
            for blq in per.get("bloques", []) or []:
                if not isinstance(blq, dict):
                    continue
                for ev in blq.get("evaluaciones", []) or []:
                    if not isinstance(ev, dict):
                        continue
                    aid = str(ev.get("alumno_id") or "")
                    if not aid:
                        continue
                    if aid in mapa_ids:
                        ev["alumno_id"] = mapa_ids[aid]
                    elif conservar_eliminados:
                        ev["alumno_id"] = ""

    def order_alumnos_alphabetically(
        self,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> dict[str, str]:
        """
        Ordena los alumnos alfabéticamente por APELLIDO y renumera sus IDs consecutivamente.
        Los alumnos con nombre registrado van primero (normalizando mayúsculas y acentos)
        y los alumnos sin nombre quedan al final preservando su orden numérico relativo.
        Retorna el mapa `{viejo_id: nuevo_id}`.
        """
        from core.constants import separar_nombre_completo, K_APELLIDO, K_NOMBRE_PILA

        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict or not curso_dict.get(K_ALUMNOS):
            return {}

        alumnos = curso_dict[K_ALUMNOS]

        def criterio_apellido(item_id: str):
            al = alumnos[item_id]
            ap = (al.get(K_APELLIDO, "") or "").strip()
            nom = (al.get(K_NOMBRE_PILA, "") or "").strip()
            if not ap and not nom:
                ap, nom = separar_nombre_completo((al.get(K_NOMBRE, "") or "").strip())
            int_id = int(item_id) if str(item_id).isdigit() else 999999
            if not (ap or nom):
                return (1, "", "", "", "", int_id)
            return (
                0,
                gestor_datos.normalizar_texto(ap),
                gestor_datos.normalizar_texto(nom),
                ap.casefold(),
                nom.casefold(),
                int_id,
            )

        ids_ordenados = sorted(alumnos.keys(), key=criterio_apellido)

        alumnos_reordenados = {}
        mapa_ids: dict[str, str] = {}
        for nuevo_id, viejo_id in enumerate(ids_ordenados, start=1):
            alumnos_reordenados[str(nuevo_id)] = alumnos[viejo_id]
            mapa_ids[str(viejo_id)] = str(nuevo_id)

        curso_dict[K_ALUMNOS] = alumnos_reordenados
        self._remapear_asistencias_y_grupos(curso_dict, mapa_ids)

        if (
            self.selected_alumno_id
            and c_col == self.selected_colegio
            and c_cur == self.selected_curso
            and str(self.selected_alumno_id) in mapa_ids
        ):
            self.selected_alumno_id = mapa_ids[str(self.selected_alumno_id)]

        self.curso_roster_version += 1
        self.save_data()
        return mapa_ids

    def set_nota(
        self,
        id_al: str,
        trimestre_idx: int,
        tipo: str,  # "P", "E", "R"
        index: int,
        valor: float | int | None,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> None:
        """Actualiza una nota específica de un alumno, asegurando que se guarde como entero del 1 al 10."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict or id_al not in curso_dict.get(K_ALUMNOS, {}):
            return

        # Unificación de notas como enteros (1 al 10)
        valor_guardado = None
        if valor is not None:
            try:
                if isinstance(valor, str):
                    val_str = valor.replace(",", ".").strip()
                    if not val_str or val_str == "-":
                        valor_guardado = None
                    else:
                        num = float(val_str)
                        valor_guardado = max(1, min(10, math.floor(num + 0.5)))
                else:
                    num = float(valor)
                    valor_guardado = max(1, min(10, math.floor(num + 0.5)))
            except (ValueError, TypeError):
                valor_guardado = None

        trimestre_nombre = NOMBRES_TRIMESTRES[trimestre_idx]
        n_cols_periodo = len(self.get_nombres_columnas(colegio, curso, trimestre_nombre))
        t_data = curso_dict[K_ALUMNOS][id_al][K_TRIMESTRES].setdefault(
            trimestre_nombre,
            crear_trimestre_vacio(n_cols_periodo),
        )

        max_extras = MAX_NOTAS_PERIODO - NUM_PRINCIPALES
        if tipo == "P" and 0 <= index < NUM_PRINCIPALES:
            princ = t_data.setdefault(K_PRINCIPALES, [])
            while len(princ) <= index:
                princ.append(None)
            princ[index] = valor_guardado
        elif tipo == "E" and 0 <= index < max_extras:
            ext = t_data.setdefault(K_EXTRAS, [])
            while len(ext) <= index:
                ext.append(None)
            ext[index] = valor_guardado
        elif tipo == "R":
            t_data[K_RECUPERATORIO] = valor_guardado

        self.has_unsaved_changes = True
        self.notify()
        self.trigger_auto_save(delay=0.3)

    # =========================================================================
    # --- GESTIÓN DE COMPORTAMIENTO DE ALUMNOS ---
    # =========================================================================

    def get_comportamientos_alumno(
        self,
        id_al: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> list[dict]:
        """
        Retorna la lista de observaciones de comportamiento del alumno especificado,
        ordenadas cronológicamente de forma descendente (más recientes primero).
        """
        curso_dict = self.get_curso_data(colegio, curso)
        alumnos = curso_dict.get(K_ALUMNOS, {})
        al_data = alumnos.get(str(id_al), {})
        raw_list = al_data.get(K_COMPORTAMIENTOS, [])
        if not isinstance(raw_list, list):
            return []
        res = []
        for c in raw_list:
            if isinstance(c, dict):
                c_copy = dict(c)
                c_copy[K_FECHA] = formatear_fecha(c.get(K_FECHA, ""))
                res.append(c_copy)
        return sorted(res, key=lambda x: parsear_fecha_para_orden(x.get(K_FECHA, "")), reverse=True)

    def add_comportamiento_alumno(
        self,
        id_al: str,
        tipo: str,
        subtipo: str,
        observacion: str = "",
        fecha: str | None = None,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str, dict]:
        """
        Registra una nueva observación de comportamiento para el alumno.
        Persiste automáticamente mediante trigger_auto_save con debounce si auto_save=True.
        """
        curso_dict = self.get_curso_data(colegio, curso)
        alumnos = curso_dict.get(K_ALUMNOS, {})
        id_str = str(id_al)
        if id_str not in alumnos:
            return False, "Alumno no encontrado.", {}

        al_data = alumnos[id_str]
        comps = al_data.setdefault(K_COMPORTAMIENTOS, [])
        if not isinstance(comps, list):
            comps = []
            al_data[K_COMPORTAMIENTOS] = comps

        fecha_val = (fecha or "").strip()
        if not fecha_val:
            fecha_val = datetime.now().strftime(FORMATO_FECHA)
        else:
            fecha_val = formatear_fecha(fecha_val)

        comp_id = f"comp_{int(time.time() * 1000)}"

        nueva_obs = {
            "id": comp_id,
            K_FECHA: fecha_val,
            K_TIPO: (tipo or "").strip().lower(),
            K_SUBTIPO: (subtipo or "").strip(),
            K_OBSERVACION: (observacion or "").strip(),
        }
        comps.append(nueva_obs)

        self.has_unsaved_changes = True
        self.notify()
        if auto_save:
            self.trigger_auto_save(delay=0.4)
        else:
            self.save_data()

        return True, "Comportamiento registrado exitosamente.", nueva_obs

    def update_comportamiento_alumno(
        self,
        id_al: str,
        comp_id: str,
        observacion: str | None = None,
        subtipo: str | None = None,
        tipo: str | None = None,
        fecha: str | None = None,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str]:
        """
        Actualiza los campos de una observación de comportamiento existente.
        """
        curso_dict = self.get_curso_data(colegio, curso)
        alumnos = curso_dict.get(K_ALUMNOS, {})
        id_str = str(id_al)
        if id_str not in alumnos:
            return False, "Alumno no encontrado."

        comps = alumnos[id_str].get(K_COMPORTAMIENTOS, [])
        for obs in comps:
            if isinstance(obs, dict) and obs.get("id") == comp_id:
                if observacion is not None:
                    obs[K_OBSERVACION] = str(observacion).strip()
                if subtipo is not None:
                    obs[K_SUBTIPO] = str(subtipo).strip()
                if tipo is not None:
                    obs[K_TIPO] = str(tipo).strip().lower()
                if fecha is not None and _es_fecha_iso_valida(fecha.strip()):
                    obs[K_FECHA] = fecha.strip()

                self.has_unsaved_changes = True
                self.notify()
                if auto_save:
                    self.trigger_auto_save(delay=0.4)
                else:
                    self.save_data()
                return True, "Comportamiento actualizado."

        return False, "Observación no encontrada."

    def delete_comportamiento_alumno(
        self,
        id_al: str,
        comp_id: str,
        colegio: str | None = None,
        curso: str | None = None,
        auto_save: bool = True,
    ) -> tuple[bool, str]:
        """
        Elimina una observación de comportamiento específica de un alumno.
        """
        curso_dict = self.get_curso_data(colegio, curso)
        alumnos = curso_dict.get(K_ALUMNOS, {})
        id_str = str(id_al)
        if id_str not in alumnos:
            return False, "Alumno no encontrado."

        comps = alumnos[id_str].get(K_COMPORTAMIENTOS, [])
        inicial_len = len(comps)
        alumnos[id_str][K_COMPORTAMIENTOS] = [
            c for c in comps if isinstance(c, dict) and c.get("id") != comp_id
        ]

        if len(alumnos[id_str][K_COMPORTAMIENTOS]) < inicial_len:
            self.has_unsaved_changes = True
            self.notify()
            if auto_save:
                self.trigger_auto_save(delay=0.4)
            else:
                self.save_data()
            return True, "Comportamiento eliminado."

        return False, "Observación no encontrada."

    def get_estadisticas_comportamiento(
        self,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> dict:
        """
        Retorna las analíticas agregadas de comportamiento procesadas por
        la función pura procesar_estadisticas_comportamiento.
        Si se pasa curso (o hay uno activo en nivel curso), procesa ese curso.
        Si curso es None, consolida todos los alumnos de la institución activa.
        """
        col = colegio or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return procesar_estadisticas_comportamiento({})

        if curso:
            alumnos = self.get_alumnos(col, curso)
            return procesar_estadisticas_comportamiento(alumnos)

        cursos_dict = self.data[K_COLEGIOS][col].get(K_CURSOS, {})
        todos_alumnos = {}
        for cur_nom, cur_data in cursos_dict.items():
            als = cur_data.get(K_ALUMNOS, {})
            for a_id, a_val in als.items():
                copia = dict(a_val)
                copia["_curso"] = cur_nom
                todos_alumnos[f"{cur_nom}_{a_id}"] = copia

        return procesar_estadisticas_comportamiento(todos_alumnos)

    # =========================================================================
    # --- GESTIÓN DE ASISTENCIAS ---
    # =========================================================================

    def get_asistencias_dia(self, fecha: str, colegio: str | None = None, curso: str | None = None) -> dict:
        """Retorna el diccionario {id_al: estado} para la fecha especificada."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return {}
        return dict(curso_dict.get(K_ASISTENCIAS, {}).get(fecha, {}))

    def get_fechas_asistencias(self, colegio: str | None = None, curso: str | None = None) -> list[str]:
        """Retorna la lista de fechas (ISO YYYY-MM-DD) con asistencias registradas ordenadas descendentemente."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return []
        asistencias = curso_dict.get(K_ASISTENCIAS, {})
        fechas = [f for f, datos in asistencias.items() if datos]
        return sorted(fechas, reverse=True)

    def set_asistencia_alumno(
        self,
        fecha: str,
        id_al: str,
        estado: str,  # "P", "A", "T", "J"
        colegio: str | None = None,
        curso: str | None = None,
    ) -> None:
        """Establece el estado de asistencia de un alumno para una fecha."""
        if estado not in ESTADOS_ASISTENCIA:
            return
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return
        asistencias = curso_dict.setdefault(K_ASISTENCIAS, {})
        dia_dict = asistencias.setdefault(fecha, {})
        dia_dict[id_al] = estado
        self.has_unsaved_asistencias = True
        self.notify()
        self.trigger_auto_save(delay=0.3)

    def set_all_asistencias_dia(
        self,
        fecha: str,
        estado: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> None:
        """Marca a todos los alumnos del curso con el mismo estado de asistencia."""
        if estado not in ESTADOS_ASISTENCIA:
            return
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return
        alumnos = curso_dict.get(K_ALUMNOS, {})
        asistencias = curso_dict.setdefault(K_ASISTENCIAS, {})
        asistencias[fecha] = {id_al: estado for id_al in alumnos.keys()}
        self.has_unsaved_asistencias = True
        self.notify()
        self.trigger_auto_save(delay=0.3)

    def get_resumen_asistencia_dia(self, fecha: str, colegio: str | None = None, curso: str | None = None) -> dict:
        """Retorna estadísticas calculadas para una fecha dada."""
        asistencias_dia = self.get_asistencias_dia(fecha, colegio, curso)
        res = resumen_asistencia_dia(asistencias_dia)
        total = res["total_registrados"]
        if total > 0:
            res["porcentaje_asistencia"] = round((res["presentes"] / total) * 100, 1)
        else:
            res["porcentaje_asistencia"] = 0.0
        return res


    def get_resumen_asistencia_general_curso(self, colegio: str | None = None, curso: str | None = None) -> dict:
        """Retorna estadísticas acumuladas de asistencia de todo el curso."""
        curso_dict = self.get_curso_data(colegio, curso)
        if not curso_dict:
            return {
                "total_fechas": 0,
                "fechas": [],
                "por_alumno": {},
            }
        return resumen_asistencia_curso(curso_dict)

    # =========================================================================
    # --- GESTIÓN DE COPIAS DE SEGURIDAD Y RESUMEN DE DATOS ---
    # =========================================================================

    def get_data_summary(self) -> dict:
        """
        Retorna un resumen cuantitativo y metadatos de los datos actuales en memoria / disco.
        """
        colegios = self.data.get(K_COLEGIOS, {})
        total_colegios = len(colegios)
        total_cursos = 0
        total_alumnos = 0

        for col_data in colegios.values():
            cursos = col_data.get(K_CURSOS, {})
            total_cursos += len(cursos)
            for cur_data in cursos.values():
                alumnos = cur_data.get(K_ALUMNOS, {})
                total_alumnos += len(alumnos)

        file_path = Path(self.data_path)
        file_size_kb = 0.0
        last_modified = "Sin guardar"
        if file_path.exists():
            try:
                stat = file_path.stat()
                file_size_kb = round(stat.st_size / 1024, 2)
                last_modified = datetime.fromtimestamp(stat.st_mtime).strftime(FORMATO_FECHA_HORA)
            except Exception:
                pass

        return {
            "total_colegios": total_colegios,
            "total_cursos": total_cursos,
            "total_alumnos": total_alumnos,
            "file_size_kb": file_size_kb,
            "last_modified": last_modified,
            "data_path": str(file_path),
        }

    def get_backup_directories(self) -> list[Path]:
        """
        Retorna la lista ordenada de directorios seguros para guardar o buscar copias de seguridad.
        - En Android/iOS (Scoped Storage + políticas Google Play): usa exclusivamente almacenamiento
          privado interno de la app (`FLET_APP_STORAGE_DATA` / `_get_config_dir()`), delegando
          la exportación externa en el selector SAF (`ft.FilePicker`) y Share Sheet nativo.
        - En Desktop: prioriza `Downloads`/`Documents` del usuario y respalda en carpetas internas.
        """
        candidates: list[Path] = []
        seen: set[str] = set()

        def add_candidate(p: Path | None):
            if p is None:
                return
            try:
                p_resolved = p.resolve()
                p_str = str(p_resolved)
            except Exception:
                p_str = str(p)
                p_resolved = p

            if p_str not in seen:
                seen.add(p_str)
                candidates.append(p_resolved)

        # 1. En Desktop: priorizar directorios estándar del usuario (nunca rutas públicas cableadas en Android)
        if not gestor_planillas.es_plataforma_movil():
            home = Path.home()
            home_str = str(home).rstrip("\\/").replace("\\", "/")
            if home_str not in ["", "/", "/data", "/root"] and not home_str.startswith("/data/"):
                downloads_dir = home / "Downloads"
                descargas_dir = home / "Descargas"
                if downloads_dir.exists() and downloads_dir.is_dir():
                    add_candidate(downloads_dir)
                elif descargas_dir.exists() and descargas_dir.is_dir():
                    add_candidate(descargas_dir)
                elif not home_str.startswith("/"):
                    # En sistemas Desktop donde Downloads aún no exista pero el home sea de usuario válido
                    add_candidate(downloads_dir)

                for folder in ["Downloads", "Descargas", "Documents", "Documentos"]:
                    p = home / folder
                    if p.exists() and p.is_dir():
                        add_candidate(p)

        # 2. Almacenamiento privado interno de la aplicación (100% garantizado en Android/iOS y Desktop)
        if self.data_path:
            parent_dir = Path(self.data_path).parent
            add_candidate(parent_dir / "backups")
            add_candidate(parent_dir)

        # 3. Carpeta de configuración global de la app
        try:
            cfg_dir = gestor_datos._get_config_dir()
            add_candidate(cfg_dir / "backups")
            add_candidate(cfg_dir)
        except Exception:
            pass

        return candidates

    def create_local_backup(self, target_dir: str | Path | None = None) -> tuple[bool, str, Path | None]:
        """
        Crea una copia de seguridad timestamped en formato JSON.
        Intenta guardar en Descargas/Documents y hace fallback seguro al almacenamiento
        interno de la aplicación si el sistema deniega permisos (ej. Android Scoped Storage).
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"backup_notaly_{timestamp}.json"

        dest_dirs_to_try: list[Path] = []
        if target_dir:
            dest_dirs_to_try.append(Path(target_dir))
        else:
            dest_dirs_to_try = self.get_backup_directories()

        if not dest_dirs_to_try:
            if self.data_path:
                dest_dirs_to_try.append(Path(self.data_path).parent)
            else:
                dest_dirs_to_try.append(gestor_datos._get_config_dir())

        ultimo_error: Exception | None = None
        for dest_dir in dest_dirs_to_try:
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                backup_path = dest_dir / backup_name

                temp_file = dest_dir / f"{backup_name}.tmp"
                with open(temp_file, 'w', encoding='utf-8') as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
                    f.flush()
                    os.fsync(f.fileno())

                temp_file.replace(backup_path)

                summary = self.get_data_summary()
                msg = (
                    f"Copia creada exitosamente.\n\n"
                    f"• Archivo: {backup_name}\n"
                    f"• Instituciones: {summary['total_colegios']}\n"
                    f"• Cursos: {summary['total_cursos']}\n"
                    f"• Alumnos: {summary['total_alumnos']}\n"
                    f"• Ubicación: {backup_path}"
                )
                return True, msg, backup_path
            except (PermissionError, OSError) as err:
                ultimo_error = err
                logger.warning("No se pudo escribir en '%s' (%s). Probando siguiente ubicación...", dest_dir, err)
                continue
            except Exception as e:
                logger.error("Error inesperado al crear copia local en '%s': %s", dest_dir, e)
                ultimo_error = e
                continue

        error_msg = f"Error al generar la copia de seguridad: {ultimo_error}" if ultimo_error else "No se encontró ningún directorio con permisos de escritura."
        return False, error_msg, None

    def create_daily_auto_backup(self) -> tuple[bool, str, Path | None]:
        """
        Crea una copia de seguridad automática diaria fija y atómica (SPEC-015).
        - Snapshot profundo inmutable de memoria (copy.deepcopy).
        - Validación de base no vacía (omite si no hay colegios).
        - Guarda preferentemente en Descargas/Documentos para fácil transferencia,
          con fallback seguro automático a la carpeta interna de la app.
        - Escritura atómica (.tmp -> fsync -> relectura json.load).
        - Rotación preventiva de contingencia a .bak.
        - Persistencia de metadatos constitucionales en preferencias.json.
        """
        snapshot = copy.deepcopy(self.data)
        if not isinstance(snapshot, dict):
            return False, "Estructura de datos inválida.", None

        colegios = snapshot.get(K_COLEGIOS, {})
        if not colegios or len(colegios) == 0:
            return False, "Base de datos vacía, omitiendo respaldo automático.", None

        # En Desktop priorizar Descargas/Documentos; en Android usa directamente
        # almacenamiento interno seguro sin intentar rutas públicas restringidas.
        dest_dirs_to_try: list[Path] = []
        seen_dests: set[str] = set()

        def _append_dest(p: Path | None) -> None:
            if p is None:
                return
            key = str(p)
            if key not in seen_dests:
                seen_dests.add(key)
                dest_dirs_to_try.append(p)

        backup_dirs = self.get_backup_directories()
        for d in backup_dirs:
            nom = d.name.lower()
            if "download" in nom or "descarga" in nom or "document" in nom:
                _append_dest(d)

        if self.data_path:
            _append_dest(Path(self.data_path).parent / "backups")
            _append_dest(Path(self.data_path).parent)
        try:
            cfg_dir = gestor_datos._get_config_dir()
            _append_dest(cfg_dir / "backups")
            _append_dest(cfg_dir)
        except Exception:
            pass
        for d in backup_dirs:
            _append_dest(d)

        now = datetime.now()
        fecha_str = now.strftime(FORMATO_FECHA)
        hora_str = now.strftime(FORMATO_HORA)
        ultimo_error: Exception | None = None

        for dest_dir in dest_dirs_to_try:
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                backup_path = dest_dir / gestor_datos.AUTO_BACKUP_FILENAME
                temp_file = dest_dir / f"{gestor_datos.AUTO_BACKUP_FILENAME}.tmp"
                bak_file = dest_dir / gestor_datos.AUTO_BACKUP_BAK_FILENAME

                # 1. Escritura atómica a archivo temporal
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(snapshot, f, ensure_ascii=False, indent=2)
                    f.flush()
                    os.fsync(f.fileno())

                # 2. Validación de integridad mediante relectura completa
                try:
                    with open(temp_file, "r", encoding="utf-8") as f:
                        validados = json.load(f)
                    if not isinstance(validados, dict) or K_COLEGIOS not in validados:
                        if temp_file.exists():
                            temp_file.unlink()
                        continue
                except Exception as e_val:
                    if temp_file.exists():
                        temp_file.unlink()
                    continue

                # 3. Rotación preventiva a .bak si ya existía una copia previa
                if backup_path.exists():
                    try:
                        shutil.copy2(backup_path, bak_file)
                    except Exception as e_bak:
                        logger.warning("No se pudo rotar copia previa a .bak: %s", e_bak)

                # 4. Reemplazo atómico final
                temp_file.replace(backup_path)

                tamano_kb = round(backup_path.stat().st_size / 1024, 1)

                # 5. Persistir metadatos de éxito
                gestor_datos.guardar_metadatos_auto_backup(
                    fecha=fecha_str,
                    hora=hora_str,
                    estado="exito",
                    tamano_kb=tamano_kb,
                    error=None,
                )

                self._latest_auto_backup_path = backup_path
                msg = f"Copia automática diaria generada exitosamente en {backup_path}"
                logger.info(msg)
                return True, msg, backup_path

            except (PermissionError, OSError) as err:
                ultimo_error = err
                logger.warning("No se pudo escribir auto backup en '%s' (%s). Probando siguiente...", dest_dir, err)
                continue
            except Exception as e:
                logger.error("Error inesperado en auto backup en '%s': %s", dest_dir, e)
                ultimo_error = e
                continue

        error_msg = str(ultimo_error) if ultimo_error else "No se encontró ningún directorio con permisos de escritura."
        logger.error("Error al generar copia de seguridad automática diaria: %s", error_msg)
        gestor_datos.guardar_metadatos_auto_backup(
            fecha=fecha_str,
            hora=hora_str,
            estado="fallo",
            tamano_kb=0.0,
            error=error_msg,
        )
        return False, error_msg, None

    def is_database_empty(self) -> bool:
        """Indica si la base de datos no contiene ninguna institución registrada."""
        if not isinstance(self.data, dict):
            return True
        colegios = self.data.get(K_COLEGIOS, {})
        return not bool(colegios and len(colegios) > 0)

    def export_backup_bytes(self) -> tuple[bytes | None, str | None]:
        """
        Serializa una copia de respaldo en bytes UTF-8 lista para exportar vía SAF (`FilePicker.save_file`).
        Retorna `(bytes_json, nombre_sugerido)` o `(None, None)` si no hay datos ni copias disponibles.
        """
        fecha_tag = datetime.now().strftime(FORMATO_FECHA)
        nombre_sugerido = f"copia_notaly_{fecha_tag}.json"

        snapshot = copy.deepcopy(self.data)
        if isinstance(snapshot, dict) and snapshot.get(K_COLEGIOS):
            payload = json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
            return payload, nombre_sugerido

        ruta_previa = self.get_latest_auto_backup_path()
        if ruta_previa and ruta_previa.exists():
            try:
                return ruta_previa.read_bytes(), nombre_sugerido
            except OSError as exc:
                logger.warning("No se pudo leer copia previa %s para exportar: %s", ruta_previa, exc)

        return None, None

    def get_latest_auto_backup_path(self) -> Path | None:
        """Retorna la ruta física del archivo de copia automática más reciente si existe."""
        backups = self.find_local_backups()
        for b in backups:
            if b.get("es_auto_backup") and Path(b["ruta"]).exists():
                return Path(b["ruta"])
        if getattr(self, "_latest_auto_backup_path", None) and self._latest_auto_backup_path.exists():
            return self._latest_auto_backup_path
        return None

    def verificar_y_ejecutar_auto_backup_en_background(self, tiene_cambios_recientes: bool = False):
        """
        Evalúa de forma no bloqueante si corresponde ejecutar la copia automática diaria
        y, en caso afirmativo, despacha la tarea en un hilo daemon secundario.
        """
        if self._is_auto_backing_up:
            return

        meta = gestor_datos.leer_metadatos_auto_backup()
        fecha_hoy = datetime.now().strftime(FORMATO_FECHA)
        ultima_fecha = meta.get(gestor_datos.K_AUTO_BACKUP_ULTIMA_FECHA)

        if gestor_datos.debe_ejecutar_auto_backup(
            self.data,
            ultima_fecha,
            fecha_hoy,
            tiene_cambios_pendientes=tiene_cambios_recientes,
        ):
            def _worker():
                with self._auto_backup_lock:
                    self._is_auto_backing_up = True
                    try:
                        self.create_daily_auto_backup()
                    finally:
                        self._is_auto_backing_up = False

            t = threading.Thread(target=_worker, daemon=True)
            t.start()
            self._auto_backup_thread = t

    def find_local_backups(self) -> list[dict]:
        """
        Busca copias de seguridad de Notaly (.json) en Descargas, Documentos y carpetas de la app.
        Retorna lista de diccionarios con metadatos de cada archivo encontrado.
        Prioriza la copia automática más reciente al inicio de la lista y deduplica multi-carpetas.
        """
        directorios_a_buscar = self.get_backup_directories()
        backups_encontrados = []
        rutas_procesadas = set()

        for d in directorios_a_buscar:
            if not d.exists() or not d.is_dir():
                continue
            try:
                for file in d.glob("*.json"):
                    if not file.is_file():
                        continue
                    try:
                        resolved_str = str(file.resolve())
                    except Exception:
                        resolved_str = str(file)

                    if self.data_path:
                        try:
                            if resolved_str == str(Path(self.data_path).resolve()):
                                continue
                        except Exception:
                            pass

                    # Ignorar archivos de configuración o temporales
                    if file.name in ["config_path.json", "datos_promedios.json"] or file.name.endswith(".tmp"):
                        continue

                    if resolved_str in rutas_procesadas:
                        continue

                    # Filtrar archivos relevantes por nombre o patrón
                    nombre_lower = file.name.lower()
                    if "copia" in nombre_lower or "backup" in nombre_lower or "notaly" in nombre_lower or "promedio" in nombre_lower or "datos" in nombre_lower:
                        try:
                            datos = gestor_datos._intentar_cargar_archivo(file)
                            if datos and K_COLEGIOS in datos:
                                stat = file.stat()
                                colegios = datos.get(K_COLEGIOS, {})
                                total_cols = len(colegios)
                                total_cur = sum(len(c.get(K_CURSOS, {})) for c in colegios.values())
                                total_alum = sum(
                                    len(cur.get(K_ALUMNOS, {}))
                                    for col in colegios.values()
                                    for cur in col.get(K_CURSOS, {}).values()
                                )

                                es_auto = (
                                    file.name == gestor_datos.AUTO_BACKUP_FILENAME
                                    or file.name == getattr(gestor_datos, "LEGACY_AUTO_BACKUP_FILENAME", "backup_notaly_auto.json")
                                )

                                backups_encontrados.append({
                                    "nombre": file.name,
                                    "ruta": resolved_str,
                                    "tamano_kb": round(stat.st_size / 1024, 1),
                                    "fecha": datetime.fromtimestamp(stat.st_mtime).strftime(FORMATO_FECHA_HORA),
                                    "timestamp": stat.st_mtime,
                                    "total_colegios": total_cols,
                                    "total_cursos": total_cur,
                                    "total_alumnos": total_alum,
                                    "colegios_nombres": list(colegios.keys()),
                                    "datos": datos,
                                    "es_auto_backup": es_auto,
                                })
                                rutas_procesadas.add(resolved_str)
                        except Exception:
                            continue
            except (PermissionError, OSError):
                continue

        # Deduplicar copias automáticas si existieran en varias carpetas, conservando la más reciente (REQ-EARS-015)
        auto_backups = [b for b in backups_encontrados if b.get("es_auto_backup")]
        otros_backups = [b for b in backups_encontrados if not b.get("es_auto_backup")]

        auto_backups.sort(key=lambda x: x["timestamp"], reverse=True)
        otros_backups.sort(key=lambda x: x["timestamp"], reverse=True)

        if auto_backups:
            # Priorizar la copia automática más reciente al tope de la lista (REQ-EARS-013)
            return [auto_backups[0]] + otros_backups
        return otros_backups

    def import_backup_data(self, datos_origen: dict, mode: str = "merge") -> tuple[bool, str, dict]:
        """
        Importa datos desde una copia de respaldo.
        mode: "merge" (combina sin borrar) o "replace" (reemplaza toda la base).
        """
        if not isinstance(datos_origen, dict) or K_COLEGIOS not in datos_origen:
            return False, "El archivo seleccionado no tiene el formato válido de Notaly.", {}

        # Limpiar filtros de búsqueda para no ocultar datos recién restaurados
        self.search_query_colegios = ""
        self.search_query_cursos = ""

        if mode == "replace":
            self.data = datos_origen
            # Sanitizar selección actual si ya no existe en la base restaurada
            if self.selected_colegio and self.selected_colegio not in self.data.get(K_COLEGIOS, {}):
                self.selected_colegio = None
                self.selected_curso = None
                self.selected_alumno_id = None
            elif self.selected_colegio and self.selected_curso:
                cursos = self.data.get(K_COLEGIOS, {}).get(self.selected_colegio, {}).get(K_CURSOS, {})
                if self.selected_curso not in cursos:
                    self.selected_curso = None
                    self.selected_alumno_id = None

            self.save_data()
            summary = self.get_data_summary()
            msg = (
                f"Base de datos reemplazada con éxito.\n\n"
                f"• Instituciones: {summary['total_colegios']}\n"
                f"• Cursos: {summary['total_cursos']}\n"
                f"• Alumnos: {summary['total_alumnos']}"
            )
            if self.on_backup_restored:
                try:
                    self.on_backup_restored()
                except Exception as e:
                    logger.error("Error al ejecutar on_backup_restored tras reemplazo: %s", e)

            return True, msg, {
                "colegios_nuevos": summary["total_colegios"],
                "cursos_nuevos": summary["total_cursos"],
                "alumnos_nuevos": summary["total_alumnos"],
            }
        else:
            # Mode merge / combinar
            stats = gestor_datos.fusionar_datos(self.data, datos_origen)
            self.save_data()
            msg = (
                f"Fusión de datos completada exitosamente.\n\n"
                f"• Instituciones nuevas agregadas: {stats['colegios_nuevos']}\n"
                f"• Cursos nuevos agregados: {stats['cursos_nuevos']}\n"
                f"• Alumnos nuevos agregados: {stats['alumnos_nuevos']}"
            )
            if self.on_backup_restored:
                try:
                    self.on_backup_restored()
                except Exception as e:
                    logger.error("Error al ejecutar on_backup_restored tras fusión: %s", e)

            return True, msg, stats

    # =========================================================================
    # --- ESTADÍSTICAS Y GRÁFICOS ACADÉMICOS (SPEC-005) ---
    # =========================================================================

    def get_estadisticas_colegio(
        self, colegio: str | None = None, periodo_idx: int | None = None
    ) -> dict:
        """
        Retorna las estadísticas globales e inter-cursos de un colegio para un período dado.
        Delega en la función pura core.calculos.obtener_estadisticas_colegio.
        """
        col = colegio or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return obtener_estadisticas_colegio({}, 0)

        p_idx = self.estadisticas_periodo if periodo_idx is None else periodo_idx
        colegio_data = self.data[K_COLEGIOS][col]
        return obtener_estadisticas_colegio(colegio_data, p_idx)

    def get_estadisticas_curso(
        self,
        colegio: str | None = None,
        curso: str | None = None,
        periodo_idx: int | None = None,
    ) -> dict:
        """
        Retorna las estadísticas y desglose de alumnos de un curso para un período dado.
        Delega en la función pura core.calculos.obtener_estadisticas_curso con el régimen del colegio.
        """
        col = colegio or self.selected_colegio
        cur = curso or self.selected_curso
        curso_data = self.get_curso_data(col, cur)
        p_idx = self.estadisticas_periodo if periodo_idx is None else periodo_idx
        reg = self.get_regimen_colegio(col)
        return obtener_estadisticas_curso(curso_data, p_idx, regimen=reg)

    def get_estadisticas_asistencia_curso(
        self,
        colegio: str | None = None,
        curso: str | None = None,
        fecha_desde: str | None = None,
        fecha_hasta: str | None = None,
    ) -> dict:
        """
        Retorna las estadísticas de asistencia agregadas y detalladas por alumno para un curso.
        Si fecha_desde y fecha_hasta no son pasados, y not self.estadisticas_asistencia_todas_fechas,
        utiliza el rango retenido en el estado. Delega en core.calculos.obtener_estadisticas_asistencia_curso.
        """
        col = colegio or self.selected_colegio
        cur = curso or self.selected_curso
        curso_data = self.get_curso_data(col, cur)

        desde = fecha_desde
        hasta = fecha_hasta
        if desde is None and hasta is None and not self.estadisticas_asistencia_todas_fechas:
            desde = self.estadisticas_asistencia_fecha_desde
            hasta = self.estadisticas_asistencia_fecha_hasta

        return obtener_estadisticas_asistencia_curso(curso_data, desde, hasta)

    def get_estadisticas_asistencia_colegio(
        self,
        colegio: str | None = None,
        fecha_desde: str | None = None,
        fecha_hasta: str | None = None,
    ) -> dict:
        """
        Retorna las estadísticas agregadas institucionales de asistencia para un colegio.
        Si fecha_desde y fecha_hasta no son pasados, y not self.estadisticas_asistencia_todas_fechas,
        utiliza el rango retenido en el estado. Delega en core.calculos.obtener_estadisticas_asistencia_colegio.
        """
        col = colegio or self.selected_colegio
        if not col or col not in self.data.get(K_COLEGIOS, {}):
            return obtener_estadisticas_asistencia_colegio({}, None, None)

        desde = fecha_desde
        hasta = fecha_hasta
        if desde is None and hasta is None and not self.estadisticas_asistencia_todas_fechas:
            desde = self.estadisticas_asistencia_fecha_desde
            hasta = self.estadisticas_asistencia_fecha_hasta

        colegio_data = self.data[K_COLEGIOS][col]
        return obtener_estadisticas_asistencia_colegio(colegio_data, desde, hasta)

    # =========================================================================
    # --- GESTIÓN CENTRALIZADA DE PLANILLAS EXPORTADAS (SPEC-016) ---
    # =========================================================================

    def get_planillas(
        self, colegio: str | None = None, curso: str | None = None
    ) -> list[dict]:
        """
        Recupera el listado histórico de planillas exportadas.
        Permite filtrar opcionalmente por colegio y/o curso.
        Delega en core.gestor_planillas.cargar_indice.
        """
        indice = gestor_planillas.cargar_indice()
        if not colegio and not curso:
            return indice

        filtradas = []
        for item in indice:
            colegio_item = item.get("colegio", "")
            curso_item = item.get("curso", "")
            if colegio and colegio_item != colegio:
                continue
            if curso and curso_item != curso:
                continue
            filtradas.append(item)
        return filtradas

    def registrar_planilla_exportada(
        self,
        ruta_archivo: str | Path,
        colegio: str,
        curso: str,
        tipo: str,
        formato: str,
        directorio: Path | None = None,
    ) -> dict:
        """
        Registra una nueva planilla exportada en el índice histórico y notifica reactivamente.
        """
        reg = gestor_planillas.registrar_exportacion(
            ruta_archivo=ruta_archivo,
            colegio=colegio,
            curso=curso,
            tipo=tipo,
            formato=formato,
            directorio=directorio,
        )
        self.notify()
        return reg

    def eliminar_planilla_exportada(
        self, id_o_ruta: str, directorio: Path | None = None
    ) -> tuple[bool, str]:
        """
        Elimina física y lógicamente una planilla del historial.
        Tolerante a ausencias previas en disco y notifica reactivamente.
        """
        exito, msg = gestor_planillas.eliminar_planilla(
            id_o_ruta=id_o_ruta, directorio=directorio
        )
        if exito:
            self.notify()
        return exito, msg

    def abrir_planilla_exportada(self, ruta_str: str) -> tuple[bool, str | None]:
        """
        Abre la planilla en el visor del sistema operativo.
        Si el archivo físico no existe, depura huérfanos y notifica.
        """
        exito, err = gestor_planillas.abrir_archivo(ruta_str)
        if not exito and "no existe" in (err or "").lower():
            self.depurar_planillas_huerfanas()
        return exito, err

    def depurar_planillas_huerfanas(self, directorio: Path | None = None) -> int:
        """
        Elimina del índice los registros cuyos archivos ya no existen físicamente.
        """
        huerfanos = gestor_planillas.depurar_huerfanos(directorio)
        if huerfanos > 0:
            self.notify()
        return huerfanos

    # =========================================================================
    # --- MÓDULO PERÍODO DE INTENSIFICACIÓN (SPEC-034) ---
    # =========================================================================

    def get_periodos_intensificacion(
        self,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> list[dict]:
        """Retorna la lista de períodos de intensificación del curso (aislada del resto de módulos)."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return []
        periodos = curso_dict.setdefault(K_PERIODOS_INTENSIFICACION, [])
        if not isinstance(periodos, list):
            periodos = []
            curso_dict[K_PERIODOS_INTENSIFICACION] = periodos
        return periodos

    def get_periodo_intensificacion(
        self,
        periodo_id: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> dict | None:
        """Retorna un período de intensificación específico por su ID."""
        pid = str(periodo_id or "")
        for p in self.get_periodos_intensificacion(colegio, curso):
            if isinstance(p, dict) and str(p.get("id", "")) == pid:
                return p
        return None

    def create_periodo_intensificacion(
        self,
        nombre: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> tuple[bool, str, dict | None]:
        """Crea un nuevo período de intensificación con nombre libre no vacío."""
        import uuid

        nom = (nombre or "").strip()
        if not nom:
            return False, "El nombre del período no puede estar vacío.", None

        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        curso_dict = self.get_curso_data(c_col, c_cur)
        if not curso_dict:
            return False, "Curso no encontrado.", None

        periodos = self.get_periodos_intensificacion(c_col, c_cur)
        nuevo = {
            "id": f"pi_{uuid.uuid4().hex[:8]}",
            "nombre": nom,
            "fecha_creacion": datetime.now().strftime(FORMATO_FECHA),
            "bloques": [],
        }
        periodos.append(nuevo)
        self.save_data()
        return True, "Período creado exitosamente.", nuevo

    def rename_periodo_intensificacion(
        self,
        periodo_id: str,
        nuevo_nombre: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> tuple[bool, str]:
        """Renombra un período de intensificación existente."""
        nom = (nuevo_nombre or "").strip()
        if not nom:
            return False, "El nombre del período no puede estar vacío."
        per = self.get_periodo_intensificacion(periodo_id, colegio, curso)
        if not per:
            return False, "Período no encontrado."
        per["nombre"] = nom
        self.save_data()
        return True, "Período renombrado exitosamente."

    def delete_periodo_intensificacion(
        self,
        periodo_id: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> tuple[bool, str]:
        """Elimina un período de intensificación y sus bloques asociados."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        periodos = self.get_periodos_intensificacion(c_col, c_cur)
        pid = str(periodo_id or "")
        for idx, p in enumerate(periodos):
            if isinstance(p, dict) and str(p.get("id", "")) == pid:
                periodos.pop(idx)
                self.save_data()
                return True, "Período eliminado exitosamente."
        return False, "Período no encontrado."

    def _crear_evaluacion_inicial(
        self,
        alumno_id: str,
        alumnos_curso: dict,
    ) -> dict:
        import uuid

        al_id_str = str(alumno_id)
        nombre = obtener_nombre_alumno_intensificacion(al_id_str, alumnos_curso)
        return {
            "id": f"ev_{uuid.uuid4().hex[:8]}",
            "alumno_id": al_id_str,
            "alumno_nombre": nombre,
            "asistencia": None,
            "nota": None,
            "resultado": INTENSIF_RES_PENDIENTE,
            "observaciones": "",
        }

    def add_bloque_intensificacion(
        self,
        periodo_id: str,
        tipo: str,
        fecha_examen: str,
        alumno_ids: list[str],
        temas: str = "",
        nombre_grupo: str = "",
        colegio: str | None = None,
        curso: str | None = None,
        desaprueba_hasta: int | None = None,
    ) -> tuple[bool, str, dict | None]:
        """
        Agrega un bloque 'individual' o 'grupo' al período indicado.
        Exige fecha obligatoria en formato dd-mm-aaaa y al menos un alumno.
        El umbral `desaprueba_hasta` (1..9) se prellena con el del curso si se omite.
        """
        import uuid

        per = self.get_periodo_intensificacion(periodo_id, colegio, curso)
        if not per:
            return False, "Debes crear o seleccionar un período primero.", None

        ok_fec, fec_o_err = validar_fecha_intensificacion(fecha_examen)
        if not ok_fec:
            return False, fec_o_err, None

        ids_limpios = [str(aid).strip() for aid in (alumno_ids or []) if str(aid).strip()]
        if not ids_limpios:
            return False, "Selecciona al menos un alumno.", None

        tipo_norm = "grupo" if str(tipo).strip().lower() == "grupo" else "individual"
        if tipo_norm == "individual":
            ids_limpios = [ids_limpios[0]]

        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        alumnos_curso = self.get_alumnos(c_col, c_cur)
        umbral_default = self.get_desaprueba_hasta_curso(c_col, c_cur)
        umbral_blq = (
            umbral_default
            if desaprueba_hasta is None
            else normalizar_desaprueba_hasta(desaprueba_hasta, default=umbral_default)
        )

        evaluaciones = [self._crear_evaluacion_inicial(aid, alumnos_curso) for aid in ids_limpios]
        bloque = {
            "id": f"blq_{uuid.uuid4().hex[:8]}",
            "tipo": tipo_norm,
            "nombre_grupo": (nombre_grupo or "").strip() if tipo_norm == "grupo" else "",
            "fecha_examen": fec_o_err,
            "temas": (temas or "").strip(),
            K_DESAPRUEBA_HASTA: umbral_blq,
            "evaluaciones": evaluaciones,
        }
        per.setdefault("bloques", []).append(bloque)
        self.save_data()
        return True, "Bloque agregado exitosamente.", bloque

    def update_bloque_intensificacion(
        self,
        periodo_id: str,
        bloque_id: str,
        fecha_examen: str,
        temas: str = "",
        nombre_grupo: str = "",
        alumno_ids: list[str] | None = None,
        colegio: str | None = None,
        curso: str | None = None,
        desaprueba_hasta: int | None = None,
    ) -> tuple[bool, str]:
        """
        Actualiza fecha, temas, nombre de grupo, umbral e integrantes de un bloque existente.
        Preserva íntegramente las evaluaciones previas de los integrantes que permanecen
        y recalcula sus resultados si cambia el umbral del bloque.
        """
        per = self.get_periodo_intensificacion(periodo_id, colegio, curso)
        if not per:
            return False, "Período no encontrado."

        ok_fec, fec_o_err = validar_fecha_intensificacion(fecha_examen)
        if not ok_fec:
            return False, fec_o_err

        bid = str(bloque_id or "")
        bloque_obj = None
        for b in per.get("bloques", []) or []:
            if isinstance(b, dict) and str(b.get("id", "")) == bid:
                bloque_obj = b
                break
        if bloque_obj is None:
            return False, "Bloque no encontrado."

        bloque_obj["fecha_examen"] = fec_o_err
        bloque_obj["temas"] = (temas or "").strip()
        if bloque_obj.get("tipo") == "grupo":
            bloque_obj["nombre_grupo"] = (nombre_grupo or "").strip()

        if desaprueba_hasta is not None:
            bloque_obj[K_DESAPRUEBA_HASTA] = normalizar_desaprueba_hasta(desaprueba_hasta)

        if alumno_ids is not None:
            ids_nuevos = [str(aid).strip() for aid in alumno_ids if str(aid).strip()]
            if not ids_nuevos:
                return False, "El bloque debe contener al menos un alumno."
            if bloque_obj.get("tipo") == "individual":
                ids_nuevos = [ids_nuevos[0]]

            c_col = colegio or self.selected_colegio
            c_cur = curso or self.selected_curso
            alumnos_curso = self.get_alumnos(c_col, c_cur)

            # Preservar evaluaciones previas por alumno_id (FIFO si hubiera duplicados)
            prev_por_alumno: dict[str, list[dict]] = {}
            for ev in bloque_obj.get("evaluaciones", []) or []:
                if isinstance(ev, dict):
                    prev_por_alumno.setdefault(str(ev.get("alumno_id", "")), []).append(ev)

            nuevas_evals: list[dict] = []
            for aid in ids_nuevos:
                cola = prev_por_alumno.get(aid)
                if cola:
                    ev_prev = cola.pop(0)
                    ev_prev["alumno_nombre"] = obtener_nombre_alumno_intensificacion(
                        aid, alumnos_curso, fallback=str(ev_prev.get("alumno_nombre") or "")
                    )
                    nuevas_evals.append(ev_prev)
                else:
                    nuevas_evals.append(self._crear_evaluacion_inicial(aid, alumnos_curso))
            bloque_obj["evaluaciones"] = nuevas_evals

        # Recalcular resultados de todas las evaluaciones del bloque con el umbral vigente
        umbral_actual = normalizar_desaprueba_hasta(bloque_obj.get(K_DESAPRUEBA_HASTA))
        for ev in bloque_obj.get("evaluaciones", []) or []:
            if isinstance(ev, dict):
                ev["resultado"] = calcular_resultado_evaluacion(
                    ev.get("asistencia"),
                    ev.get("nota"),
                    desaprueba_hasta=umbral_actual,
                )

        self.save_data()
        return True, "Bloque actualizado exitosamente."

    def delete_bloque_intensificacion(
        self,
        periodo_id: str,
        bloque_id: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> tuple[bool, str]:
        """Elimina un bloque completo de un período de intensificación."""
        per = self.get_periodo_intensificacion(periodo_id, colegio, curso)
        if not per:
            return False, "Período no encontrado."
        bloques = per.get("bloques", [])
        bid = str(bloque_id or "")
        for idx, b in enumerate(bloques):
            if isinstance(b, dict) and str(b.get("id", "")) == bid:
                bloques.pop(idx)
                self.save_data()
                return True, "Bloque eliminado."
        return False, "Bloque no encontrado."

    def delete_evaluacion_intensificacion(
        self,
        periodo_id: str,
        bloque_id: str,
        evaluacion_id: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> tuple[bool, str]:
        """Elimina una evaluación individual de un bloque; si queda vacío, elimina el bloque."""
        per = self.get_periodo_intensificacion(periodo_id, colegio, curso)
        if not per:
            return False, "Período no encontrado."
        bloques = per.get("bloques", [])
        bid = str(bloque_id or "")
        eid = str(evaluacion_id or "")
        for b_idx, b in enumerate(bloques):
            if isinstance(b, dict) and str(b.get("id", "")) == bid:
                evs = b.get("evaluaciones", [])
                for e_idx, ev in enumerate(evs):
                    if isinstance(ev, dict) and str(ev.get("id", "")) == eid:
                        evs.pop(e_idx)
                        if not evs:
                            bloques.pop(b_idx)
                        self.save_data()
                        return True, "Registro eliminado."
        return False, "Registro no encontrado."

    def update_evaluacion_intensificacion(
        self,
        periodo_id: str,
        bloque_id: str,
        evaluacion_id: str,
        *,
        asistencia: Any = ...,
        nota: Any = ...,
        observaciones: Any = ...,
        auto_save: bool = True,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> tuple[bool, str, dict | None]:
        """
        Actualiza asistencia ('P', 'A' o None), nota entera 1–10 u observaciones
        de una evaluación de intensificación con autoguardado debounced y umbral del bloque.
        """
        per = self.get_periodo_intensificacion(periodo_id, colegio, curso)
        if not per:
            return False, "Período no encontrado.", None

        bloque_obj = None
        ev_obj = None
        for b in per.get("bloques", []) or []:
            if isinstance(b, dict) and str(b.get("id", "")) == str(bloque_id):
                bloque_obj = b
                for ev in b.get("evaluaciones", []) or []:
                    if isinstance(ev, dict) and str(ev.get("id", "")) == str(evaluacion_id):
                        ev_obj = ev
                        break
                break
        if ev_obj is None or bloque_obj is None:
            return False, "Evaluación no encontrada.", None

        if asistencia is not ...:
            if asistencia is None or str(asistencia).strip() == "":
                ev_obj["asistencia"] = None
                ev_obj["nota"] = None
            else:
                asist_norm = str(asistencia).strip().upper()
                if asist_norm not in (INTENSIF_ASIST_PRESENTE, INTENSIF_ASIST_AUSENTE):
                    return False, "Asistencia inválida.", None
                ev_obj["asistencia"] = asist_norm
                if asist_norm == INTENSIF_ASIST_AUSENTE:
                    ev_obj["nota"] = None

        if nota is not ...:
            if ev_obj.get("asistencia") != INTENSIF_ASIST_PRESENTE:
                if nota is None or (isinstance(nota, str) and not nota.strip()):
                    ev_obj["nota"] = None
                else:
                    return False, "Solo se puede calificar si el alumno está Presente.", None
            else:
                try:
                    ev_obj["nota"] = validar_nota_intensificacion(nota)
                except ValueError as err:
                    return False, str(err), None

        if observaciones is not ...:
            ev_obj["observaciones"] = str(observaciones or "")

        umbral_blq = normalizar_desaprueba_hasta(bloque_obj.get(K_DESAPRUEBA_HASTA))
        ev_obj["resultado"] = calcular_resultado_evaluacion(
            ev_obj.get("asistencia"),
            ev_obj.get("nota"),
            desaprueba_hasta=umbral_blq,
        )

        if auto_save:
            self.trigger_auto_save(delay=0.35)
        else:
            self.save_data()
        return True, "Evaluación actualizada.", ev_obj

    def get_alumnos_desaprobados_curso(
        self,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> set[str]:
        """Retorna el conjunto de IDs de alumnos desaprobados según el criterio activo del curso."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        return obtener_alumnos_desaprobados_anual(
            self.get_curso_data(c_col, c_cur),
            regimen=self.get_regimen_colegio(c_col),
        )

    def get_candidatos_importacion_intensificacion(
        self,
        periodo_origen_id: str,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> list[dict]:
        """Retorna candidatos (desaprobados, ausentes o pendientes) de un período origen."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        per = self.get_periodo_intensificacion(periodo_origen_id, c_col, c_cur)
        alumnos = self.get_alumnos(c_col, c_cur)
        return obtener_candidatos_importacion(per, alumnos)

    def importar_desde_periodo_intensificacion(
        self,
        periodo_destino_id: str,
        alumno_ids: list[str],
        fecha_examen: str,
        temas: str = "",
        tipo: str = "grupo",
        nombre_grupo: str = "",
        colegio: str | None = None,
        curso: str | None = None,
        desaprueba_hasta: int | None = None,
    ) -> tuple[bool, str, list[dict]]:
        """
        Importa alumnos seleccionados al período destino con fecha obligatoria dd-mm-aaaa
        y estado evaluativo inicial limpio (pendiente, sin nota, sin asistencia).
        """
        ok_fec, fec_o_err = validar_fecha_intensificacion(fecha_examen)
        if not ok_fec:
            return False, fec_o_err, []

        ids_limpios = [str(aid).strip() for aid in (alumno_ids or []) if str(aid).strip()]
        if not ids_limpios:
            return False, "Selecciona al menos un alumno para importar.", []

        creados: list[dict] = []
        if str(tipo).strip().lower() == "individual":
            for aid in ids_limpios:
                ok, msg, blq = self.add_bloque_intensificacion(
                    periodo_id=periodo_destino_id,
                    tipo="individual",
                    fecha_examen=fec_o_err,
                    alumno_ids=[aid],
                    temas=temas,
                    colegio=colegio,
                    curso=curso,
                    desaprueba_hasta=desaprueba_hasta,
                )
                if not ok:
                    return False, msg, creados
                if blq:
                    creados.append(blq)
        else:
            ok, msg, blq = self.add_bloque_intensificacion(
                periodo_id=periodo_destino_id,
                tipo="grupo",
                fecha_examen=fec_o_err,
                alumno_ids=ids_limpios,
                temas=temas,
                nombre_grupo=nombre_grupo,
                colegio=colegio,
                curso=curso,
                desaprueba_hasta=desaprueba_hasta,
            )
            if not ok:
                return False, msg, []
            if blq:
                creados.append(blq)

        return True, f"Se importaron {len(ids_limpios)} alumno(s).", creados

    def get_resumen_intensificacion_curso(
        self,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> tuple[int, int]:
        """Retorna (cantidad_periodos, total_examenes) de un curso."""
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        return resumen_conteo_intensificacion_curso(self.get_curso_data(c_col, c_cur))

    def tiene_intensificacion_curso(
        self,
        colegio: str | None = None,
        curso: str | None = None,
    ) -> bool:
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        return tiene_datos_intensificacion_curso(self.get_curso_data(c_col, c_cur))

    def tiene_intensificacion_colegio(self, colegio: str | None = None) -> bool:
        c_col = colegio or self.selected_colegio
        return tiene_datos_intensificacion_colegio(self.get_colegio_data(c_col))

    def get_estadisticas_intensificacion_curso(
        self,
        colegio: str | None = None,
        curso: str | None = None,
        periodo_id: str | None = None,
    ) -> dict:
        c_col = colegio or self.selected_colegio
        c_cur = curso or self.selected_curso
        pid = periodo_id if periodo_id is not None else self.estadisticas_intensif_periodo_id
        return calcular_estadisticas_intensificacion_curso(
            self.get_curso_data(c_col, c_cur),
            periodo_id=pid,
        )

    def get_estadisticas_intensificacion_colegio(
        self,
        colegio: str | None = None,
    ) -> dict:
        c_col = colegio or self.selected_colegio
        return calcular_estadisticas_intensificacion_colegio(self.get_colegio_data(c_col))

    # =========================================================================
    # --- Novedades post-actualización (SPEC-036) ---
    # =========================================================================

    def debe_mostrar_novedades(self) -> bool:
        """
        Retorna True únicamente la primera vez que un usuario con datos previos
        abre la aplicación tras actualizar a VERSION_NOVEDADES_ACTUAL.
        En instalaciones nuevas (base vacía), registra la versión silenciosamente.
        """
        if self.is_database_empty():
            gestor_datos.guardar_ultima_version_novedades(VERSION_NOVEDADES_ACTUAL)
            return False
        ultima_vista = gestor_datos.leer_ultima_version_novedades()
        return ultima_vista != VERSION_NOVEDADES_ACTUAL

    def marcar_novedades_vistas(self) -> bool:
        """Marca como vistas las novedades de VERSION_NOVEDADES_ACTUAL."""
        return gestor_datos.guardar_ultima_version_novedades(VERSION_NOVEDADES_ACTUAL)

    # =========================================================================
    # --- Aviso de calificación en Google Play ---
    # =========================================================================

    def evaluar_aviso_calificacion(
        self,
        *,
        hoy: date | None = None,
        rng_val: float | None = None,
    ) -> bool:
        """
        Registra una apertura de la app y determina si corresponde mostrar el
        cartel aleatorio para calificar Notaly en Google Play.
        Solo deja de mostrarse definitivamente cuando el usuario califica.
        """
        estado = gestor_datos.leer_estado_calificacion_app()
        if estado.get("calificado"):
            return False

        fecha_hoy = hoy or date.today()
        hoy_str = fecha_hoy.isoformat()

        aperturas = int(estado.get("aperturas", 0)) + 1
        primera_str = estado.get("primera_fecha") or hoy_str
        ultimo_aviso_str = estado.get("ultimo_aviso_fecha")

        nuevo_estado = {
            "calificado": False,
            "aperturas": aperturas,
            "primera_fecha": primera_str,
            "ultimo_aviso_fecha": ultimo_aviso_str,
        }
        gestor_datos.guardar_estado_calificacion_app(nuevo_estado)

        if aperturas < CALIFICACION_MIN_APERTURAS:
            return False

        try:
            primera_fecha = date.fromisoformat(primera_str)
        except (TypeError, ValueError):
            primera_fecha = fecha_hoy
        if (fecha_hoy - primera_fecha).days < CALIFICACION_MIN_DIAS_USO:
            return False

        if ultimo_aviso_str:
            try:
                ultimo_aviso = date.fromisoformat(ultimo_aviso_str)
                if (fecha_hoy - ultimo_aviso).days < CALIFICACION_COOLDOWN_DIAS:
                    return False
            except (TypeError, ValueError):
                pass

        valor_azar = rng_val if rng_val is not None else random.random()
        return valor_azar < CALIFICACION_PROBABILIDAD

    def marcar_calificacion_completada(self, *, hoy: date | None = None) -> bool:
        """Marca definitivamente que el usuario fue a calificar la app."""
        estado = gestor_datos.leer_estado_calificacion_app()
        fecha_hoy = (hoy or date.today()).isoformat()
        estado["calificado"] = True
        if not estado.get("primera_fecha"):
            estado["primera_fecha"] = fecha_hoy
        estado["ultimo_aviso_fecha"] = fecha_hoy
        return gestor_datos.guardar_estado_calificacion_app(estado)

    def marcar_calificacion_pospuesta(self, *, hoy: date | None = None) -> bool:
        """Registra que el usuario pospuso el aviso para aplicar el cooldown."""
        estado = gestor_datos.leer_estado_calificacion_app()
        if estado.get("calificado"):
            return True
        fecha_hoy = (hoy or date.today()).isoformat()
        if not estado.get("primera_fecha"):
            estado["primera_fecha"] = fecha_hoy
        estado["ultimo_aviso_fecha"] = fecha_hoy
        return gestor_datos.guardar_estado_calificacion_app(estado)




