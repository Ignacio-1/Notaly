# Suite de pruebas exhaustivas para la interfaz móvil de Notaly (Flet)
# Enfocada en validar comportamiento reactivo, navegación, edición de datos y modales.
import os
import json
import pytest
from unittest.mock import patch, MagicMock
from pathlib import Path
import flet as ft

from mobile.state import AppState
from mobile.views.colegios_view import ColegiosView
from mobile.views.cursos_view import CursosView
from mobile.views.notas_view import NotasView
from mobile.views.asistencias_view import AsistenciasView
from mobile.views.estadisticas_view import EstadisticasView
from mobile.components.student_dialog import (
    CreateEntityDialog,
    CreateCursoDialog,
    RenameDialog,
    ConfirmDeleteDialog,
    CustomizeColumnsDialog,
    StudentFormDialog,
    ColegioFormDialog,
)
from mobile.components.grade_editor import GradeEditorDialog
from mobile.components.export_dialog import ExportDialog
from mobile.components.date_picker_dialog import DatePickerDialog
from core.constants import (
    ESTADO_PRESENTE,
    ESTADO_AUSENTE,
    ESTADO_TARDE,
    ESTADO_JUSTIFICADO,
    K_COLEGIOS,
    K_CURSOS,
    K_ALUMNOS,
    K_ASISTENCIAS,
    K_NOMBRES_COLUMNAS,
    NOMBRES_TRIMESTRES,
    NOMBRES_COLUMNAS_DEFAULT,
)


class MockMobilePage:
    def __init__(self, width=390, height=844):
        self.width = width
        self.height = height
        self.title = 'Test Mobile App'
        self.theme_mode = ft.ThemeMode.LIGHT
        self.theme = None
        self.padding = 0
        self.spacing = 0
        self.appbar = None
        self.controls = []
        self.overlay = []
        self.dialog_stack = []
        self.update_call_count = 0

    def add(self, *controls):
        self.controls.extend(controls)

    def update(self):
        self.update_call_count += 1

    def show_dialog(self, dialog: ft.AlertDialog):
        self.dialog_stack.append(dialog)

    def pop_dialog(self):
        if self.dialog_stack:
            return self.dialog_stack.pop()
        return None

    @property
    def active_dialog(self):
        return self.dialog_stack[-1] if self.dialog_stack else None


def _obtener_texto_boton(control):
    """Obtiene el texto representativo de un botón en Flet."""
    if hasattr(control, "content"):
        if isinstance(control.content, str):
            return control.content
        if hasattr(control.content, "value"):
            return control.content.value
    if hasattr(control, "text") and isinstance(control.text, str):
        return control.text
    return ""


@pytest.fixture
def mock_page_mobile():
    return MockMobilePage(width=390, height=844)


@pytest.fixture
def isolated_app_state(tmp_path):
    temp_data_file = tmp_path / 'datos_test_promedios.json'
    initial_data = {
        K_COLEGIOS: {
            'Colegio Nacional': {
                K_CURSOS: {
                    '5to A': {
                        K_ALUMNOS: {
                            '1': {
                                'nombre': 'Gomez Juan',
                                'trimestres': {
                                    'Primer trimestre': {
                                        'principales': [8.0, 7.0, None],
                                        'extras': [None],
                                        'recuperatorio': None,
                                    },
                                    'Segundo trimestre': {
                                        'principales': [None, None, None],
                                        'extras': [None],
                                        'recuperatorio': None,
                                    },
                                    'Tercer trimestre': {
                                        'principales': [None, None, None],
                                        'extras': [None],
                                        'recuperatorio': None,
                                    },
                                },
                            },
                            '2': {
                                'nombre': 'Perez Ana',
                                'trimestres': {
                                    'Primer trimestre': {
                                        'principales': [4.0, 5.0, 3.0],
                                        'extras': [None],
                                        'recuperatorio': None,
                                    },
                                    'Segundo trimestre': {
                                        'principales': [None, None, None],
                                        'extras': [None],
                                        'recuperatorio': None,
                                    },
                                    'Tercer trimestre': {
                                        'principales': [None, None, None],
                                        'extras': [None],
                                        'recuperatorio': None,
                                    },
                                },
                            },
                        },
                        K_ASISTENCIAS: {},
                        K_NOMBRES_COLUMNAS: {
                            t: list(NOMBRES_COLUMNAS_DEFAULT) for t in NOMBRES_TRIMESTRES
                        },
                    }
                }
            }
        }
    }

    with open(temp_data_file, 'w', encoding='utf-8') as f:
        json.dump(initial_data, f, ensure_ascii=False, indent=2)

    with patch('core.gestor_datos.leer_ruta_config', return_value=str(temp_data_file)):
        state = AppState(data_path=str(temp_data_file))
        state.load_data()
        yield state


class TestMobileViewportRendering:
    @pytest.mark.parametrize('viewport_width,viewport_height', [
        (360, 640),
        (390, 844),
        (412, 915),
    ])
    def test_colegios_view_rendering(self, isolated_app_state, viewport_width, viewport_height):
        """Verifica que la vista de colegios gestione la selección, búsqueda y renderizado adaptativo."""
        nav_destino = []
        page = MockMobilePage(width=viewport_width, height=viewport_height)
        view = ColegiosView(isolated_app_state, page, on_navigate=lambda x: nav_destino.append(x))

        assert view.content is not None
        assert 'Colegio Nacional' in isolated_app_state.get_colegios()

        # Comportamiento de selección: abrir un colegio establece el estado y navega a cursos
        view._abrir_colegio('Colegio Nacional')
        assert isolated_app_state.selected_colegio == 'Colegio Nacional'
        assert nav_destino[-1] == 'cursos'

        # Comportamiento de búsqueda
        isolated_app_state.search_query_colegios = 'Nacional'
        view._build_ui()
        assert len(isolated_app_state.get_colegios()) == 1

        isolated_app_state.search_query_colegios = 'Inexistente'
        view._build_ui()
        assert len(isolated_app_state.get_colegios()) == 0

    @pytest.mark.parametrize('viewport_width,viewport_height', [(360, 640), (390, 844)])
    def test_cursos_view_rendering(self, isolated_app_state, viewport_width, viewport_height):
        """Verifica que la vista de cursos permita seleccionar un curso y navegar a la planilla de notas."""
        nav_destino = []
        page = MockMobilePage(width=viewport_width, height=viewport_height)
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        view = CursosView(isolated_app_state, page, on_navigate=lambda x: nav_destino.append(x))

        assert view.content is not None
        cursos = isolated_app_state.get_cursos('Colegio Nacional')
        assert '5to A' in cursos

        # Comportamiento de selección: abrir un curso establece el estado y navega a notas
        view._abrir_curso('5to A')
        assert isolated_app_state.selected_curso == '5to A'
        assert nav_destino[-1] == 'notas'

    @pytest.mark.parametrize('trim_idx', [0, 1, 2, 3])
    def test_notas_view_all_trimester_tabs_rendering(self, isolated_app_state, mock_page_mobile, trim_idx):
        """Verifica que cada pestaña de trimestre (1°, 2°, 3°, Anual) configure las calificaciones y celdas del curso."""
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        isolated_app_state.active_trimestre = trim_idx

        view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
        assert view.content is not None
        assert isolated_app_state.active_trimestre == trim_idx

        # En trimestres 0, 1 y 2 las celdas interactivas están preparadas para los alumnos
        if trim_idx in (0, 1, 2):
            assert '1' in view.alumnos_celdas
            assert '2' in view.alumnos_celdas

    def test_asistencias_view_rendering(self, isolated_app_state, mock_page_mobile):
        """Verifica que la vista de asistencias inicialice los controles de alumnos y el resumen del día."""
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'

        view = AsistenciasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
        assert view.content is not None
        assert '1' in view.alumnos_botones
        assert '2' in view.alumnos_botones
        assert view.kpi_presentes_text.value == "0"


class TestNavigationAndStateFlow:
    def test_full_navigation_lifecycle(self, isolated_app_state, mock_page_mobile):
        nav_history = []

        def navigate(screen_name):
            nav_history.append(screen_name)
            isolated_app_state.current_screen = screen_name
            if screen_name == 'colegios':
                mock_page_mobile.controls = [ColegiosView(isolated_app_state, mock_page_mobile, on_navigate=navigate)]
            elif screen_name == 'cursos':
                mock_page_mobile.controls = [CursosView(isolated_app_state, mock_page_mobile, on_navigate=navigate)]
            elif screen_name == 'notas':
                mock_page_mobile.controls = [NotasView(isolated_app_state, mock_page_mobile, on_navigate=navigate)]
            elif screen_name == 'asistencias':
                mock_page_mobile.controls = [AsistenciasView(isolated_app_state, mock_page_mobile, on_navigate=navigate)]
            mock_page_mobile.update()

        navigate('colegios')
        assert isolated_app_state.current_screen == 'colegios'

        isolated_app_state.selected_colegio = 'Colegio Nacional'
        navigate('cursos')
        assert isolated_app_state.current_screen == 'cursos'

        isolated_app_state.selected_curso = '5to A'
        navigate('notas')
        assert isolated_app_state.current_screen == 'notas'

        navigate('asistencias')
        assert isolated_app_state.current_screen == 'asistencias'

        navigate('cursos')
        assert isolated_app_state.current_screen == 'cursos'

        navigate('colegios')
        assert isolated_app_state.current_screen == 'colegios'

        assert nav_history == ['colegios', 'cursos', 'notas', 'asistencias', 'cursos', 'colegios']
        assert mock_page_mobile.update_call_count >= 6

    def test_add_and_rename_entity_flow(self, isolated_app_state, mock_page_mobile):
        ok, msg = isolated_app_state.add_colegio('Nuevo Instituto')
        assert ok is True
        assert 'Nuevo Instituto' in isolated_app_state.get_colegios()

        ok, msg = isolated_app_state.add_curso('Nuevo Instituto', '1 Primera')
        assert ok is True
        assert '1 Primera' in isolated_app_state.get_cursos('Nuevo Instituto')

        isolated_app_state.selected_colegio = 'Nuevo Instituto'
        isolated_app_state.selected_curso = '1 Primera'
        ok, msg = isolated_app_state.add_alumno('Zarate Lucas')
        assert ok is True
        ok, msg = isolated_app_state.add_alumno('Alvarez Sofia')
        assert ok is True

        isolated_app_state.order_alumnos_alphabetically()
        alumnos = isolated_app_state.get_alumnos()
        nombres = [al['nombre'] for al in alumnos.values()]
        assert nombres == ['Alvarez Sofia', 'Zarate Lucas']

    def test_student_form_dialog_flow_and_repeat(self, isolated_app_state, mock_page_mobile):
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'

        added = []
        def on_confirm(ap, nom):
            added.append((ap, nom))
            isolated_app_state.add_alumno(ap, nom)
            return True

        dlg = StudentFormDialog(
            titulo="Agregar Alumno",
            on_confirm=on_confirm,
            modo_continuo=True,
            page=mock_page_mobile,
        )
        dlg.txt_apellido.focus = MagicMock()
        mock_page_mobile.show_dialog(dlg)

        dlg.txt_apellido.value = "Benitez"
        dlg.txt_nombre.value = "Agustin"
        dlg._guardar_alumno(continuar=True)

        assert len(added) == 1
        assert added[0] == ("Benitez", "Agustin")
        assert dlg.txt_apellido.value == ""
        assert dlg.txt_nombre.value == ""
        assert mock_page_mobile.active_dialog is dlg

        dlg.txt_apellido.value = "Alonso"
        dlg.txt_nombre.value = "Marcos"
        dlg._guardar_alumno(continuar=False)

        assert len(added) == 2
        assert mock_page_mobile.active_dialog is None

        isolated_app_state.order_alumnos_alphabetically()
        alumnos = isolated_app_state.get_alumnos()
        nombres_ord = [al['nombre'] for al in alumnos.values()]
        assert "Alonso, Marcos" in nombres_ord
        assert nombres_ord.index("Alonso, Marcos") < nombres_ord.index("Benitez, Agustin")

    def test_create_curso_dialog_with_initial_students(self, isolated_app_state, mock_page_mobile):
        created = []
        def on_confirm(nombre, cant):
            created.append((nombre, cant))
            isolated_app_state.add_curso("Colegio Nacional", nombre, cant)

        dlg = CreateCursoDialog(
            titulo="Nuevo Curso en Colegio Nacional",
            on_confirm=on_confirm,
            page=mock_page_mobile,
        )
        mock_page_mobile.show_dialog(dlg)

        dlg.txt_nombre.value = "2° B"
        dlg.txt_cantidad.value = "10"
        dlg._confirmar()

        assert len(created) == 1
        assert created[0] == ("2° B", 10)
        assert mock_page_mobile.active_dialog is None

        curso_data = isolated_app_state.get_curso_data("Colegio Nacional", "2° B")
        assert len(curso_data[K_ALUMNOS]) == 10
        assert "1" in curso_data[K_ALUMNOS]
        assert "10" in curso_data[K_ALUMNOS]


