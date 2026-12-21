"""Historial de deshacer/rehacer de las operaciones con ficheros (Ctrl+Z / Ctrl+Shift+Z)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QUndoCommand


class OperacionHecha(QUndoCommand):
    """Operación que ya se ha hecho al apilarla: el primer redo() no repite nada.

    ``deshacer`` y ``rehacer`` devuelven False si no han podido hacerse (p. ej. el
    fichero ya no existe); entonces la operación se retira del historial."""

    def __init__(self, texto: str, deshacer: Callable[[], bool], rehacer: Callable[[], bool]) -> None:
        super().__init__(texto)
        self._deshacer = deshacer
        self._rehacer = rehacer
        self._primera = True

    def redo(self) -> None:
        if self._primera:
            self._primera = False
            return
        if not self._rehacer():
            self.setObsolete(True)

    def undo(self) -> None:
        if not self._deshacer():
            self.setObsolete(True)
