"""
Suite integral de pruebas para SPEC-037:
- Redondeo opcional por curso (`usar_redondeo`, default True) con herencia sugerida en colegio.
- Matemática pura Decimal ROUND_HALF_UP, cortes exactos, recuperatorio, anual, histograma floor.
- Estadísticas de curso y colegio heterogéneo, fusión en `combinar_datos`, Intensificación.
- Exportaciones TXT, CSV, WhatsApp y PDFs (unificado, seccionado y estadísticas).
- UI Light/Dark en 360dp: diálogos, confirmación Nivel 2, NotasView in-place,
  EstadisticasView (invariante 9 controles / 3 KPIs) y LocalBackupDialog sin '.json'.
"""

from __future__ import annotations

import csv
import io
import json
import zlib
from pathlib import Path
from unittest.mock import MagicMock

import flet as ft
import pytest

from core import gestor_datos
from core.calculos import (
    calcular_distribucion_notas,
    calcular_nota_final_trimestre,
    obtener_estadisticas_colegio,
    obtener_estadisticas_curso,
    procesar_calificaciones_alumno,
)
from core.constants import (
    K_ALUMNOS,
    K_COLEGIOS,
    K_CURSOS,
    K_DESAPRUEBA_HASTA,
    K_EXTRAS,
    K_NOMBRE,
    K_PRINCIPALES,
    K_RECUPERATORIO,
    K_REGIMEN,
    K_TRIMESTRES,
    K_USAR_RECUPERATORIO,
    K_USAR_REDONDEO,
    REGIMEN_TRIMESTRAL,
    TRIM_1,
    TRIM_2,
    TRIM_3,
    formatear_criterio_resumen,
    formatear_nota,
    normalizar_usar_redondeo,
    obtener_corte_aprobacion,
    redondear_2_decimales,
)
from core.exportador import (
    exportar_a_csv,
    exportar_a_pdf,
    exportar_a_texto,
    exportar_estadisticas_a_pdf,
    generar_texto_notas_whatsapp,
)
from core.gestor_datos import fusionar_datos
from core.intensificacion import obtener_alumnos_desaprobados_anual, validar_nota_intensificacion
from mobile.components.ledger_primitives import GradeCell
from mobile.components.local_backup_dialog import LocalBackupDialog
from mobile.components.student_dialog import (
    ColegioFormDialog,
    CreateCursoDialog,
    CursoConfigDialog,
)
from mobile.state import AppState
from mobile.theme import DARK_TOKENS, FONT_MONO, LIGHT_TOKENS, get_grade_triad
from mobile.views.estadisticas_view import EstadisticasView
from mobile.views.notas_view import NotasView


def _fake_page(width: float = 360.0, height: float = 800.0, dark: bool = False) -> MagicMock:
    page = MagicMock()
    page.width = width
    page.height = height
    page.overlay = []
    page.services = []
    page.theme_mode = ft.ThemeMode.DARK if dark else ft.ThemeMode.LIGHT
    page._dialogs_shown = []

    def _show(dlg):
        dlg.open = True
        page._dialogs_shown.append(dlg)

    def _pop():
        if page._dialogs_shown:
            d = page._dialogs_shown.pop()
            d.open = False
            return d
        return None

    page.show_dialog = MagicMock(side_effect=_show)
    page.pop_dialog = MagicMock(side_effect=_pop)
    page.update = MagicMock()
    return page