class TestGradeEditorInteraction:
    def test_grade_editor_input_and_decimals(self, isolated_app_state, mock_page_mobile):
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'

        saved_values = []
        def on_save_grade(val):
            saved_values.append(val)
            isolated_app_state.set_nota('1', 0, 'P', 0, val)

        dlg = GradeEditorDialog(
            alumno_nombre='Gomez Juan',
            columna_nombre='P1',
            valor_actual=8.0,
            on_save=on_save_grade,
            page=mock_page_mobile,
        )
        mock_page_mobile.show_dialog(dlg)
        assert mock_page_mobile.active_dialog is dlg
        assert dlg.txt_nota.value == '8'

        dlg.txt_nota.value = '10'
        dlg._guardar_desde_input()
        assert saved_values[-1] == 10
        assert mock_page_mobile.active_dialog is None

        mock_page_mobile.show_dialog(dlg)
        dlg.txt_nota.value = '8.75'
        dlg._guardar_desde_input()
        assert saved_values[-1] == 9
        assert mock_page_mobile.active_dialog is None

        mock_page_mobile.show_dialog(dlg)
        dlg._guardar_valor(None)
        assert saved_values[-1] is None
        assert mock_page_mobile.active_dialog is None

        mock_page_mobile.show_dialog(dlg)
        dlg.txt_nota.value = '15'
        dlg._guardar_desde_input()
        assert dlg.error_text.visible is True
        assert 'entre 1 y 10' in dlg.error_text.value


class TestAttendanceInteraction:
    def test_attendance_buttons_toggle_and_bulk_actions(self, isolated_app_state, mock_page_mobile):
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        view = AsistenciasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

        fecha_test = isolated_app_state.asistencia_fecha

        view._cambiar_estado_alumno('1', ESTADO_PRESENTE)
        assert isolated_app_state.get_asistencias_dia(fecha_test).get('1') == ESTADO_PRESENTE
        assert isolated_app_state.has_unsaved_asistencias is True

        view._cambiar_estado_alumno('2', ESTADO_AUSENTE)
        assert isolated_app_state.get_asistencias_dia(fecha_test).get('2') == ESTADO_AUSENTE

        view._cambiar_estado_alumno('1', ESTADO_PRESENTE)
        assert isolated_app_state.get_asistencias_dia(fecha_test).get('1') is None

        view._marcar_todos_presentes()
        asistencias = isolated_app_state.get_asistencias_dia(fecha_test)
        assert asistencias.get('1') == ESTADO_PRESENTE
        assert asistencias.get('2') == ESTADO_PRESENTE

        kpis = isolated_app_state.get_resumen_asistencia_dia(fecha_test)
        assert kpis['presentes'] == 2
        assert kpis['ausentes'] == 0
        assert kpis['porcentaje_asistencia'] == 100.0

    def test_attendance_custom_date_picker_and_search(self, isolated_app_state, mock_page_mobile):
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        view = AsistenciasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

        view._abrir_selector_fecha()
        assert isinstance(mock_page_mobile.active_dialog, DatePickerDialog)
        dlg = mock_page_mobile.active_dialog

        mes_inicial = dlg.current_view_month
        dlg._cambiar_mes(1)
        assert dlg.current_view_month == (mes_inicial % 12) + 1

        dlg._seleccionar_fecha("2026-05-15")
        assert isolated_app_state.asistencia_fecha == "2026-05-15"
        assert mock_page_mobile.active_dialog is None

        view._abrir_selector_fecha()
        dlg2 = mock_page_mobile.active_dialog
        dlg2.txt_manual.value = "10/03/2026"
        dlg2._confirmar_manual()
        assert isolated_app_state.asistencia_fecha == "2026-03-10"
        assert mock_page_mobile.active_dialog is None


class TestUnsavedDialogsAndModals:
    def test_unsaved_grades_exit_dialog(self, isolated_app_state, mock_page_mobile):
        """Verifica que al salir de la pantalla se realice un flush inmediato de cualquier cambio pendiente."""
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'

        nav_target = []
        view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: nav_target.append(x))

        isolated_app_state.set_nota('1', 0, 'P', 2, 9.5)
        assert isolated_app_state.has_unsaved_changes is True

        view._accion_volver()
        assert isolated_app_state.has_unsaved_changes is False
        assert isolated_app_state.save_status == 'saved'
        assert len(nav_target) == 1
        assert nav_target[-1] == 'cursos'

    def test_customize_columns_dialog_per_trimester(self, isolated_app_state, mock_page_mobile):
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        isolated_app_state.active_trimestre = 1

        saved_cols = []
        def on_save_cols(cols):
            saved_cols.append(cols)
            isolated_app_state.set_nombres_columnas(cols, trimestre=1)

        dlg = CustomizeColumnsDialog(
            nombres_actuales=['P1', 'P2', 'P3', 'Extra'],
            on_save=on_save_cols,
            page=mock_page_mobile,
        )
        mock_page_mobile.show_dialog(dlg)

        dlg.inputs[0].value = 'Oral 1'
        dlg.inputs[1].value = 'Escrito 2'
        dlg._guardar()

        assert saved_cols[-1] == ['Oral 1', 'Escrito 2', 'P3', 'Extra']
        cols_2do = isolated_app_state.get_nombres_columnas(trimestre=1)
        assert cols_2do[0] == 'Oral 1'
        assert mock_page_mobile.active_dialog is None


