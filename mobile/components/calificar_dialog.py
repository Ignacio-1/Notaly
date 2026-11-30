"""
Diálogo compacto para invitar al usuario a calificar Notaly en Google Play.

Sigue el estándar visual Crisp Editorial Ledger (`NotalyCompactDialog`) y ofrece
únicamente dos acciones: "Calificar ahora" (marca como completado y abre la tienda)
y "Más tarde" (aplica cooldown para volver a evaluar en futuras aperturas).
"""

from __future__ import annotations

import inspect
import logging
from typing import Any, Callable

import flet as ft

from core.constants import PLAY_STORE_URL_NOTALY
from mobile.components.notaly_sheet import (
    NotalyCompactDialog,
    close_dialog_safe,
    sheet_action_button,
)
from mobile.theme import (
    RADIUS_SM,
    SPACE_SM,
    SPACE_XS,
    ThemeTokens,
    resolve_tokens,
)

logger = logging.getLogger(__name__)


class CalificarAppDialog(NotalyCompactDialog):
    """Diálogo compacto de invitación a calificar Notaly en Google Play."""

    def __init__(
        self,
        page: ft.Page | None,
        *,
        on_rate: Callable[[], Any] | None = None,
        on_later: Callable[[], Any] | None = None,
        play_store_url: str = PLAY_STORE_URL_NOTALY,
        tokens: ThemeTokens | None = None,
        state: Any = None,
    ) -> None:
        self.app_page = page
        self.on_rate = on_rate
        self.on_later = on_later
        self.play_store_url = play_store_url
        self._handled = False
        self.tokens = resolve_tokens(tokens=tokens, page=page, state=state)
        tok = self.tokens

        estrellas = ft.Row(
            spacing=4,
            alignment=ft.MainAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.STAR_ROUNDED, size=24, color=ft.Colors.AMBER_500)
                for _ in range(5)
            ],
        )

        body = ft.Column(
            spacing=SPACE_SM,
            tight=True,
            controls=[
                ft.Container(
                    bgcolor=tok.accent_subtle,
                    border=ft.Border.all(1, tok.border_hairline),
                    border_radius=RADIUS_SM,
                    padding=SPACE_XS,
                    alignment=ft.Alignment.CENTER,
                    content=estrellas,
                ),
                ft.Text(
                    "Si Notaly te ayuda en tu trabajo diario, tu calificación en Google Play "
                    "nos impulsa a seguir mejorándola para vos y otros docentes.",
                    size=13,
                    color=tok.text_primary,
                ),
            ],
        )

        super().__init__(
            page=page,
            title="¿Te gusta usar Notaly?",
            body=body,
            actions=[
                sheet_action_button(
                    "Más tarde",
                    lambda _e: self._posponer(),
                    tokens=tok,
                    primary=False,
                ),
                sheet_action_button(
                    "Calificar ahora",
                    lambda _e: self._calificar(),
                    tokens=tok,
                    primary=True,
                ),
            ],
            tokens=tok,
            state=state,
            modal=False,
            on_dismiss=self._al_cerrar,
        )

    def _calificar(self) -> None:
        if self._handled:
            return
        self._handled = True
        if callable(self.on_rate):
            try:
                self.on_rate()
            except Exception as err:
                logger.warning("Error al registrar calificación completada: %s", err)
        self._abrir_play_store()
        close_dialog_safe(self.app_page, self)

    def _posponer(self) -> None:
        if not self._handled:
            self._handled = True
            if callable(self.on_later):
                try:
                    self.on_later()
                except Exception as err:
                    logger.warning("Error al registrar aviso pospuesto: %s", err)
        close_dialog_safe(self.app_page, self)

    def _al_cerrar(self, _e=None) -> None:
        if self._handled:
            return
        self._handled = True
        if callable(self.on_later):
            try:
                self.on_later()
            except Exception as err:
                logger.warning("Error al registrar cierre de aviso de calificación: %s", err)

    def _abrir_play_store(self) -> None:
        if self.app_page is None or not hasattr(self.app_page, "launch_url"):
            return
        try:
            res = self.app_page.launch_url(self.play_store_url)
            if inspect.isawaitable(res) and hasattr(self.app_page, "run_task"):
                async def _run():
                    await res
                self.app_page.run_task(_run)
        except Exception as err:
            logger.warning("No se pudo abrir Google Play Store: %s", err)