def _walk_texts(ctrl) -> str:
    partes = []
    val = getattr(ctrl, "value", None)
    if isinstance(val, str) and val.strip():
        partes.append(val)
    lbl = getattr(ctrl, "label", None)
    if isinstance(lbl, str) and lbl.strip():
        partes.append(lbl)
    content = getattr(ctrl, "content", None)
    if content is not None:
        partes.append(_walk_texts(content))
    for attr in ("controls", "actions"):
        hijos = getattr(ctrl, attr, None)
        if isinstance(hijos, list):
            for hijo in hijos:
                partes.append(_walk_texts(hijo))
    return "\n".join(p for p in partes if p)


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Extrae texto legible de streams FlateDecode de FPDF2."""
    textos = []
    pos = 0
    while True:
        idx_s = pdf_bytes.find(b"stream", pos)
        if idx_s == -1:
            break
        start = idx_s + len(b"stream")
        if pdf_bytes[start : start + 2] == b"\r\n":
            start += 2
        elif pdf_bytes[start : start + 1] in (b"\r", b"\n"):
            start += 1
        idx_e = pdf_bytes.find(b"endstream", start)
        if idx_e == -1:
            break
        raw = pdf_bytes[start:idx_e]
        try:
            decomp = zlib.decompress(raw)
        except zlib.error:
            decomp = raw
        decoded = decomp.decode("latin-1", errors="ignore")
        decoded = decoded.replace("\\(", "(").replace("\\)", ")")
        textos.append(decoded)
        pos = idx_e + len(b"endstream")
    return "\n".join(textos)


def _curso_ejemplo(usar_redondeo: bool = False, desaprueba_hasta: int = 5) -> dict:
    return {
        K_DESAPRUEBA_HASTA: desaprueba_hasta,
        K_USAR_RECUPERATORIO: True,
        K_USAR_REDONDEO: usar_redondeo,
        K_ALUMNOS: {
            "1": {
                K_NOMBRE: "Ana Pérez",
                K_TRIMESTRES: {
                    TRIM_1: {K_PRINCIPALES: [6, 7, 7], K_EXTRAS: [None], K_RECUPERATORIO: None},  # 6.67
                    TRIM_2: {K_PRINCIPALES: [5, 6, None], K_EXTRAS: [None], K_RECUPERATORIO: 6},  # 5.50 < 6 -> Recup 6 -> 6.00
                    TRIM_3: {K_PRINCIPALES: [6, 6, 7], K_EXTRAS: [None], K_RECUPERATORIO: None},  # 6.33 -> Anual (6.67+6+6.33)/3 = 6.33
                },
            },
            "2": {
                K_NOMBRE: "Bruno Díaz",
                K_TRIMESTRES: {
                    TRIM_1: {K_PRINCIPALES: [5, 6, None], K_EXTRAS: [None], K_RECUPERATORIO: None},  # 5.50 (desap sin recup)
                    TRIM_2: {K_PRINCIPALES: [5, 6, 6], K_EXTRAS: [None], K_RECUPERATORIO: None},     # 5.67 (desap)
                    TRIM_3: {K_PRINCIPALES: [6, 6, None], K_EXTRAS: [None], K_RECUPERATORIO: None},  # 6.00 (aprob)
                },
            },
        },
    }


class TestMatematicaRedondeoOpcional:
    def test_normalizadores_y_cortes_umbrales_1_a_9(self):
        assert normalizar_usar_redondeo(None) is True
        assert normalizar_usar_redondeo("false") is False
        assert normalizar_usar_redondeo("si") is True

        for x in range(1, 10):
            assert obtener_corte_aprobacion(x, usar_redondeo=True) == x + 0.50
            assert obtener_corte_aprobacion(x, usar_redondeo=False) == float(x + 1)

    def test_redondeo_2_decimales_half_up_y_formato_coma(self):
        assert redondear_2_decimales(6.666666) == 6.67
        assert redondear_2_decimales(6.335) == 6.34
        assert formatear_nota(6.67, usar_redondeo=False) == "6,67"
        assert formatear_nota(7, usar_redondeo=False) == "7,00"
        assert formatear_nota(10, usar_redondeo=False) == "10,00"
        assert formatear_nota(5.5, usar_redondeo=True) == "6"
        assert formatear_nota(None, usar_redondeo=False) == "-"

    def test_casos_borde_550_599_600_y_recuperatorio(self):
        # 5,50 sin redondeo (< 6,00) -> desaprueba; si tiene recup 6 -> final 6.0
        t_550_sin_rec = {K_PRINCIPALES: [5, 6, None], K_EXTRAS: [None], K_RECUPERATORIO: None}
        assert calcular_nota_final_trimestre(t_550_sin_rec, usar_redondeo=True) == 6
        assert calcular_nota_final_trimestre(t_550_sin_rec, usar_redondeo=False) == 5.5

        t_550_con_rec = {K_PRINCIPALES: [5, 6, None], K_EXTRAS: [None], K_RECUPERATORIO: 6}
        assert calcular_nota_final_trimestre(t_550_con_rec, usar_redondeo=False) == 6.0
        # Con redondeo 5.50 aprueba -> recup ignorado -> 6
        assert calcular_nota_final_trimestre(t_550_con_rec, usar_redondeo=True) == 6

        # 6,00 exacto (>= 6,00) -> aprueba e ignora recup espurio
        t_600 = {K_PRINCIPALES: [6, 6, None], K_EXTRAS: [None], K_RECUPERATORIO: 9}
        assert calcular_nota_final_trimestre(t_600, usar_redondeo=False) == 6.0

        # 5,75 (< 6,00) -> desaprueba; con recup 7 -> 7.0
        t_575 = {K_PRINCIPALES: [5, 6, 6, 6], K_EXTRAS: [None], K_RECUPERATORIO: 7}
        assert calcular_nota_final_trimestre(t_575, usar_redondeo=False) == 7.0

    def test_procesar_calificaciones_anual_exacto(self):
        curso = _curso_ejemplo(usar_redondeo=False)
        calcs = procesar_calificaciones_alumno(
            curso[K_ALUMNOS]["1"][K_TRIMESTRES],
            regimen=REGIMEN_TRIMESTRAL,
            desaprueba_hasta=5,
            usar_recuperatorio=True,
            usar_redondeo=False,
        )
        assert calcs["notas_finales_redondeadas"] == [6.67, 6.0, 6.33]
        assert calcs["nota_final_total_redondeada"] == 6.33


class TestEstadisticasHistogramaCombinarIntensificacion:
    def test_histograma_floor_no_mezcla_desaprobados_en_aprobados(self):
        alumnos = [
            {"id": "1", "condicion": "desaprobado", "nota_final": 5.75},
            {"id": "2", "condicion": "desaprobado", "nota_final": 5.50},
            {"id": "3", "condicion": "aprobado", "nota_final": 6.00},
        ]
        hist = calcular_distribucion_notas(alumnos, desaprueba_hasta=5)
        assert hist["por_nota"][5] == 2
        assert hist["por_nota"][6] == 1
        assert hist["por_rango"]["4-5"] == 2
        assert hist["por_rango"]["6-7"] == 1

    def test_estadisticas_curso_y_colegio_heterogeneo(self):
        c_dec = _curso_ejemplo(usar_redondeo=False)
        st_c = obtener_estadisticas_curso(c_dec, periodo_idx=0)
        assert st_c["criterio"]["usar_redondeo"] is False
        assert st_c["aprobados_cant"] == 1  # Ana 6.67
        assert st_c["desaprobados_cant"] == 1  # Bruno 5.50
        assert st_c["promedio_curso"] == 6.09  # (6.67 + 5.50)/2 = 6.085 -> 6.09

        colegio = {
            K_REGIMEN: REGIMEN_TRIMESTRAL,
            K_DESAPRUEBA_HASTA: 5,
            K_CURSOS: {
                "1A": _curso_ejemplo(usar_redondeo=False),
                "1B": _curso_ejemplo(usar_redondeo=True),
            },
        }
        st_col = obtener_estadisticas_colegio(colegio, periodo_idx=0)
        assert st_col["criterios_heterogeneos"] is True
        assert st_col["criterios_por_curso"]["1A"]["usar_redondeo"] is False
        assert st_col["criterios_por_curso"]["1B"]["usar_redondeo"] is True

    def test_retrocompatibilidad_legacy_y_combinar_datos(self):
        destino = {K_COLEGIOS: {"Col": {K_CURSOS: {"1A": {K_ALUMNOS: {}}}}}}
        origen = {
            K_COLEGIOS: {
                "Col": {
                    K_USAR_REDONDEO: False,
                    K_CURSOS: {"1A": {K_USAR_REDONDEO: False, K_ALUMNOS: {}}},
                }
            }
        }
        fusionar_datos(destino, origen)
        assert destino[K_COLEGIOS]["Col"][K_USAR_REDONDEO] is False
        assert destino[K_COLEGIOS]["Col"][K_CURSOS]["1A"][K_USAR_REDONDEO] is False

    def test_intensificacion_respeta_usar_redondeo_y_mantiene_enteros(self):
        curso = {
            K_DESAPRUEBA_HASTA: 5,
            K_USAR_RECUPERATORIO: False,
            K_USAR_REDONDEO: False,
            K_ALUMNOS: {
                "1": {
                    K_NOMBRE: "Desap Decimal",
                    K_TRIMESTRES: {
                        TRIM_1: {K_PRINCIPALES: [5, 6, None], K_EXTRAS: [None]},  # 5.50
                        TRIM_2: {K_PRINCIPALES: [5, 6, None], K_EXTRAS: [None]},  # 5.50
                        TRIM_3: {K_PRINCIPALES: [5, 6, None], K_EXTRAS: [None]},  # 5.50 -> anual 5.50 < 6
                    },
                }
            },
        }
        assert "1" in obtener_alumnos_desaprobados_anual(curso)
        assert "1" not in obtener_alumnos_desaprobados_anual(curso, usar_redondeo=True)
        with pytest.raises(ValueError):
            validar_nota_intensificacion(6.5)


class TestExportacionesSpec037:
    def test_exportaciones_txt_csv_whatsapp_pdfs(self, tmp_path: Path):
        curso = _curso_ejemplo(usar_redondeo=False)
        resumen_std = formatear_criterio_resumen(usar_redondeo=True)
        resumen_dec = formatear_criterio_resumen(usar_redondeo=False)
        assert "Redondeo estándar" in resumen_std
        assert "Sin redondeo (decimales)" in resumen_dec

        txt_path = tmp_path / "notas.txt"
        ok, err = exportar_a_texto(curso, str(txt_path), "3A")
        assert ok and err is None
        txt = txt_path.read_text(encoding="utf-8")
        assert "Sin redondeo (decimales)" in txt
        assert "6,67" in txt
        assert "6,33" in txt

        csv_path = tmp_path / "notas.csv"
        ok, err = exportar_a_csv(curso, str(csv_path))
        assert ok and err is None
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        assert any("6,67" in row for row in rows)
        assert any("6,33" in row for row in rows)

        wa = generar_texto_notas_whatsapp(curso, 0, "3A", "Col")
        assert "Sin redondeo (decimales)" in wa
        assert "6,67" in wa
        assert "5,50" in wa

        pdf_path = tmp_path / "planilla.pdf"
        ok, err = exportar_a_pdf(curso, str(pdf_path), "3A", "Col")
        assert ok and err is None
        pdf_txt = _extract_pdf_text(pdf_path.read_bytes())
        assert "Sin redondeo (decimales)" in pdf_txt
        assert "6,67" in pdf_txt

        # PDF seccionado (> 280mm ancho)
        curso_ancho = _curso_ejemplo(usar_redondeo=False)
        curso_ancho["nombres_columnas"] = {
            TRIM_1: ["N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8"],
            TRIM_2: ["N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8"],
            TRIM_3: ["N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8"],
        }
        pdf_sec_path = tmp_path / "planilla_sec.pdf"
        ok, err = exportar_a_pdf(curso_ancho, str(pdf_sec_path), "3A", "Col")
        assert ok and err is None
        assert "6,67" in _extract_pdf_text(pdf_sec_path.read_bytes())

        # PDF estadisticas
        stats_c = obtener_estadisticas_curso(curso, periodo_idx=0)
        pdf_st_path = tmp_path / "stats.pdf"
        ok, err = exportar_estadisticas_a_pdf(
            {"rendimiento": stats_c}, str(pdf_st_path), "Col", nombre_curso="3A"
        )
        assert ok and err == str(pdf_st_path)
        st_txt = _extract_pdf_text(pdf_st_path.read_bytes())
        assert "Sin redondeo (decimales)" in st_txt
        assert "6,67" in st_txt


class TestUIMovilSpec037:
    @pytest.mark.parametrize("dark", [False, True])
    def test_theme_grade_cell_y_dialogos_360dp(self, tmp_path: Path, dark: bool):
        tok = DARK_TOKENS if dark else LIGHT_TOKENS
        page = _fake_page(360.0, 800.0, dark=dark)

        # 5,50 sin redondeo -> fail; con redondeo -> pass
        assert get_grade_triad("5,50", tok, desaprueba_hasta=5, usar_redondeo=False)[1] == tok.fail_fg
        assert get_grade_triad("5,50", tok, desaprueba_hasta=5, usar_redondeo=True)[1] == tok.pass_fg
        assert get_grade_triad("6,00", tok, desaprueba_hasta=5, usar_redondeo=False)[1] == tok.pass_fg

        cell = GradeCell("10,00", tokens=tok, dominant=True, usar_redondeo=False)
        assert cell.text_control.value == "10,00"
        assert cell.width >= 56

        # ColegioFormDialog + CreateCursoDialog herencia + CursoConfigDialog Nivel 2
        st = AppState(data_path=str(tmp_path / "ui.json"))
        st.add_colegio("Col Dec", usar_redondeo=False)
        assert st.get_usar_redondeo_colegio("Col Dec") is False

        dlg_col = ColegioFormDialog("Nuevo", lambda *a: True, page=page, tokens=tok)
        assert dlg_col.sw_redondeo.value is True

        dlg_cur = CreateCursoDialog(
            "Nuevo Curso",
            lambda *a: None,
            usar_redondeo_default=st.get_usar_redondeo_colegio("Col Dec"),
            page=page,
            tokens=tok,
        )
        assert dlg_cur.sw_redondeo.value is False
        assert "6,00" in dlg_cur.lbl_umbral_ayuda.value

        # CursoConfigDialog Nivel 2
        st.add_curso("Col Dec", "1A", cantidad_alumnos=1)
        st.selected_colegio = "Col Dec"
        st.selected_curso = "1A"
        confirmados = []
        dlg_cfg = CursoConfigDialog(
            nombre_colegio="Col Dec",
            nombre_curso="1A",
            regimen=REGIMEN_TRIMESTRAL,
            desaprueba_hasta_actual=5,
            usar_recuperatorio_actual=True,
            usar_redondeo_actual=False,
            on_confirm=lambda u, r, red: confirmados.append((u, r, red)),
            page=page,
            tokens=tok,
        )
        assert "Sin redondeo" in _walk_texts(dlg_cfg.banner_redondeo)
        dlg_cfg.sw_redondeo.value = True
        dlg_cfg.sw_redondeo.on_change(None)
        assert "Redondeo estándar" in _walk_texts(dlg_cfg.banner_redondeo)
        dlg_cfg._confirmar()
        assert len(page._dialogs_shown) == 1
        dlg_n2 = page._dialogs_shown[0]
        assert "Confirmar cambio de criterio" in _walk_texts(dlg_n2.title)
        assert "Ninguna calificación cargada se borrará" in _walk_texts(dlg_n2)
        def _find_clickable(ctrl, label):
            if callable(getattr(ctrl, "on_click", None)) and label in _walk_texts(ctrl):
                return ctrl
            c = getattr(ctrl, "content", None)
            if c is not None:
                found = _find_clickable(c, label)
                if found is not None:
                    return found
            for attr in ("controls", "actions"):
                h = getattr(ctrl, attr, None)
                if isinstance(h, list):
                    for item in h:
                        found = _find_clickable(item, label)
                        if found is not None:
                            return found
            return None

        btn_conf = _find_clickable(dlg_n2, "Confirmar")
        assert btn_conf is not None
        btn_conf.on_click(None)
        assert confirmados == [(5, True, True)]

    def test_notas_view_in_place_y_estadisticas_invariante(self, tmp_path: Path):
        page = _fake_page(360.0, 800.0, dark=False)
        st = AppState(data_path=str(tmp_path / "views.json"))
        st.add_colegio("Col", usar_redondeo=False)
        st.add_curso("Col", "1A", cantidad_alumnos=1)
        st.selected_colegio = "Col"
        st.selected_curso = "1A"
        st.set_nota("1", 0, "P", 0, 5)
        st.set_nota("1", 0, "P", 1, 6)  # Prom 5,50 < 6,00 -> Recup habilitado

        nv = NotasView(st, page, on_navigate=lambda *a: None)
        list_ref = nv.lista_tarjetas_listview
        assert "Sin redondeo (decimales)" in nv.criterio_bar_text.value
        assert nv.alumnos_celdas["1"]["prom_container"].text_control.value == "5,50"
        assert nv.alumnos_celdas["1"]["R0"]["deshabilitado"] is False

        # Subir P1 de 6 a 7 in-place -> prom 6,00 >= 6,00 -> Recup bloqueado, mismo list_view
        st.set_nota("1", 0, "P", 1, 7)
        nv._actualizar_fila_alumno_ui("1")
        assert nv.lista_tarjetas_listview is list_ref
        assert nv.alumnos_celdas["1"]["prom_container"].text_control.value == "6,00"
        assert nv.alumnos_celdas["1"]["R0"]["deshabilitado"] is True

        # EstadisticasView invariante: 9 controles en list_view.controls y 3 KPIs FONT_MONO >= 24sp
        ev = EstadisticasView(st, page, on_navigate=lambda *a: None)
        assert len(ev.list_view.controls) == 9
        kpis_mono = []

        def _buscar_kpis(ctrl):
            if isinstance(ctrl, ft.Text) and getattr(ctrl, "font_family", None) == FONT_MONO and (getattr(ctrl, "size", 0) or 0) >= 24:
                kpis_mono.append(ctrl.value)
            c = getattr(ctrl, "content", None)
            if c is not None:
                _buscar_kpis(c)
            for attr in ("controls",):
                h = getattr(ctrl, attr, None)
                if isinstance(h, list):
                    for item in h:
                        _buscar_kpis(item)

        _buscar_kpis(ev.kpi_container.content)
        assert len(kpis_mono) == 3
        assert "6,00" in kpis_mono

    def test_local_backup_dialog_amigable_sin_json_visible(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr(gestor_datos, "PREFERENCIAS_FILE", tmp_path / "prefs.json")
        page = _fake_page(360.0, 800.0, dark=False)
        st = AppState(data_path=str(tmp_path / "bk.json"))
        dlg = LocalBackupDialog(st, page=page)
        txt = _walk_texts(dlg)
        assert ".json" not in txt.lower()
        assert "¿Cómo cuidar tus datos?" in txt
        assert "Guardar copia en este dispositivo" in txt
        assert "Compartir copia de seguridad" in txt
        assert "Buscar copia de seguridad guardada" in txt