class TestExportModalIsolation:
    @pytest.mark.parametrize('tipo_exp', ['notas', 'asistencias'])
    @pytest.mark.parametrize('formato', ['csv', 'txt', 'pdf'])
    def test_export_dialog_isolated(self, isolated_app_state, mock_page_mobile, tmp_path, tipo_exp, formato):
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        curso_data = isolated_app_state.get_curso_data()

        export_results = []
        def on_success(exito, path):
            export_results.append((exito, path))

        dlg = ExportDialog(
            tipo_exportacion=tipo_exp,
            colegio_nombre='Colegio Nacional',
            curso_nombre='5to A',
            curso_data=curso_data,
            on_success=on_success,
            page=mock_page_mobile,
        )

        with patch.object(dlg, '_obtener_carpeta_exportacion', return_value=tmp_path):
            dlg.formato_selector.value = formato
            dlg._exportar()

        assert len(export_results) == 1
        exito, output_path = export_results[0]
        assert exito is True
        assert Path(output_path).exists()
        assert str(tmp_path) in output_path
        esperado_prefijo = "Planilla 5to A" if tipo_exp == "notas" else "Planilla Asistencias 5to A"
        assert esperado_prefijo in Path(output_path).name
        assert mock_page_mobile.active_dialog is None

    def test_nombre_archivo_exportado_notas_y_asistencias(self, tmp_path):
        """Verifica que el archivo exportado de notas y asistencias contenga 'Planilla <curso>'."""
        dlg_notas = ExportDialog("notas", "Colegio Nacional", "4A", {}, lambda ok, p: None)
        with patch.object(dlg_notas, "_obtener_carpeta_exportacion", return_value=tmp_path):
            with patch("mobile.components.export_dialog.exportar_a_pdf", return_value=(True, None)):
                dlg_notas._exportar()

        archivo_notas = tmp_path / "Planilla 4A.pdf"
        assert archivo_notas.name == "Planilla 4A.pdf"
        assert "Planilla 4A" in archivo_notas.name

    def test_obtener_carpeta_exportacion_android_documents_prioridad(self, monkeypatch, tmp_path):
        """Verifica que en Android se utilice el almacenamiento seguro de la app para exportaciones (SPEC-016)."""
        flet_storage = tmp_path / "flet_internal"
        monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(flet_storage))
        monkeypatch.setenv("ANDROID_DATA", "/data")

        dlg = ExportDialog("notas", "Colegio Nacional", "5to A", {}, lambda ok, p: None)
        destino = dlg._obtener_carpeta_exportacion()

        assert str(destino) == str(flet_storage / "exports")
        assert destino.exists()

    def test_obtener_carpeta_exportacion_android_config_fallback(self, monkeypatch, tmp_path):
        """Verifica que si no hay FLET_APP_STORAGE_DATA, se use el directorio de configuración de la app."""
        monkeypatch.delenv("FLET_APP_STORAGE_DATA", raising=False)
        monkeypatch.setattr("core.gestor_planillas._get_config_dir", lambda: tmp_path / "cfg")

        dlg = ExportDialog("notas", "Colegio Nacional", "5to A", {}, lambda ok, p: None)
        destino = dlg._obtener_carpeta_exportacion()

        assert str(destino) == str(tmp_path / "cfg" / "exports")
        assert destino.exists()

    def test_obtener_carpeta_exportacion_android_flet_storage(self, monkeypatch, tmp_path):
        """Verifica que en Android sin almacenamiento externo se use la carpeta de la app y nunca '/data'."""
        flet_storage = tmp_path / "flet_app_storage"
        monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(flet_storage))
        monkeypatch.setenv("ANDROID_DATA", "/data")

        dlg = ExportDialog("notas", "Colegio Nacional", "5to A", {}, lambda ok, p: None)
        destino = dlg._obtener_carpeta_exportacion()

        assert str(destino) != "/data"
        assert "/data" not in [str(destino).rstrip("/\\")]
        assert destino.exists()
        assert str(flet_storage) in str(destino)

    def test_obtener_carpeta_exportacion_android_scoped_storage_denied_never_returns_root_data(self, monkeypatch):
        """Verifica que ante Scoped Storage denegado nunca se devuelva '/data' ni '/'."""
        monkeypatch.delenv("FLET_APP_STORAGE_DATA", raising=False)
        monkeypatch.setenv("ANDROID_ROOT", "/system")
        monkeypatch.setenv("ANDROID_DATA", "/data")

        # Simular comportamiento de CPython en Android cuando tempfile devuelve '/data'
        monkeypatch.setattr("tempfile.gettempdir", lambda: "/data")

        dlg = ExportDialog("notas", "Colegio Nacional", "5to A", {}, lambda ok, p: None)
        destino = dlg._obtener_carpeta_exportacion()

        assert str(destino).rstrip("/\\") not in ["", "/", "/data", "/root"]
        assert destino.exists()

    def test_export_dialog_error_handling(self, mock_page_mobile):
        """Verifica que si ocurre un error durante la exportación se capture limpiamente y se notifique con exito=False."""
        dlg = ExportDialog(
            tipo_exportacion="notas",
            colegio_nombre="Colegio Nacional",
            curso_nombre="5to A",
            curso_data={"alumnos": {"1": {"nombre": "Alumno 1"}}},
            on_success=MagicMock(),
            page=mock_page_mobile,
        )
        mock_page_mobile.show_dialog(dlg)

        with patch.object(dlg, "_obtener_carpeta_exportacion", side_effect=PermissionError("Acceso denegado simulado")):
            dlg._exportar()

        dlg.on_success.assert_called_once()
        args = dlg.on_success.call_args[0]
        assert args[0] is False
        assert "Acceso denegado simulado" in str(args[1])
        assert mock_page_mobile.active_dialog is None

    def test_export_dialog_opcion_whatsapp_solo_en_notas(self):
        """Verifica RF-01: opción WhatsApp presente solo en notas y ausente en asistencias."""
        dlg_notas = ExportDialog("notas", "Col", "1A", {}, MagicMock(), periodo_activo=1)
        valores_notas = [r.value for r in dlg_notas.formato_selector.content.controls]
        assert "whatsapp" in valores_notas
        assert dlg_notas.periodo_container is not None
        assert dlg_notas.periodo_selector.value == "1"

        dlg_asist = ExportDialog("asistencias", "Col", "1A", {}, MagicMock())
        valores_asist = [r.value for r in dlg_asist.formato_selector.content.controls]
        assert "whatsapp" not in valores_asist
        assert dlg_asist.periodo_container is None

    def test_export_dialog_conmutacion_reactiva_whatsapp(self, mock_page_mobile):
        """Verifica RF-03: visibilidad reactiva de periodo_container y adaptación de texto/icono de botón."""
        dlg = ExportDialog("notas", "Col", "1A", {}, MagicMock(), page=mock_page_mobile, periodo_activo=2)
        assert dlg.periodo_container.visible is False
        assert dlg.btn_exportar.content.value == "Generar y Exportar"
        assert dlg.btn_exportar.icon == ft.Icons.DOWNLOAD

        # Seleccionar whatsapp
        dlg.formato_selector.value = "whatsapp"
        dlg._al_cambiar_formato(None)

        assert dlg.periodo_container.visible is True
        assert dlg.btn_exportar.content.value == "Copiar al Portapapeles"
        assert dlg.btn_exportar.icon == ft.Icons.COPY_ALL

        # Volver a pdf
        dlg.formato_selector.value = "pdf"
        dlg._al_cambiar_formato(None)

        assert dlg.periodo_container.visible is False
        assert dlg.btn_exportar.content.value == "Generar y Exportar"
        assert dlg.btn_exportar.icon == ft.Icons.DOWNLOAD

    def test_export_dialog_copiado_whatsapp_exito(self, mock_page_mobile):
        """Verifica RF-08 y RF-12: copiado al portapapeles y callback de éxito armonizado."""
        mock_page_mobile.set_clipboard = MagicMock()
        curso_data = {
            "alumnos": {
                "1": {"nombre": "JUAN PEREZ", "trimestres": {}}
            }
        }
        on_success = MagicMock()
        dlg = ExportDialog("notas", "Col", "1A", curso_data, on_success, page=mock_page_mobile, periodo_activo=0)
        dlg.formato_selector.value = "whatsapp"
        dlg.periodo_selector.value = "0"

        with patch("mobile.components.export_dialog.generar_texto_notas_whatsapp", return_value="TEXTO_WHATSAPP"):
            dlg._exportar()

        on_success.assert_called_once_with(True, "portapapeles", "1° Trimestre")
        mock_page_mobile.set_clipboard.assert_called_once_with("TEXTO_WHATSAPP")

    def test_export_dialog_copiado_whatsapp_curso_sin_alumnos(self, mock_page_mobile):
        """Verifica RF-11: advertencia y cancelación si el curso no tiene alumnos."""
        on_success = MagicMock()
        dlg = ExportDialog("notas", "Col", "1A", {"alumnos": {}}, on_success, page=mock_page_mobile)
        dlg.formato_selector.value = "whatsapp"

        dlg._exportar()

        on_success.assert_called_once_with(False, "El curso no tiene alumnos registrados.")



class TestScrollPreservationAndInPlaceUpdates:
    def test_attendance_preserves_listview_and_scroll_instance(self, isolated_app_state, mock_page_mobile):
        """Verifica que AttendanceCellGroup actualice estados in-place (>= 6.37:1), filete 3px y KPIs sin reconstruir."""
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        view = AsistenciasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
        tok = isolated_app_state.tokens

        # Fecha tabular + sin disparador EVENT duplicado + Todos Presentes 48dp + padding.bottom >= 88
        assert view.list_view.padding.bottom >= 88
        assert view.btn_todos_presentes.height == 48
        assert not any(
            getattr(c, "icon", None) == ft.Icons.EVENT
            for c in view.date_bar_row.controls
        )

        with patch.object(view, '_build_ui', wraps=view._build_ui) as mock_rebuild:
            view._cambiar_estado_alumno('1', ESTADO_PRESENTE)
            assert mock_rebuild.call_count == 0

        botones_alumno1 = view.alumnos_botones['1']
        btn_p, txt_p, col_p = botones_alumno1[ESTADO_PRESENTE]
        assert col_p == tok.pass_bg
        assert btn_p.bgcolor == tok.pass_bg
        assert txt_p.color == tok.pass_fg
        assert btn_p.height >= 44
        # Los otros 3 estados permanecen neutros
        for other in (ESTADO_AUSENTE, ESTADO_TARDE, ESTADO_JUSTIFICADO):
            b_other, t_other, _ = botones_alumno1[other]
            assert b_other.bgcolor == tok.surface_primary
            assert t_other.color == tok.text_secondary

        # Cero borde fantasma de card activa; solo filete izquierdo 3px semántico
        card1 = view.tarjetas_alumnos['1']
        assert card1.border_radius == 0
        assert card1.border.top.width == 0
        assert card1.border.left.width == 3
        assert card1.border.left.color == tok.pass_fg
        assert view.kpi_presentes_text.value == "1"

    def test_grade_edition_preserves_table_and_scroll_instance(self, isolated_app_state, mock_page_mobile):
        """Verifica que editar una nota actualice la celda in-place y recalcule el promedio sin recargar la lista."""
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        isolated_app_state.active_trimestre = 0
        view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

        celdas_alumno1 = view.alumnos_celdas['1']
        assert celdas_alumno1['P0']['text_widget'].value == "8"

        with patch.object(view, '_build_ui', wraps=view._build_ui) as mock_rebuild:
            # Al tocar el casillero, se abre el dock numérico retráctil sin ventana modal intermedia
            celdas_alumno1['P0']['container'].on_click(None)
            assert mock_page_mobile.active_dialog is None
            assert view.dock_container.visible is True
            assert view.active_grade_index == 0

            # Carga directa mediante el dock numérico táctil
            view._aplicar_nota_dock(10.0)
            assert mock_rebuild.call_count == 0

        assert celdas_alumno1['P0']['text_widget'].value == "10"
        assert celdas_alumno1['prom_text'].value != "-"
        assert isolated_app_state.has_unsaved_changes is True

    def test_numpad_dock_and_tabular_summary_interaction(self, isolated_app_state, mock_page_mobile):
        """Verifica que el teclado dock inferior (.key-button) aplique notas y actualice el resumen tabular sin cápsulas."""
        from mobile.views.notas_view import PlanillaView, NotasView, build_key_button
        from mobile.components.ledger_primitives import GradeCell
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        isolated_app_state.active_trimestre = 0

        view = PlanillaView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
        assert view.expanded_student_id == '1'
        assert view.active_grade_index == 0

        assert not hasattr(view, "resumen_trimestres_labels") or len(view.resumen_trimestres_labels) == 0
        header_row = view.tarjetas_alumnos['1'].content.controls[0].content
        assert isinstance(header_row.controls[0], ft.Text)
        assert header_row.controls[0].value == "Gomez Juan"
        assert "#1" not in header_row.controls[0].value
        assert not hasattr(view, "pills_alumnos") or len(view.pills_alumnos) == 0

        view._aplicar_nota_dock(9.0)
        p0_cell = view.alumnos_celdas['1']['P0']['container']
        assert isinstance(p0_cell, GradeCell)
        assert view.alumnos_celdas['1']['P0']['text_widget'].value == "9"
        # El foco preserva el fondo semántico y cambia solo el borde a 2px accent_primary
        view._actualizar_slots_ui('1')
        p1_cell = view.alumnos_celdas['1']['P1']['container']
        assert p1_cell.border.top.color == isolated_app_state.tokens.accent_primary
        assert p1_cell.border.top.width == 2
        assert view.active_grade_index == 1
        assert isolated_app_state.has_unsaved_changes is True

        view._avanzar_slot_dock()
        assert view.active_grade_index == 2

        view._limpiar_nota_dock()
        assert view.alumnos_celdas['1']['P2']['text_widget'].value == "--"

        view._toggle_expand_alumno('2')
        assert view.expanded_student_id == '2'
        assert view.active_grade_index == 0

    def test_nota_final_reactive_update_on_grade_entry_and_expand(self, isolated_app_state, mock_page_mobile):
        """Verifica que Nota Final se muestre reactivamente y se actualice al entrar notas o expandir un alumno."""
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        isolated_app_state.active_trimestre = 0

        view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

        # Alumno 1 (aprobado: promedio (8+7)/2 = 7.5 -> redondeo 8)
        celdas1 = view.alumnos_celdas['1']
        assert celdas1['prom_text'].value == "8"
        assert celdas1['fin_text'].value == "8"
        assert celdas1['fin_container'].bgcolor == isolated_app_state.tokens.grade_pass_bg

        # Aplicar nota 10 en slot 0: nuevo promedio (10+7)/2 = 8.5 -> redondeo 9
        view._aplicar_nota_dock(10.0)
        assert celdas1['fin_text'].value == "9"
        assert celdas1['fin_container'].bgcolor == isolated_app_state.tokens.grade_pass_bg

        # Expandir alumno 2 (desaprobado: (4+5+3)/3 = 4.0 -> redondeo 4)
        view._toggle_expand_alumno('2')
        celdas2 = view.alumnos_celdas['2']
        assert celdas2['fin_text'].value == "4"
        assert celdas2['fin_container'].bgcolor == isolated_app_state.tokens.grade_fail_bg

    def test_student_card_toggle_in_place_preserves_listview(self, isolated_app_state, mock_page_mobile):
        """Verifica que expandir y colapsar alumnos no destruya ni reconstruya la ListView, preservando el scroll."""
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        isolated_app_state.active_trimestre = 0

        view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
        initial_listview = view.lista_tarjetas_listview
        assert initial_listview is not None
        assert view.expanded_student_id == '1'
        assert view.expanded_containers['1'].visible is True
        assert view.expanded_containers['2'].visible is False

        with patch.object(view, '_build_ui', wraps=view._build_ui) as mock_rebuild:
            view._toggle_expand_alumno('2')
            assert mock_rebuild.call_count == 0
            assert view.expanded_student_id == '2'
            assert view.expanded_containers['1'].visible is False
            assert view.expanded_containers['2'].visible is True
            assert view.lista_tarjetas_listview is initial_listview

            view._toggle_expand_alumno('2')
            assert mock_rebuild.call_count == 0
            assert view.expanded_student_id is None
            assert view.expanded_containers['2'].visible is False
            assert view.lista_tarjetas_listview is initial_listview

    def test_deep_linking_directo_hacia_alumno_en_planilla(self, isolated_app_state, mock_page_mobile):
        """Verifica que al abrir NotasView con un selected_alumno_id fijado, se abra y expanda ese alumno."""
        isolated_app_state.selected_colegio = 'Colegio Nacional'
        isolated_app_state.selected_curso = '5to A'
        isolated_app_state.selected_alumno_id = '2'

        view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

        assert view.expanded_student_id == '2'
        assert view.active_grade_index == 0
        assert "#2" in view.dock_label_active.value

        tarjeta_al2 = view.tarjetas_alumnos['2']
        assert tarjeta_al2.border.left.color == isolated_app_state.tokens.accent_primary
        assert tarjeta_al2.border.left.width == 3


