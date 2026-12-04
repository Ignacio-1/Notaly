"""
Pruebas unitarias e integración para el sistema de redondeo dual (período y anual)
con modos 'entero', 'exacto' y 'tercios' (.00 / .33 / .66).
"""

import pytest

from core.calculos import (
    calcular_nota_final_trimestre,
    obtener_estadisticas_curso,
    procesar_calificaciones_alumno,
)
from core.constants import (
    REDONDEO_ENTERO,
    REDONDEO_EXACTO,
    REDONDEO_TERCIOS,
    aplicar_redondeo,
    formatear_nota,
    normalizar_modo_redondeo,
    obtener_corte_aprobacion,
    redondear_tercios,
)
from mobile.components.student_dialog import CursoConfigDialog
from mobile.state import AppState


class TestRedondearTercios:
    @pytest.mark.parametrize(
        ("valor", "esperado"),
        [
            (7.0, 7.0),
            (7.10, 7.0),
            (7.16, 7.0),
            (7.17, 7.33),
            (7.333333, 7.33),
            (7.49, 7.33),
            (7.50, 7.66),
            (7.666666, 7.66),
            (7.83, 7.66),
            (7.84, 8.0),
            (7.99, 8.0),
            (10.0, 10.0),
        ],
    )
    def test_redondear_tercios_casos_borde(self, valor, esperado):
        assert redondear_tercios(valor) == pytest.approx(esperado)

    def test_redondear_tercios_none_y_bool(self):
        assert redondear_tercios(None) is None
        assert redondear_tercios(True) is None

    def test_formatear_nota_tercios(self):
        assert formatear_nota(7.3333, modo_redondeo=REDONDEO_TERCIOS) == "7,33"
        assert formatear_nota(7.6666, modo_redondeo=REDONDEO_TERCIOS) == "7,66"
        assert formatear_nota(7.50, modo_redondeo=REDONDEO_TERCIOS) == "7,66"
        assert formatear_nota(8.0, modo_redondeo=REDONDEO_TERCIOS) == "8,00"

    def test_corte_aprobacion_tercios_y_exacto(self):
        assert obtener_corte_aprobacion(5, modo_redondeo=REDONDEO_ENTERO) == 5.50
        assert obtener_corte_aprobacion(5, modo_redondeo=REDONDEO_EXACTO) == 6.00
        assert obtener_corte_aprobacion(5, modo_redondeo=REDONDEO_TERCIOS) == 6.00


class TestCombinacionesPeriodoYAnual:
    def _trimestres_ejemplo(self):
        # T1 = 7, T2 = 8, T3 = 8 -> promedio anual crudo = 7.666...
        return {
            "Primer trimestre": {"principales": [7, 7, 7], "extras": [], "recuperatorio": None},
            "Segundo trimestre": {"principales": [8, 8, 8], "extras": [], "recuperatorio": None},
            "Tercer trimestre": {"principales": [8, 8, 8], "extras": [], "recuperatorio": None},
        }

    def test_trimestres_entero_anual_tercios(self):
        res = procesar_calificaciones_alumno(
            self._trimestres_ejemplo(),
            modo_redondeo_periodo=REDONDEO_ENTERO,
            modo_redondeo_anual=REDONDEO_TERCIOS,
        )
        assert res["notas_finales_redondeadas"] == [7, 8, 8]
        assert res["nota_final_total_redondeada"] == pytest.approx(7.66)

    def test_trimestres_entero_anual_exacto(self):
        res = procesar_calificaciones_alumno(
            self._trimestres_ejemplo(),
            modo_redondeo_periodo=REDONDEO_ENTERO,
            modo_redondeo_anual=REDONDEO_EXACTO,
        )
        assert res["notas_finales_redondeadas"] == [7, 8, 8]
        assert res["nota_final_total_redondeada"] == pytest.approx(7.67)

    def test_trimestres_tercios_anual_entero(self):
        trims = {
            "Primer trimestre": {"principales": [7, 8, 7], "extras": [], "recuperatorio": None},  # 7.33
            "Segundo trimestre": {"principales": [8, 8, 7], "extras": [], "recuperatorio": None},  # 7.66
            "Tercer trimestre": {"principales": [8, 8, 8], "extras": [], "recuperatorio": None},  # 8.00
        }
        res = procesar_calificaciones_alumno(
            trims,
            modo_redondeo_periodo=REDONDEO_TERCIOS,
            modo_redondeo_anual=REDONDEO_ENTERO,
        )
        assert res["notas_finales_redondeadas"] == [7.33, 7.66, 8.0]
        # (7.33 + 7.66 + 8.00) / 3 = 7.6633 -> entero 8
        assert res["nota_final_total_redondeada"] == 8

    def test_aprobacion_anual_tercios_desaprueba_566(self):
        curso_data = {
            "desaprueba_hasta": 5,
            "usar_recuperatorio": False,
            "modo_redondeo_periodo": REDONDEO_ENTERO,
            "modo_redondeo_anual": REDONDEO_TERCIOS,
            "alumnos": {
                "1": {
                    "nombre": "Alumno Prueba",
                    "trimestres": {
                        "Primer trimestre": {"principales": [5, 5, 5], "extras": [], "recuperatorio": None},
                        "Segundo trimestre": {"principales": [6, 6, 6], "extras": [], "recuperatorio": None},
                        "Tercer trimestre": {"principales": [6, 6, 6], "extras": [], "recuperatorio": None},
                    },
                }
            },
        }
        est = obtener_estadisticas_curso(curso_data, periodo_idx=3)
        assert est["desaprobados_cant"] == 1
        assert est["aprobados_cant"] == 0


