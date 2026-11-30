"""Pruebas unitarias para el aviso aleatorio de calificación en Google Play."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest

from core import gestor_datos
from core.constants import (
    CALIFICACION_COOLDOWN_DIAS,
    CALIFICACION_MIN_APERTURAS,
    CALIFICACION_MIN_DIAS_USO,
    CALIFICACION_PROBABILIDAD,
    PLAY_STORE_URL_NOTALY,
)
from mobile.components.calificar_dialog import CalificarAppDialog
from mobile.state import AppState


@pytest.fixture
def prefs_aisladas(tmp_path, monkeypatch):
    prefs_file = tmp_path / "preferencias.json"
    data_file = tmp_path / "datos.json"
    monkeypatch.setattr(gestor_datos, "PREFERENCIAS_FILE", prefs_file)
    return prefs_file, data_file


def test_persistencia_preserva_otras_preferencias(prefs_aisladas):
    prefs_file, _ = prefs_aisladas
    assert gestor_datos.guardar_ultima_version_novedades("2.3.0") is True

    estado = {
        "calificado": False,
        "aperturas": 3,
        "primera_fecha": "2026-11-01",
        "ultimo_aviso_fecha": None,
    }
    assert gestor_datos.guardar_estado_calificacion_app(estado) is True
    assert gestor_datos.leer_ultima_version_novedades() == "2.3.0"
    leido = gestor_datos.leer_estado_calificacion_app()
    assert leido == estado


def test_evaluacion_respeta_minimos_y_aleatoriedad(prefs_aisladas):
    _, data_file = prefs_aisladas
    state = AppState(data_path=str(data_file))
    dia_0 = date(2026, 11, 1)

    # Menos de CALIFICACION_MIN_APERTURAS: nunca debe mostrarse
    for i in range(CALIFICACION_MIN_APERTURAS - 1):
        assert state.evaluar_aviso_calificacion(hoy=dia_0 + timedelta(days=10), rng_val=0.0) is False

    # 5ta apertura pero con menos de CALIFICACION_MIN_DIAS_USO (simulado reiniciando fecha)
    estado = gestor_datos.leer_estado_calificacion_app()
    estado["primera_fecha"] = dia_0.isoformat()
    gestor_datos.guardar_estado_calificacion_app(estado)
    assert (
        state.evaluar_aviso_calificacion(
            hoy=dia_0 + timedelta(days=CALIFICACION_MIN_DIAS_USO - 1),
            rng_val=0.0,
        )
        is False
    )

    # Cumple aperturas y días, pero el sorteo no sale
    dia_habil = dia_0 + timedelta(days=CALIFICACION_MIN_DIAS_USO)
    assert (
        state.evaluar_aviso_calificacion(
            hoy=dia_habil,
            rng_val=CALIFICACION_PROBABILIDAD + 0.01,
        )
        is False
    )

    # Cumple aperturas, días y sorteo favorable
    assert (
        state.evaluar_aviso_calificacion(
            hoy=dia_habil,
            rng_val=CALIFICACION_PROBABILIDAD - 0.01,
        )
        is True
    )


def test_posponer_aplica_cooldown_y_vuelve_a_aparecer(prefs_aisladas):
    _, data_file = prefs_aisladas
    state = AppState(data_path=str(data_file))
    dia_inicio = date(2026, 11, 1)

    gestor_datos.guardar_estado_calificacion_app(
        {
            "calificado": False,
            "aperturas": CALIFICACION_MIN_APERTURAS,
            "primera_fecha": dia_inicio.isoformat(),
            "ultimo_aviso_fecha": None,
        }
    )

    dia_aviso = dia_inicio + timedelta(days=5)
    assert state.marcar_calificacion_pospuesta(hoy=dia_aviso) is True

    # Durante el cooldown no aparece
    assert (
        state.evaluar_aviso_calificacion(
            hoy=dia_aviso + timedelta(days=CALIFICACION_COOLDOWN_DIAS - 1),
            rng_val=0.0,
        )
        is False
    )

    # Al cumplirse el cooldown vuelve a entrar en el sorteo
    assert (
        state.evaluar_aviso_calificacion(
            hoy=dia_aviso + timedelta(days=CALIFICACION_COOLDOWN_DIAS),
            rng_val=0.0,
        )
        is True
    )


def test_calificar_desactiva_aviso_definitivamente(prefs_aisladas):
    _, data_file = prefs_aisladas
    state = AppState(data_path=str(data_file))
    dia_inicio = date(2026, 11, 1)

    gestor_datos.guardar_estado_calificacion_app(
        {
            "calificado": False,
            "aperturas": 20,
            "primera_fecha": dia_inicio.isoformat(),
            "ultimo_aviso_fecha": None,
        }
    )

    assert state.marcar_calificacion_completada(hoy=dia_inicio + timedelta(days=10)) is True
    assert (
        state.evaluar_aviso_calificacion(
            hoy=dia_inicio + timedelta(days=400),
            rng_val=0.0,
        )
        is False
    )


def test_dialogo_tiene_dos_botones_y_abre_play_store():
    page = MagicMock()
    page.overlay = []
    on_rate = MagicMock()
    on_later = MagicMock()

    dlg = CalificarAppDialog(page=page, on_rate=on_rate, on_later=on_later)
    assert len(dlg.actions) == 1
    assert len(dlg.actions[0].content.controls[0].controls) == 2

    dlg._calificar()
    on_rate.assert_called_once()
    on_later.assert_not_called()
    page.launch_url.assert_called_once_with(PLAY_STORE_URL_NOTALY)


def test_dialogo_mas_tarde_no_abre_play_store():
    page = MagicMock()
    page.overlay = []
    on_rate = MagicMock()
    on_later = MagicMock()

    dlg = CalificarAppDialog(page=page, on_rate=on_rate, on_later=on_later)
    dlg._posponer()

    on_later.assert_called_once()
    on_rate.assert_not_called()
    page.launch_url.assert_not_called()