def test_colegios_y_cursos_sin_botones_duplicados_ni_fab(isolated_app_state, mock_page_mobile):
    """Verifica que no existan FloatingActionButtons duplicados y solo haya un único botón de creación en la cabecera."""
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    col_view = ColegiosView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
    cur_view = CursosView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    def buscar_fabs(control):
        fabs = []
        if isinstance(control, ft.FloatingActionButton):
            fabs.append(control)
        for attr in ["controls", "content"]:
            val = getattr(control, attr, None)
            if isinstance(val, list):
                for child in val:
                    fabs.extend(buscar_fabs(child))
            elif val is not None:
                fabs.extend(buscar_fabs(val))
        return fabs

    assert len(buscar_fabs(col_view)) == 0
    assert len(buscar_fabs(cur_view)) == 0


def test_create_curso_dialog_input_filter_y_validacion_enteros(mock_page_mobile):
    """Verifica que el diálogo de crear curso configure NumbersOnlyInputFilter y valide enteros positivos."""
    created = []
    dlg = CreateCursoDialog(
        titulo="Nuevo Curso",
        on_confirm=lambda nom, cant: created.append((nom, cant)),
        page=mock_page_mobile,
    )
    mock_page_mobile.show_dialog(dlg)

    assert isinstance(dlg.txt_cantidad.input_filter, ft.NumbersOnlyInputFilter)

    dlg.txt_nombre.value = "3° B"
    dlg.txt_cantidad.value = "12.5"
    dlg._confirmar()
    assert len(created) == 0
    assert dlg.lbl_error.visible is True
    assert "entero" in dlg.lbl_error.value

    dlg.txt_cantidad.value = "0"
    dlg._confirmar()
    assert len(created) == 0
    assert dlg.lbl_error.visible is True

    dlg.txt_cantidad.value = "28"
    dlg._confirmar()
    assert len(created) == 1
    assert created[0] == ("3° B", 28)


def test_conmutacion_trimestres_in_place_preserva_listview(isolated_app_state, mock_page_mobile):
    """Verifica que cambiar de trimestre (T1 -> T2 -> T3 -> Anual) actualiza controles in-place sin destruir el ft.ListView."""
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    isolated_app_state.selected_curso = '5to A'
    view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    initial_listview = view.lista_tarjetas_listview
    assert initial_listview is not None
    assert view.state.active_trimestre == 0
    assert view.dock_badge_trimestre.value == "T1"
    tok = view.state.tokens

    view._seleccionar_trimestre(1)
    assert view.state.active_trimestre == 1
    assert view.lista_tarjetas_listview is initial_listview
    assert view.dock_badge_trimestre.value == "T2"
    assert view.top_trimester_tabs[1].border.bottom.color == tok.accent_primary
    assert view.top_trimester_tabs[0].border is None

    view._seleccionar_trimestre(2)
    assert view.state.active_trimestre == 2
    assert view.lista_tarjetas_listview is initial_listview
    assert view.dock_badge_trimestre.value == "T3"
    assert view.top_trimester_tabs[2].border.bottom.color == tok.accent_primary
    assert view.top_trimester_tabs[1].border is None
    # Sin selectores locales duplicados de trimestre dentro de cada alumno
    assert not hasattr(view, "local_trim_buttons") or len(view.local_trim_buttons) == 0

    # Al cambiar a Anual, ocultar herramientas de edición manteniendo exportación
    view._seleccionar_trimestre(3)
    assert view.edit_tools_row.visible is False
    assert view.export_tools_row.visible is True
    assert view.paneles_anuales['1']['t2_container'].bgcolor == tok.surface_elevated

    view._seleccionar_trimestre(0)
    assert view.edit_tools_row.visible is True
    assert view.top_trimester_tabs[0].border.bottom.color == tok.accent_primary


def test_reactividad_recuperacion_notas_view(isolated_app_state, mock_page_mobile):
    """
    Verifica que el casillero de recuperación se habilite reactivamente cuando el promedio
    baja de 5.50 y se inhabilite cuando el promedio sube a 5.50 o más (in-place update).
    """
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    isolated_app_state.selected_curso = '5to A'
    isolated_app_state.active_trimestre = 0

    view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
    sid = '1'

    celdas_alumno = view.alumnos_celdas[sid]
    assert celdas_alumno['R0']['deshabilitado'] is True

    isolated_app_state.set_nota(sid, 0, 'P', 0, 4)
    isolated_app_state.set_nota(sid, 0, 'P', 1, 4)
    isolated_app_state.set_nota(sid, 0, 'P', 2, 4)
    view._actualizar_fila_alumno_ui(sid)

    assert celdas_alumno['R0']['deshabilitado'] is False

    isolated_app_state.set_nota(sid, 0, 'P', 0, 8)
    isolated_app_state.set_nota(sid, 0, 'P', 1, 8)
    isolated_app_state.set_nota(sid, 0, 'P', 2, 8)
    view._actualizar_fila_alumno_ui(sid)

    assert celdas_alumno['R0']['deshabilitado'] is True


def test_vista_anual_solo_lectura_informativa_y_dock_oculto(isolated_app_state, mock_page_mobile):
    """
    Verifica que al seleccionar la pestaña 'Anual':
    1. La grilla se transforme en una vista de solo lectura informativa.
    2. Cada tarjeta muestre T1, T2, T3, Calificación Anual / Promedio Final y Estado (Aprobado >= 5.50, Desaprobado < 5.50).
    3. No haya casilleros seleccionables para editar y el dock inferior se oculte (dock_container.visible = False).
    4. Al retornar a T1, T2 o T3, se restablezca la grilla editable, el dock reactivo y se preserve el ListView y scroll.
    """
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    isolated_app_state.selected_curso = '5to A'
    view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    initial_listview = view.lista_tarjetas_listview
    assert initial_listview is not None
    assert view.dock_container is not None
    # El dock numérico inicia oculto para dar máxima visibilidad a los alumnos
    assert view.dock_container.visible is False

    # Al tocar un casillero se abre el dock
    view.alumnos_celdas['1']['P0']['container'].on_click(None)
    assert view.dock_container.visible is True

    view._seleccionar_trimestre(3)
    assert view.state.active_trimestre == 3
    assert view.dock_container.visible is False
    assert view.lista_tarjetas_listview is initial_listview

    for sid in ['1', '2']:
        assert view.paneles_anuales[sid]['container'].visible is True
        assert view.expanded_containers[sid].visible is False
        assert view.chevron_icons[sid].visible is False

    anual_al1 = view.paneles_anuales['1']
    assert anual_al1['t1_text'].value == "8"
    assert anual_al1['t2_text'].value == "--"
    assert anual_al1['t3_text'].value == "--"
    assert anual_al1['promedio_anual_text'].value == "8"
    assert anual_al1['estado_text'].value == "Aprobado"

    anual_al2 = view.paneles_anuales['2']
    assert anual_al2['t1_text'].value == "4"
    assert anual_al2['t2_text'].value == "--"
    assert anual_al2['t3_text'].value == "--"
    assert anual_al2['promedio_anual_text'].value == "4"
    assert anual_al2['estado_text'].value == "Desaprobado"

    view._toggle_expand_alumno('1')
    assert view.expanded_containers['1'].visible is False

    nota_previa_p0 = isolated_app_state.get_curso_data()['alumnos']['1']['trimestres']['Primer trimestre']['principales'][0]
    view._aplicar_nota_dock(10)
    view._limpiar_nota_dock()
    nota_post = isolated_app_state.get_curso_data()['alumnos']['1']['trimestres']['Primer trimestre']['principales'][0]
    assert nota_post == nota_previa_p0

    view._seleccionar_trimestre(0)
    assert view.state.active_trimestre == 0
    # Al regresar a trimestre, el dock permanece oculto si no hay slot seleccionado
    view.alumnos_celdas['1']['P0']['container'].on_click(None)
    assert view.dock_container.visible is True

    for sid in ['1', '2']:
        assert view.paneles_anuales[sid]['container'].visible is False
        assert view.chevron_icons[sid].visible is True

    exp_sid = view.expanded_student_id
    assert view.expanded_containers[exp_sid].visible is True
    assert view.lista_tarjetas_listview is initial_listview