class TestPersistenciaYDialogoDual:
    def test_state_persiste_y_hereda_modos_dual(self, tmp_path):
        st = AppState()
        st.data = {"colegios": {}}
        st.save_data = lambda: None

        ok, _ = st.add_colegio(
            "Colegio Dual",
            modo_redondeo_periodo=REDONDEO_ENTERO,
            modo_redondeo_anual=REDONDEO_TERCIOS,
        )
        assert ok
        assert st.get_modo_redondeo_periodo_colegio("Colegio Dual") == REDONDEO_ENTERO
        assert st.get_modo_redondeo_anual_colegio("Colegio Dual") == REDONDEO_TERCIOS

        ok_cur, _ = st.add_curso("Colegio Dual", "3A", 1)
        assert ok_cur
        assert st.get_modo_redondeo_periodo_curso("Colegio Dual", "3A") == REDONDEO_ENTERO
        assert st.get_modo_redondeo_anual_curso("Colegio Dual", "3A") == REDONDEO_TERCIOS

        ok_upd, _ = st.update_curso_config(
            "Colegio Dual",
            "3A",
            modo_redondeo_periodo=REDONDEO_EXACTO,
            modo_redondeo_anual=REDONDEO_TERCIOS,
        )
        assert ok_upd
        cfg = st.get_config_evaluativa_curso("Colegio Dual", "3A")
        assert cfg["modo_redondeo_periodo"] == REDONDEO_EXACTO
        assert cfg["modo_redondeo_anual"] == REDONDEO_TERCIOS
        assert cfg["usar_redondeo"] is False

    def test_curso_config_dialog_envia_ambos_modos(self):
        capturado = {}

        def _on_confirm(umbral, recup, red_bool, m_per, m_anu):
            capturado["args"] = (umbral, recup, red_bool, m_per, m_anu)

        dlg = CursoConfigDialog(
            nombre_colegio="Col",
            nombre_curso="1A",
            regimen="trimestral",
            desaprueba_hasta_actual=5,
            usar_recuperatorio_actual=True,
            modo_redondeo_periodo_actual=REDONDEO_ENTERO,
            modo_redondeo_anual_actual=REDONDEO_ENTERO,
            on_confirm=_on_confirm,
        )
        dlg._seleccionar_redondeo_anual(REDONDEO_TERCIOS)
        dlg._aplicar_cambios()
        assert capturado["args"] == (5, True, True, REDONDEO_ENTERO, REDONDEO_TERCIOS)


class TestExportacionesDualTercios:
    def test_exportaciones_txt_csv_pdf_con_criterio_dual_y_tercios(self, tmp_path):
        from core.exportador import exportar_a_csv, exportar_a_pdf, exportar_a_texto

        curso = {
            "desaprueba_hasta": 5,
            "usar_recuperatorio": True,
            "usar_redondeo": True,
            "modo_redondeo_periodo": REDONDEO_ENTERO,
            "modo_redondeo_anual": REDONDEO_TERCIOS,
            "alumnos": {
                "1": {
                    "nombre": "Perez, Ana",
                    "trimestres": {
                        "Primer trimestre": {"principales": [7, 7, 7], "extras": [], "recuperatorio": None},
                        "Segundo trimestre": {"principales": [8, 8, 8], "extras": [], "recuperatorio": None},
                        "Tercer trimestre": {"principales": [8, 8, 8], "extras": [], "recuperatorio": None},
                    },
                }
            },
        }

        txt_path = tmp_path / "notas_dual.txt"
        ok_txt, err_txt = exportar_a_texto(curso, str(txt_path), "2A")
        assert ok_txt and err_txt is None
        txt = txt_path.read_text(encoding="utf-8")
        assert "Redondeo: Trim. Entero · Anual .33/.66" in txt
        assert "NOTA FINAL TOTAL: 7,66" in txt

        csv_path = tmp_path / "notas_dual.csv"
        ok_csv, err_csv = exportar_a_csv(curso, str(csv_path))
        assert ok_csv and err_csv is None
        csv_txt = csv_path.read_text(encoding="utf-8-sig")
        assert "7,66" in csv_txt

        pdf_path = tmp_path / "notas_dual.pdf"
        ok_pdf, err_pdf = exportar_a_pdf(curso, str(pdf_path), "2A", "Colegio Test")
        assert ok_pdf and err_pdf is None
        assert pdf_path.exists() and pdf_path.stat().st_size > 1000
