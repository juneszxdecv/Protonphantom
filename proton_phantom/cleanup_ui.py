from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .backups import format_bytes
from .cleanup import CleanupItem, CleanupManager, CleanupResult
from .i18n import tr
from .pc_optimizer import CLOSABLE_APPS
from .widgets import box, button, label

if TYPE_CHECKING:
    from .ui import PhantomWindow


class CleanupPanel:
    def __init__(self, window: PhantomWindow) -> None:
        self.window = window
        self.manager = CleanupManager()
        self.items: list[CleanupItem] = []
        self.selected: set[str] = set()
        self.scanned = False
        self.busy = False
        self.scan_button: Gtk.Button | None = None
        self.delete_button: Gtk.Button | None = None
        self.progress_label: Gtk.Label | None = None

    def build(self, content: Gtk.Box) -> None:
        self.delete_button = None
        content.append(label("Limpeza de arquivos", "section-title"))
        content.append(label("Encontre caches e temporários que podem ser apagados. Você escolhe cada categoria; nada vem marcado automaticamente.", "page-subtitle", wrap=True))
        self.scan_button = button("Verificar arquivos dispensáveis", "secondary-button", "system-search-symbolic")
        self.scan_button.set_halign(Gtk.Align.START)
        self.scan_button.connect("clicked", lambda *_: self.scan())
        content.append(self.scan_button)
        self.progress_label = label("", "caption", wrap=True)
        content.append(self.progress_label)
        if self.scanned and not self.items:
            content.append(label("Não encontrei arquivos dispensáveis nas pastas verificadas.", "field-help", wrap=True))
        if self.items:
            total = format_bytes(sum(item.size_bytes for item in self.items))
            content.append(label(tr("Encontrados {size} em itens revisáveis.", size=total), "field-label"))
        available = {item.key for item in self.items if not item.running_apps}
        self.selected.intersection_update(available)
        for item in self.items:
            row = box(True, 8, css="card performance-card")
            heading = box(spacing=10)
            if item.running_apps:
                heading.append(label(item.title, "field-label"))
            else:
                checkbox = Gtk.CheckButton(label=tr(item.title))
                checkbox.set_active(item.key in self.selected)
                checkbox.set_sensitive(not self.busy)
                checkbox.connect("toggled", self._toggle, item.key)
                heading.append(checkbox)
            spacer = box()
            spacer.set_hexpand(True)
            heading.append(spacer)
            heading.append(label(format_bytes(item.size_bytes), "field-label"))
            row.append(heading)
            row.append(label(tr("{count} arquivos", count=item.file_count), "small muted"))
            row.append(label(item.detail, "caption", wrap=True))
            if item.running_apps:
                row.append(label(tr(
                    "Feche {apps} antes de liberar este cache.",
                    apps=", ".join(CLOSABLE_APPS.get(app, app) for app in item.running_apps),
                ), "small status-warning", wrap=True))
            content.append(row)
        self.delete_button = button("Apagar arquivos selecionados", "danger-button", "user-trash-symbolic")
        self.delete_button.set_halign(Gtk.Align.START)
        self.delete_button.connect("clicked", lambda *_: self.confirm_delete())
        content.append(self.delete_button)
        content.append(label("Jogos, saves, prefixos do Proton, shaders, senhas, documentos e caches do sistema não entram nesta limpeza.", "field-help", wrap=True))
        self._sync()

    def _toggle(self, checkbox: Gtk.CheckButton, key: str) -> None:
        if checkbox.get_active():
            self.selected.add(key)
        else:
            self.selected.discard(key)
        self._sync()

    def _sync(self) -> None:
        if self.scan_button:
            self.scan_button.set_sensitive(not self.busy)
        if self.delete_button:
            self.delete_button.set_sensitive(bool(self.selected) and not self.busy)
        if self.progress_label:
            self.progress_label.set_visible(self.busy)

    def _refresh(self) -> None:
        scroll = self.window.pages["pc-optimization"].get_first_child()
        position = scroll.get_vadjustment().get_value()
        self.window.pc_optimizer_panel.build()

        def restore() -> bool:
            current = self.window.pages["pc-optimization"].get_first_child()
            current.get_vadjustment().set_value(position)
            return False

        GLib.idle_add(restore)

    def scan(self) -> None:
        if self.busy:
            return
        self.busy = True
        self._refresh()
        self.progress_label.set_text(tr("Medindo caches e arquivos temporários..."))

        def work() -> None:
            try:
                result = self.manager.scan()
                GLib.idle_add(self._scan_ready, result, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._scan_ready, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _scan_ready(self, result: list[CleanupItem] | None, error: str | None) -> bool:
        self.busy = False
        if error:
            self.window.notify(error)
        else:
            self.items = result
            self.scanned = True
            self.window.notify("Verificação concluída. Escolha somente o que deseja apagar.")
        self._refresh()
        return False

    def confirm_delete(self) -> None:
        selected = [item for item in self.items if item.key in self.selected and not item.running_apps]
        if not selected or self.busy:
            return
        names = ", ".join(tr(item.title) for item in selected)
        total = format_bytes(sum(item.size_bytes for item in selected))
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            text=tr("Apagar os arquivos selecionados?"),
            secondary_text=tr(
                "Categorias: {names}.\nTotal aproximado: {size}.\n\nA exclusão é permanente. Caches poderão ser recriados e downloads precisarão ser baixados novamente. Itens da lixeira não poderão ser restaurados.",
                names=names,
                size=total,
            ),
        )
        dialog.add_button(tr("Cancelar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Apagar selecionados"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            if response != Gtk.ResponseType.ACCEPT:
                return
            self.busy = True
            self._refresh()
            self.progress_label.set_text(tr("Apagando somente as categorias selecionadas..."))

            def work() -> None:
                try:
                    result = self.manager.delete(selected)
                    GLib.idle_add(self._delete_ready, result, None)
                except (OSError, RuntimeError) as error:
                    GLib.idle_add(self._delete_ready, None, str(error))

            threading.Thread(target=work, daemon=True).start()

        dialog.connect("response", chosen)
        dialog.show()

    def _delete_ready(self, result: CleanupResult | None, error: str | None) -> bool:
        self.busy = False
        self.selected.clear()
        if error:
            self.window.notify(error)
            self._refresh()
        else:
            if result.errors:
                message = tr(
                    "Cerca de {size} liberados em {count} arquivos. {errors} categorias ou arquivos foram ignorados por segurança ou erro.",
                    size=format_bytes(result.freed_bytes),
                    count=result.deleted_files,
                    errors=result.errors,
                )
            else:
                message = tr(
                    "Limpeza concluída: cerca de {size} liberados em {count} arquivos.",
                    size=format_bytes(result.freed_bytes),
                    count=result.deleted_files,
                )
            self.window.notify(message)
            self.scan()
        return False