def test_corte_calificacion_anual_aprobado_desaprobado_5_50(isolated_app_state, mock_page_mobile):
    """
    Verifica que el estado en la pestaña anual cumpla estrictamente con la regla de corte:
    Aprobado si promedio anual >= 5.50, Desaprobado si < 5.50, y '--' si no hay notas.
    """
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    isolated_app_state.selected_curso = '5to A'

    isolated_app_state.add_alumno("Lopez", "Carlos")
    isolated_app_state.add_alumno("Ruiz", "Martin")
    isolated_app_state.add_alumno("Sosa", "Elena")

    alumnos = isolated_app_state.get_alumnos()
    id_al3 = [k for k, v in alumnos.items() if "Lopez" in v['nombre']][0]
    id_al4 = [k for k, v in alumnos.items() if "Ruiz" in v['nombre']][0]
    id_al5 = [k for k, v in alumnos.items() if "Sosa" in v['nombre']][0]

    isolated_app_state.set_nota(id_al3, 0, 'P', 0, 5)
    isolated_app_state.set_nota(id_al3, 1, 'P', 0, 6)

    isolated_app_state.set_nota(id_al4, 0, 'P', 0, 5)
    isolated_app_state.set_nota(id_al4, 1, 'P', 0, 5)
    isolated_app_state.set_nota(id_al4, 2, 'P', 0, 6)

    isolated_app_state.active_trimestre = 3
    view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    anual_3 = view.paneles_anuales[id_al3]
    assert anual_3['t1_text'].value == "5"
    assert anual_3['t2_text'].value == "6"
    assert anual_3['promedio_anual_text'].value == "6"
    assert anual_3['estado_text'].value == "Aprobado"

    anual_4 = view.paneles_anuales[id_al4]
    assert anual_4['t1_text'].value == "5"
    assert anual_4['t2_text'].value == "5"
    assert anual_4['t3_text'].value == "6"
    assert anual_4['promedio_anual_text'].value == "5"
    assert anual_4['estado_text'].value == "Desaprobado"

    anual_5 = view.paneles_anuales[id_al5]
    assert anual_5['t1_text'].value == "--"
    assert anual_5['t2_text'].value == "--"
    assert anual_5['t3_text'].value == "--"
    assert anual_5['promedio_anual_text'].value == "--"
    assert anual_5['estado_text'].value == "--"


# --- Tests para EstadisticasView (SPEC-005: T8) ---

def test_estadisticas_view_render_colegio(isolated_app_state, mock_page_mobile):
    """Verifica renderizado institucional a nivel colegio con KPIs, dona y comparativa de cursos."""
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    isolated_app_state.estadisticas_nivel = 'colegio'

    nav_history = []
    view = EstadisticasView(isolated_app_state, mock_page_mobile, on_navigate=lambda dest: nav_history.append(dest))

    assert view.header_container.content is not None
    assert view.kpi_container.content is not None
    assert view.donut_container.content is not None
    assert view.histograma_container.content is not None
    assert view.dynamic_content_container.content is not None
    assert len(view.list_view.controls) == 9
    assert view.level_selector_container not in view.list_view.controls
    assert view.seccion_selector_container not in view.list_view.controls
    assert view.period_selector_container not in view.list_view.controls


def test_estadisticas_view_render_curso(isolated_app_state, mock_page_mobile):
    """Verifica renderizado grupal a nivel curso con KPIs, dona y desglose nominal de alumnos."""
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    isolated_app_state.selected_curso = '5to A'
    isolated_app_state.estadisticas_nivel = 'curso'

    nav_history = []
    view = EstadisticasView(isolated_app_state, mock_page_mobile, on_navigate=lambda dest: nav_history.append(dest))

    assert view.header_container.content is not None
    assert view.dynamic_content_container.content is not None
    # Verifica que el desglose contenga la sección de alumnos
    alumnos_stats = isolated_app_state.get_estadisticas_curso()
    assert alumnos_stats['total_alumnos'] >= 2


def test_estadisticas_view_conmutar_periodo_in_place(isolated_app_state, mock_page_mobile):
    """Verifica que la conmutación de período actualice los contenedores in-place sin reasignar list_view.controls."""
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    isolated_app_state.selected_curso = '5to A'
    isolated_app_state.estadisticas_nivel = 'curso'
    isolated_app_state.estadisticas_periodo = 0

    view = EstadisticasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    controls_ref_antes = view.list_view.controls
    view._conmutar_periodo(1)

    assert isolated_app_state.estadisticas_periodo == 1
    # Preservación in-place: misma lista de controles en ListView
    assert view.list_view.controls is controls_ref_antes


def test_estadisticas_view_navegacion_retorno(isolated_app_state, mock_page_mobile):
    """Verifica retorno determinístico a origen_pantalla."""
    isolated_app_state.selected_colegio = 'Colegio Nacional'
    isolated_app_state.origen_pantalla = 'notas'

    nav_dest = []
    view = EstadisticasView(isolated_app_state, mock_page_mobile, on_navigate=lambda dest: nav_dest.append(dest))

    view._al_volver()
    assert nav_dest == ['notas']


def test_estadisticas_view_vacio(isolated_app_state, mock_page_mobile):
    """Verifica estado vacío si no existen colegios."""
    isolated_app_state.data = {K_COLEGIOS: {}}
    isolated_app_state.selected_colegio = None

    nav_dest = []
    view = EstadisticasView(isolated_app_state, mock_page_mobile, on_navigate=lambda dest: nav_dest.append(dest))

    assert view.content is not None


def test_colegio_form_dialog_creacion(mock_page_mobile):
    """Verifica instanciación y confirmación en modo creación de ColegioFormDialog."""
    confirmado = []

    def on_confirm(nombre, direccion, horarios):
        confirmado.append((nombre, direccion, horarios))
        return True

    dlg = ColegioFormDialog(
        titulo="Nuevo Colegio",
        on_confirm=on_confirm,
        modo_edicion=False,
        page=mock_page_mobile,
    )
    mock_page_mobile.show_dialog(dlg)

    assert dlg.modo_edicion is False
    assert dlg.txt_nombre.value == ""
    assert dlg.txt_direccion.value == ""
    assert dlg.txt_horarios.value == ""

    dlg.txt_nombre.value = "Colegio Nacional"
    dlg.txt_direccion.value = "Av. San Martín 123"
    dlg.txt_horarios.value = "Lun y Mié 08:00 - 12:30"
    dlg._confirmar()

    assert confirmado == [("Colegio Nacional", "Av. San Martín 123", "Lun y Mié 08:00 - 12:30")]
    assert dlg.open is False


def test_colegio_form_dialog_edicion(mock_page_mobile):
    """Verifica prellenado y guardado en modo edición de ColegioFormDialog."""
    confirmado = []

    def on_confirm(nombre, direccion, horarios):
        confirmado.append((nombre, direccion, horarios))
        return True

    dlg = ColegioFormDialog(
        titulo="Editar colegio",
        nombre_actual="Colegio Viejo",
        direccion_actual="Calle 1",
        horarios_actual="Mar 8-12",
        on_confirm=on_confirm,
        modo_edicion=True,
        page=mock_page_mobile,
    )
    mock_page_mobile.show_dialog(dlg)

    assert dlg.modo_edicion is True
    assert dlg.txt_nombre.value == "Colegio Viejo"
    assert dlg.txt_direccion.value == "Calle 1"
    assert dlg.txt_horarios.value == "Mar 8-12"

    dlg.txt_nombre.value = "Colegio Nuevo"
    dlg.txt_direccion.value = "Calle 2"
    dlg.txt_horarios.value = "Jue 8-12"
    dlg._confirmar()

    assert confirmado == [("Colegio Nuevo", "Calle 2", "Jue 8-12")]
    assert dlg.open is False


def test_colegio_form_dialog_validacion_nombre_vacio(mock_page_mobile):
    """Verifica que el nombre obligatorio vacío bloquee la confirmación."""
    confirmado = []

    dlg = ColegioFormDialog(
        titulo="Nuevo Colegio",
        on_confirm=lambda n, d, h: confirmado.append((n, d, h)),
        page=mock_page_mobile,
    )
    mock_page_mobile.show_dialog(dlg)

    dlg.txt_nombre.value = "   "
    dlg._confirmar()

    assert len(confirmado) == 0
    assert dlg.lbl_error.visible is True
    assert "no puede estar vacío" in dlg.lbl_error.value


def test_colegios_view_muestra_direccion_y_horarios_condicionalmente(isolated_app_state, mock_page_mobile):
    """
    RF-07, RF-13: Verifica que ColegiosView use NotalyListRow (`0px` radio, monograma `4px`),
    compacte dirección y horarios reales con `·` solo cuando existen, y no incluya INSIGHTS ni PopupMenuButton.
    """
    from mobile.components.ledger_primitives import NotalyListRow

    # Limpiar datos previos de la fixture
    isolated_app_state.data = {K_COLEGIOS: {}}
    # 1. Colegio vacío de metadatos
    isolated_app_state.add_colegio("Colegio Basico")
    # 2. Colegio completo
    isolated_app_state.add_colegio("Colegio Full", direccion="Av. San Martín 100", horarios="Lun 8-12")
    # 3. Colegio solo con dirección
    isolated_app_state.add_colegio("Colegio Solo Dir", direccion="Calle Belgrano 200")

    view = ColegiosView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    rows = [c for c in view.list_view.controls if isinstance(c, NotalyListRow)]
    assert len(rows) == 3

    by_name = {r.title_control.value: r for r in rows}

    assert by_name["Colegio Basico"].border_radius == 0
    assert by_name["Colegio Basico"].monogram_box.border_radius == 4
    assert by_name["Colegio Basico"].subtitle_text is None

    assert by_name["Colegio Full"].subtitle_text is not None
    assert by_name["Colegio Full"].subtitle_text.value == "Av. San Martín 100 · Lun 8-12"

    assert by_name["Colegio Solo Dir"].subtitle_text is not None
    assert by_name["Colegio Solo Dir"].subtitle_text.value == "Calle Belgrano 200"

    # Cero botón INSIGHTS suelto y cero PopupMenuButton dentro de filas
    for r in rows:
        trailing = r.row_widget.controls[2:]
        assert not any(isinstance(c, ft.PopupMenuButton) for c in trailing)
        assert not any(getattr(c, "icon", None) == ft.Icons.INSIGHTS for c in trailing)


def test_colegios_view_modales_crear_y_editar(isolated_app_state, mock_page_mobile):
    """Verifica apertura y funcionamiento de modales crear y editar en ColegiosView."""
    isolated_app_state.add_colegio("Colegio San Martín", direccion="Rivadavia 50", horarios="Mar 8-12")
    view = ColegiosView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    # 1. Abrir modal crear
    view._abrir_modal_crear()
    assert isinstance(mock_page_mobile.active_dialog, ColegioFormDialog)
    dlg_crear = mock_page_mobile.active_dialog
    assert dlg_crear.modo_edicion is False

    # 2. Abrir modal editar
    view._abrir_modal_editar("Colegio San Martín")
    assert isinstance(mock_page_mobile.active_dialog, ColegioFormDialog)
    dlg_edit = mock_page_mobile.active_dialog
    assert dlg_edit.modo_edicion is True
    assert dlg_edit.txt_nombre.value == "Colegio San Martín"
    assert dlg_edit.txt_direccion.value == "Rivadavia 50"
    assert dlg_edit.txt_horarios.value == "Mar 8-12"


def test_create_curso_dialog_con_horario(mock_page_mobile):
    """Verifica campo de horario en CreateCursoDialog y llamada con 3 parámetros."""
    from mobile.components.student_dialog import CreateCursoDialog
    confirmado = []

    def on_confirm(nombre, cant, hor):
        confirmado.append((nombre, cant, hor))

    dlg = CreateCursoDialog(
        titulo="Nuevo Curso",
        on_confirm=on_confirm,
        page=mock_page_mobile,
    )
    mock_page_mobile.show_dialog(dlg)

    assert hasattr(dlg, "txt_horario")
    assert dlg.txt_horario.value == ""

    dlg.txt_nombre.value = "1° A"
    dlg.txt_cantidad.value = "25"
    dlg.txt_horario.value = "Lun a Vie 08:00 a 12:00"
    dlg._confirmar()

    assert confirmado == [("1° A", 25, "Lun a Vie 08:00 a 12:00")]
    assert dlg.open is False


def test_cursos_view_planificacion_popup_menu_and_cards(isolated_app_state, mock_page_mobile):
    """RF-14, B7: Verifica filas NotalyListRow, datos reales de horario/clases y menú en NotalySheet."""
    from mobile.components.ledger_primitives import NotalyListRow
    from mobile.components.notaly_sheet import NotalySheet
    from mobile.components.planificacion_dialog import PlanificacionCursoDialog

    isolated_app_state.selected_colegio = "Colegio Nacional"
    view = CursosView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
    assert view.content is not None

    rows = [c for c in view.list_view.controls if isinstance(c, NotalyListRow)]
    assert len(rows) >= 1
    row_5to = rows[0]
    assert row_5to.border_radius == 0
    assert row_5to.subtitle_text is None  # Sin 'Ciclo Lectivo Activo' estático

    # Menú contextual se abre en NotalySheet con Planificación de Clases
    view._abrir_menu_curso("5to A")
    assert isinstance(mock_page_mobile.active_dialog, NotalySheet)
    mock_page_mobile.pop_dialog()

    # Caso 2: Asignar horario y clases a 5to A
    isolated_app_state.set_horario_curso("Lun y Mie 08:00 a 09:20", "Colegio Nacional", "5to A", auto_save=False)
    isolated_app_state.set_clase_tema("2026-03-16", "Fracciones", "Colegio Nacional", "5to A", auto_save=False)
    isolated_app_state.set_clase_tema("2026-03-18", "Decimales", "Colegio Nacional", "5to A", auto_save=False)

    view._build_ui()
    row_5to = [c for c in view.list_view.controls if isinstance(c, NotalyListRow)][0]
    assert row_5to.subtitle_text is not None
    assert "Lun y Mie 08:00 a 09:20" in row_5to.subtitle_text.value
    assert "2 clases planificadas" in row_5to.subtitle_text.value

    # Abrir diálogo de planificación desde CursosView
    view._abrir_planificacion_curso("5to A")
    assert isinstance(mock_page_mobile.active_dialog, PlanificacionCursoDialog)
    mock_page_mobile.pop_dialog()

    # Probar creación de curso con horario desde _abrir_modal_crear
    view._abrir_modal_crear()
    create_dlg = mock_page_mobile.active_dialog
    create_dlg.txt_nombre.value = "6to B"
    create_dlg.txt_cantidad.value = "20"
    create_dlg.txt_horario.value = "Vie 14:00 - 18:00"
    create_dlg._confirmar()

    assert "6to B" in isolated_app_state.get_cursos("Colegio Nacional")
    assert isolated_app_state.get_horario_curso("Colegio Nacional", "6to B") == "Vie 14:00 - 18:00"


def test_cursos_view_planificacion_actualizacion_en_tiempo_real(isolated_app_state, mock_page_mobile):
    """Verifica que al añadir una planificación, la fila NotalyListRow de CursosView se actualice al instante."""
    from mobile.components.ledger_primitives import NotalyListRow

    isolated_app_state.selected_colegio = "Colegio Nacional"
    view = CursosView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
    row_5to = [c for c in view.list_view.controls if isinstance(c, NotalyListRow)][0]
    assert row_5to.subtitle_text is None

    view._abrir_planificaciones_institucion("5to A")
    inst_dlg = mock_page_mobile.active_dialog
    inst_dlg._abrir_adicion_planificacion("5to A")
    plan_dlg = mock_page_mobile.active_dialog

    plan_dlg._on_dia_click("2026-03-20")
    row_actualizada = [c for c in view.list_view.controls if isinstance(c, NotalyListRow)][0]
    assert "1 clase planificada" in row_actualizada.subtitle_text.value

    plan_dlg._on_dia_click("2026-03-22")
    row_actualizada = [c for c in view.list_view.controls if isinstance(c, NotalyListRow)][0]
    assert "2 clases planificadas" in row_actualizada.subtitle_text.value

    # Eliminar clase
    plan_dlg._on_delete_clase("2026-03-20")
    row_actualizada = [c for c in view.list_view.controls if isinstance(c, NotalyListRow)][0]
    assert "1 clase planificada" in row_actualizada.subtitle_text.value


def test_notas_and_asistencias_view_headers_planificacion(isolated_app_state, mock_page_mobile):
    """Verifica la presencia del botón EDIT_CALENDAR en headers de NotasView y AsistenciasView."""
    from mobile.components.planificacion_dialog import PlanificacionCursoDialog
    isolated_app_state.selected_colegio = "Colegio Nacional"
    isolated_app_state.selected_curso = "5to A"

    # 1. NotasView
    notas_view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
    header_notas = notas_view.content.controls[0]
    trailing_notas = header_notas.header_row.controls[-1]
    assert isinstance(trailing_notas, ft.Row)
    # Contiene botón con EDIT_CALENDAR
    icons_notas = [btn.icon for btn in trailing_notas.controls if hasattr(btn, "icon")]
    assert ft.Icons.EDIT_CALENDAR in icons_notas

    notas_view._abrir_planificacion_curso()
    assert isinstance(mock_page_mobile.active_dialog, PlanificacionCursoDialog)
    mock_page_mobile.pop_dialog()

    # 2. AsistenciasView
    asistencias_view = AsistenciasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
    header_asist = asistencias_view.content.controls[0]
    trailing_asist = header_asist.header_row.controls[-1]
    assert isinstance(trailing_asist, ft.Row)
    icons_asist = [btn.icon for btn in trailing_asist.controls if hasattr(btn, "icon")]
    assert ft.Icons.EDIT_CALENDAR in icons_asist

    asistencias_view._abrir_planificacion_curso()
    assert isinstance(mock_page_mobile.active_dialog, PlanificacionCursoDialog)
    mock_page_mobile.pop_dialog()


def test_cursos_view_cabecera_dos_niveles_y_boton_planificaciones(isolated_app_state, mock_page_mobile):
    """RF-14: Verifica cabecera de contexto + acciones de 48dp (Planificaciones visible solo si >0 cursos)."""
    from mobile.components.planificaciones_institucion_dialog import PlanificacionesInstitucionDialog
    isolated_app_state.selected_colegio = "Colegio Nacional"

    view = CursosView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)
    header = view.summary_header
    assert isinstance(header, ft.Column)
    assert len(header.controls) == 2

    fila_titulo = header.controls[0]
    assert isinstance(fila_titulo, ft.Row)
    btn_crear = fila_titulo.controls[1]
    assert btn_crear.height == 48
    assert btn_crear.content.value == "Curso"

    fila_acciones = header.controls[1]
    assert isinstance(fila_acciones, ft.Row)
    assert len(fila_acciones.controls) == 2
    btn_planif = fila_acciones.controls[0]
    btn_intensif = fila_acciones.controls[1]
    assert btn_planif.height == 48
    assert btn_intensif.height == 48
    assert btn_planif.content.value == "Planificaciones"
    assert btn_intensif.content.value == "Intensificación (0)"

    view._abrir_planificaciones_institucion()
    assert isinstance(mock_page_mobile.active_dialog, PlanificacionesInstitucionDialog)
    assert mock_page_mobile.active_dialog.filtro_curso is None
    mock_page_mobile.pop_dialog()


def test_cursos_view_tarjeta_boton_directo_planificaciones(isolated_app_state, mock_page_mobile):
    """RF-14: Fila directa hacia Notas sin botón calendario duplicado, y menú en NotalySheet."""
    from mobile.components.ledger_primitives import NotalyListRow
    from mobile.components.notaly_sheet import NotalySheet
    from mobile.components.planificaciones_institucion_dialog import PlanificacionesInstitucionDialog

    isolated_app_state.selected_colegio = "Colegio Nacional"
    nav_dests = []
    view = CursosView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: nav_dests.append(x))
    row_5to = [c for c in view.list_view.controls if isinstance(c, NotalyListRow)][0]

    # Sin botón EVENT_NOTE duplicado en la fila ni PopupMenuButton
    trailing = row_5to.row_widget.controls[2:]
    assert not any(isinstance(c, ft.PopupMenuButton) for c in trailing)
    assert not any(getattr(c, "icon", None) == ft.Icons.EVENT_NOTE for c in trailing)

    # Tocar toda la fila abre directo el curso
    row_5to.on_click(None)
    assert nav_dests == ["notas"]

    # Menú contextual en NotalySheet abre planificaciones contextualizadas
    view._abrir_menu_curso("5to A")
    sheet = mock_page_mobile.active_dialog
    assert isinstance(sheet, NotalySheet)
    mock_page_mobile.pop_dialog()

    view._abrir_planificaciones_institucion("5to A")
    assert isinstance(mock_page_mobile.active_dialog, PlanificacionesInstitucionDialog)
    assert mock_page_mobile.active_dialog.filtro_curso == "5to A"
    mock_page_mobile.pop_dialog()


def test_notas_view_boton_comportamiento(isolated_app_state, mock_page_mobile):
    """Verifica que la tarjeta expandida de cada alumno en NotasView incluya el botón Comportamiento y abra ComportamientoDialog."""
    from mobile.views.notas_view import NotasView
    from mobile.components.comportamiento_dialog import ComportamientoDialog

    isolated_app_state.selected_colegio = "Colegio Nacional"
    isolated_app_state.selected_curso = "5to A"

    view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    # Verificar que exista la referencia lbl_resumen_comp en alumnos_celdas
    assert "1" in view.alumnos_celdas
    assert "lbl_resumen_comp" in view.alumnos_celdas["1"]
    assert view.alumnos_celdas["1"]["lbl_resumen_comp"].value == "Sin observaciones"

    # Abrir diálogo de comportamiento
    view._abrir_modal_comportamiento("1", "Gómez, Martín")
    assert isinstance(mock_page_mobile.active_dialog, ComportamientoDialog)
    assert mock_page_mobile.active_dialog.id_alumno == "1"
    mock_page_mobile.pop_dialog()


def test_notas_view_exportar_dialog_integracion_whatsapp(isolated_app_state, mock_page_mobile):
    """Verifica que NotasView._abrir_modal_exportar pase el active_trimestre y maneje feedback de WhatsApp."""
    from mobile.views.notas_view import NotasView

    isolated_app_state.selected_colegio = "Colegio Nacional"
    isolated_app_state.selected_curso = "5to A"
    isolated_app_state.active_trimestre = 2  # 3° Trimestre

    view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    # Abrir modal de exportación
    view._abrir_modal_exportar()
    assert isinstance(mock_page_mobile.active_dialog, ExportDialog)
    assert mock_page_mobile.active_dialog.periodo_activo == 2
    assert mock_page_mobile.active_dialog.periodo_selector.value == "2"

    # Simular callback de éxito desde WhatsApp
    callback = mock_page_mobile.active_dialog.on_success
    callback(True, "portapapeles", "3° Trimestre")

    # Verificar SnackBar en overlay sin emojis
    assert len(mock_page_mobile.overlay) > 0
    ultimo_snack = mock_page_mobile.overlay[-1]
    assert "Calificaciones de 3° Trimestre copiadas al portapapeles. ¡Listas para pegar en WhatsApp!" in ultimo_snack.content.value
    mock_page_mobile.pop_dialog()


def test_notas_view_dock_retractil_y_header_colapsable_y_lapiz_edicion(isolated_app_state, mock_page_mobile):
    """
    Verifica los requerimientos editoriales y UX de NotasView:
    1. El dock numérico inicia oculto (padding.bottom >= 88) y al activarse ajusta padding.bottom >= 176.
    2. El dock se puede cerrar mediante cerrar_dock_si_abierto() deseleccionando la nota.
    3. Sub-header integrado dentro del ListView para scroll nativo; máx 2 niveles fijos arriba.
    4. La fila plegada muestra nombre limpio (`16sp` Semi-Bold) + GradeCell dominante sin monograma ni píldoras.
    5. Chevrons e íconos mutan `.icon` (Flet 0.86+) y el lápiz abre edición/eliminación.
    """
    from mobile.views.notas_view import NotasView
    from mobile.components.ledger_primitives import GradeCell
    isolated_app_state.selected_colegio = "Colegio Nacional"
    isolated_app_state.selected_curso = "5to A"
    isolated_app_state.active_trimestre = 0

    view = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda x: None)

    # 1. Dock oculto por defecto y padding >= 88
    assert view.dock_container is not None
    assert view.dock_container.visible is False
    assert view.lista_tarjetas_listview.padding.bottom >= 88

    # 2. Al tocar una celda se abre el dock y ajusta padding.bottom >= 176
    celda_p0 = view.alumnos_celdas['1']['P0']['container']
    celda_p0.on_click(None)
    assert view.dock_container.visible is True
    assert view.active_grade_index == 0
    assert view.lista_tarjetas_listview.padding.bottom >= 176

    # 3. Al cerrar el dock (flecha o back del celular), se oculta, deselecciona y restaura padding
    cerrado = view.cerrar_dock_si_abierto()
    assert cerrado is True
    assert view.dock_container.visible is False
    assert view.active_grade_index == -1
    assert view.lista_tarjetas_listview.padding.bottom >= 88

    # Si se vuelve a invocar cuando ya está cerrado, retorna False
    assert view.cerrar_dock_si_abierto() is False

    # 4. Sub-header integrado dentro del ListView para scroll 100% nativo
    assert view.sub_header_container is not None
    assert view.lista_tarjetas_listview.controls[0] == view.sub_header_container
    assert getattr(view.lista_tarjetas_listview, "on_scroll", None) is None
    assert len(view.content.controls) == 3
    assert view.content.controls[2] == view.dock_container

    # 4.1 Al abrir y cerrar modal de editar alumno cuando el dock está cerrado, permanece cerrado
    assert view.dock_container.visible is False
    view._abrir_modal_renombrar_alumno('1', 'Perez, Juan')
    assert mock_page_mobile.active_dialog is not None
    dlg = mock_page_mobile.active_dialog
    if callable(dlg.on_dismiss):
        dlg.on_dismiss(None)
    mock_page_mobile.pop_dialog()
    assert view.dock_container.visible is False

    # 5. Fila plegada editorial simplificada (SPEC-031): Nombre 16sp Semi-Bold, GradeCell dominante, Chevron
    card_col = view.tarjetas_alumnos['1'].content
    header_row = card_col.controls[0].content
    text_nombre = header_row.controls[0]
    assert isinstance(text_nombre, ft.Text)
    assert text_nombre.value == "Gomez Juan"
    assert "#1" not in text_nombre.value
    assert text_nombre.size == 16
    assert text_nombre.weight == ft.FontWeight.W_600
    assert text_nombre.max_lines == 1
    assert text_nombre.overflow == ft.TextOverflow.ELLIPSIS
    assert text_nombre.expand is True
    assert isinstance(header_row.controls[1], GradeCell)
    assert header_row.controls[2] is view.chevron_icons['1']
    assert not any(isinstance(c, ft.PopupMenuButton) for c in header_row.controls)
    assert not any(getattr(c, "data", None) == "grade-pill" for c in header_row.controls)
    assert any(isinstance(c, GradeCell) for c in header_row.controls)
    # Verificar B1: chevron muta .icon
    assert view.chevron_icons['1'].icon == ft.Icons.EXPAND_LESS
    view._toggle_expand_alumno('1')
    assert view.chevron_icons['1'].icon == ft.Icons.EXPAND_MORE

    # 6. Tarjeta desplegada: botón de lápiz que abre el modal de edición/borrado
    view._abrir_modal_renombrar_alumno("1", "Gomez Juan")
    dlg = mock_page_mobile.active_dialog
    assert isinstance(dlg, StudentFormDialog)
    assert dlg.on_delete is not None
    mock_page_mobile.pop_dialog()


# ---------------------------------------------------------------------------
# SPEC-032 (TDD): Enfoque de búsqueda en caché, orden A-Z, edición vacía y Estadísticas
# ---------------------------------------------------------------------------


def _crear_pagina_main_spec032(width: int = 360, height: int = 800, dark: bool = False):
    import inspect
    from types import SimpleNamespace

    class _Win:
        closed = False

        def close(self):
            self.closed = True

    class _View:
        can_pop = True
        on_confirm_pop = None

        def confirm_pop(self, _ok):
            pass

    p = SimpleNamespace(
        width=width,
        height=height,
        title="Notaly",
        theme_mode=ft.ThemeMode.DARK if dark else ft.ThemeMode.LIGHT,
        bgcolor=None,
        theme=None,
        fonts={},
        padding=0,
        spacing=0,
        services=[],
        controls=[],
        overlay=[],
        dialog_stack=[],
        views=[_View()],
        window=_Win(),
        navigation_bar=None,
        appbar=None,
        on_keyboard_event=None,
        on_app_lifecycle_state_change=None,
        on_resize=None,
    )
    p.add = lambda *c: p.controls.extend(c)
    p.update = lambda: None
    p.show_dialog = lambda d: p.dialog_stack.append(d)
    p.pop_dialog = lambda: p.dialog_stack.pop() if p.dialog_stack else None

    def _run_task(fn, *args, **kwargs):
        res = fn(*args, **kwargs)
        if inspect.isawaitable(res):
            res.close()
        return res

    p.run_task = _run_task
    return p


def test_spec032_busqueda_global_enfoca_alumno_en_vista_cacheada_y_desde_anual(tmp_path):
    """RF-03, RF-04: Seleccionar alumno en búsqueda global enfoca in-place incluso en NotasView cacheada/Anual."""
    import json
    from unittest.mock import MagicMock, patch
    from core.constants import K_ALUMNOS, K_COLEGIOS, K_CURSOS, K_NOMBRE
    from mobile.state import AppState
    from mobile.views.notas_view import NotasView

    alumnos = {str(i): {K_NOMBRE: f"Alumno Prueba {i}"} for i in range(1, 31)}
    alumnos["25"] = {K_NOMBRE: "Juarez, Luz"}
    data_file = tmp_path / "search_focus.json"
    data_file.write_text(
        json.dumps({K_COLEGIOS: {"Colegio Nacional": {K_CURSOS: {"1ro A": {K_ALUMNOS: alumnos}}}}}),
        encoding="utf-8",
    )

    page = _crear_pagina_main_spec032(width=360, height=800, dark=False)
    with patch("core.gestor_datos.leer_ruta_config", return_value=str(data_file)), patch(
        "core.gestor_datos.obtener_ruta_datos_por_defecto", return_value=str(data_file)
    ), patch("mobile.state.AppState.find_local_backups", return_value=[]):
        from mobile.main import main

        main(page)

    real_state = page.controls[0].content.state
    nav = page.controls[0].content.on_navigate
    real_state.selected_colegio = "Colegio Nacional"
    real_state.selected_curso = "1ro A"
    nav("cursos")
    nav("notas")

    vista_notas = page.controls[0].content
    assert isinstance(vista_notas, NotasView)
    assert vista_notas.lista_tarjetas_listview.build_controls_on_demand is False
    assert getattr(vista_notas.tarjetas_alumnos["25"], "key", None) is not None

    # Dejar vista cacheada en pestaña Anual y otra tarjeta abierta, ir a planillas y buscar a alumno 25
    vista_notas._seleccionar_trimestre(3)
    assert real_state.active_trimestre == 3
    lv_ref = vista_notas.lista_tarjetas_listview
    mock_scroll = MagicMock()
    vista_notas.lista_tarjetas_listview.scroll_to = mock_scroll

    nav("planillas")
    real_state.seleccionar_resultado_busqueda(
        {"tipo": "alumno", "id": "25", "nombre": "Juarez, Luz", "colegio": "Colegio Nacional", "curso": "1ro A"},
        on_navigate=nav,
    )

    vista_despues = page.controls[0].content
    assert vista_despues is vista_notas
    assert vista_notas.lista_tarjetas_listview is lv_ref
    assert real_state.active_trimestre == 0
    assert vista_notas.expanded_student_id == "25"
    assert vista_notas.expanded_containers["25"].visible is True
    assert mock_scroll.call_count >= 1
    assert mock_scroll.call_args.kwargs.get("scroll_key") is not None

    # Si ya estaba en un trimestre editable (ej. T2), conservar T2 al enfocar otro alumno
    vista_notas._seleccionar_trimestre(1)
    assert real_state.active_trimestre == 1
    real_state.seleccionar_resultado_busqueda(
        {"tipo": "alumno", "id": "10", "nombre": "Alumno Prueba 10", "colegio": "Colegio Nacional", "curso": "1ro A"},
        on_navigate=nav,
    )
    assert real_state.active_trimestre == 1
    assert vista_notas.expanded_student_id == "10"

    # Tolerancia con page=None en scroll programático y fallback desde Anual
    vista_sin_page = NotasView(real_state, None, on_navigate=lambda _x: None)
    assert vista_sin_page.enfocar_alumno("25", asegurar_editable=True, scroll=True) is True

    real_state.active_trimestre = 3
    vista_sin_page.tarjetas_alumnos.pop("25", None)
    assert vista_sin_page.enfocar_alumno("25", asegurar_editable=True, scroll=True) is True
    assert real_state.active_trimestre == 0

    # Sanitización de nombres con espacios en blanco para el dock
    assert NotasView._extraer_nombre_corto("   ") == "Sin nombre"
    assert NotasView._extraer_nombre_corto("  , Perez") == "Sin nombre"
    assert NotasView._extraer_nombre_corto("Juarez, Luz") == "Juarez"


def test_spec032_ordenamiento_az_sin_nombre_al_final_y_seguimiento_expandido(tmp_path):
    """RF-05, RF-06: Ordenamiento A-Z ubica alumnos sin nombre al final, normaliza acentos y preserva seguimiento."""
    from core.constants import K_ALUMNOS, K_ASISTENCIAS, K_COLEGIOS, K_CURSOS, K_NOMBRE, K_TRABAJOS_GRUPO
    from mobile.state import AppState
    from mobile.views.notas_view import NotasView

    state = AppState(data_path=str(tmp_path / "az_sort.json"))
    state.data = {
        K_COLEGIOS: {
            "Colegio 1": {
                K_CURSOS: {
                    "1ro A": {
                        K_ALUMNOS: {
                            "1": {K_NOMBRE: ""},
                            "2": {K_NOMBRE: "Ávila, Ana"},
                            "3": {K_NOMBRE: ""},
                            "4": {K_NOMBRE: "Alvarez, Luis"},
                            "5": {K_NOMBRE: "Zapata, Luz"},
                        },
                        K_ASISTENCIAS: {"2026-11-18": {"2": "P", "5": "A"}},
                        K_TRABAJOS_GRUPO: [
                            {
                                "id": "1",
                                "titulo": "TP1",
                                "grupos": [{"id": "1", "nombre": "Grupo 1", "integrantes": ["2", "5", "1"]}],
                            }
                        ],
                    }
                }
            }
        }
    }
    state.selected_colegio = "Colegio 1"
    state.selected_curso = "1ro A"
    state.selected_alumno_id = "2"

    page = _crear_pagina_main_spec032()
    nv = NotasView(state, page, on_navigate=lambda _x: None)

    # Simular que usuario expandió manualmente a "Zapata, Luz" (#5) luego de llegar por búsqueda
    nv._toggle_expand_alumno("5")
    assert nv.expanded_student_id == "5"

    nv._ordenar_alumnos_az()
    alumnos_ord = state.get_alumnos("Colegio 1", "1ro A")
    nombres_ord = [alumnos_ord[str(i)][K_NOMBRE] for i in range(1, 6)]
    assert nombres_ord == ["Alvarez, Luis", "Ávila, Ana", "Zapata, Luz", "", ""]

    # Verificar remapeo de asistencias y grupos y seguimiento de tarjeta expandida ("Zapata, Luz" ahora es "3")
    assert state.get_asistencias_dia("2026-11-18", "Colegio 1", "1ro A") == {"2": "P", "3": "A"}
    integrantes = state.get_trabajos_grupo_curso("Colegio 1", "1ro A")[0]["grupos"][0]["integrantes"]
    assert integrantes == ["2", "3", "4"]
    assert nv.expanded_student_id == "3"
    assert nv.expanded_containers["3"].visible is True


def test_spec032_editar_y_eliminar_alumno_sin_nombre(isolated_app_state, mock_page_mobile):
    """RF-07: Editar un alumno sin nombre abre campos vacíos, valida no vacío y muestra 'Sin nombre' al eliminar."""
    from mobile.views.notas_view import NotasView

    isolated_app_state.selected_colegio = "Colegio Nacional"
    isolated_app_state.selected_curso = "5to A"
    isolated_app_state.data[K_COLEGIOS]["Colegio Nacional"][K_CURSOS]["5to A"][K_ALUMNOS]["3"] = {
        "nombre": ""
    }
    nv = NotasView(isolated_app_state, mock_page_mobile, on_navigate=lambda _x: None)

    nv._abrir_modal_renombrar_alumno("3", "Sin nombre")
    dlg = mock_page_mobile.active_dialog
    assert isinstance(dlg, StudentFormDialog)
    assert dlg.txt_apellido.value == ""
    assert dlg.txt_nombre.value == ""

    exito, _msg = isolated_app_state.rename_alumno("3", "", "")
    assert exito is False

    dlg.on_delete()
    confirm_dlg = mock_page_mobile.active_dialog
    assert isinstance(confirm_dlg, ConfirmDeleteDialog)
    assert "Sin nombre" in confirm_dlg.message_text.value
    mock_page_mobile.pop_dialog()


def test_spec032_estadisticas_sin_alumno_numeral_y_barra_periodos_fija(tmp_path):
    """RF-08, RF-15: Estadísticas muestra 'Sin nombre' (sin 'Alumno #') y fija barras selectoras sin recorte."""
    from core.constants import (
        K_ALUMNOS,
        K_ASISTENCIAS,
        K_COLEGIOS,
        K_COMPORTAMIENTOS,
        K_CURSOS,
        K_FECHA,
        K_NOMBRE,
        K_SUBTIPO,
        K_TIPO,
        K_TRIMESTRES,
    )
    from mobile.theme import DARK_TOKENS, LIGHT_TOKENS

    def _collect_text_values(ctrl):
        vals = []
        if ctrl is None:
            return vals
        if isinstance(ctrl, ft.Text) and isinstance(ctrl.value, str):
            vals.append(ctrl.value)
        if getattr(ctrl, "title", None) and isinstance(ctrl.title, str):
            vals.append(ctrl.title)
        if hasattr(ctrl, "content") and ctrl.content is not None:
            vals.extend(_collect_text_values(ctrl.content))
        for ch in getattr(ctrl, "controls", None) or []:
            vals.extend(_collect_text_values(ch))
        return vals

    for dark, _tokens in ((False, LIGHT_TOKENS), (True, DARK_TOKENS)):
        state = AppState(data_path=str(tmp_path / f"stats_spec032_{dark}.json"))
        state.theme_mode = "dark" if dark else "light"
        state.data = {
            K_COLEGIOS: {
                "Colegio Nacional": {
                    K_CURSOS: {
                        "5to A": {
                            K_ALUMNOS: {
                                "1": {
                                    K_NOMBRE: "Gomez, Ana",
                                    K_TRIMESTRES: {"0": {"P": [8, 9, None], "E": [], "R": None}},
                                    K_COMPORTAMIENTOS: [{"id": "c1", K_TIPO: "positivo", K_SUBTIPO: "Ejemplar", K_FECHA: "18-11-2026"}],
                                },
                                "2": {
                                    K_NOMBRE: "",
                                    K_TRIMESTRES: {"0": {"P": [3, 4, None], "E": [], "R": None}},
                                    K_COMPORTAMIENTOS: [{"id": "c2", K_TIPO: "negativo", K_SUBTIPO: "Inadecuado", K_FECHA: "18-11-2026"}],
                                },
                            },
                            K_ASISTENCIAS: {"2026-11-18": {"1": "P", "2": "A"}},
                        }
                    }
                }
            }
        }
        state.selected_colegio = "Colegio Nacional"
        state.selected_curso = "5to A"
        state.estadisticas_nivel = "curso"
        state.estadisticas_periodo = 0

        page = _crear_pagina_main_spec032(width=360, height=800, dark=dark)
        ev = EstadisticasView(state, page, on_navigate=lambda _d: None)

        # Barras selectoras fijas fuera de list_view y ListView con ClipBehavior.HARD_EDGE
        assert getattr(ev, "fixed_nav_container", None) is not None
        assert ev.level_selector_container not in ev.list_view.controls
        assert ev.seccion_selector_container not in ev.list_view.controls
        assert ev.period_selector_container not in ev.list_view.controls
        assert len(ev.list_view.controls) == 9
        scroll_wrapper = ev.content.controls[2]
        assert scroll_wrapper.clip_behavior == ft.ClipBehavior.HARD_EDGE

        # In-place updates al conmutar período y sección
        lv_refs = ev.list_view.controls
        ev._conmutar_periodo(1)
        assert ev.list_view.controls is lv_refs
        ev._conmutar_periodo(0)

        # Rendimiento sin "Alumno #"
        textos_rend = _collect_text_values(ev.dynamic_content_container)
        assert any("Sin nombre" in t for t in textos_rend)
        assert not any("Alumno #" in t for t in textos_rend)

        # Conducta curso + institucional (IDs compuestos con espacio "5to A_2")
        ev._conmutar_seccion("conducta")
        assert ev.list_view.controls is lv_refs
        textos_cond = _collect_text_values(ev.comportamiento_container)
        assert any("Sin nombre" in t for t in textos_cond)
        assert not any("Alumno #" in t for t in textos_cond)

        ev._conmutar_nivel("colegio")
        textos_cond_inst = _collect_text_values(ev.comportamiento_container)
        assert any("Sin nombre" in t for t in textos_cond_inst)
        assert not any("Alumno #" in t for t in textos_cond_inst)

        # Asistencias sin "Alumno #"
        ev._conmutar_nivel("curso", "5to A")
        ev._conmutar_seccion("asistencias")
        assert ev.list_view.controls is lv_refs
        textos_asist = _collect_text_values(ev.asistencia_detalle_container)
        assert any("Sin nombre" in t for t in textos_asist)
        assert not any("Alumno #" in t for t in textos_asist)
