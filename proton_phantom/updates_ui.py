from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from .i18n import tr
from .updates import UpdateDownload, UpdateInfo, UpdateManager
from .widgets import label

if TYPE_CHECKING:
    from .ui import PhantomWindow


class UpdateNotifier:
    def __init__(self, window: PhantomWindow) -> None:
        self.window = window
        self.manager = UpdateManager()
        self.checking = False
        self.downloading = False
        self.dialog_open = False
        self.cancel: threading.Event | None = None

    def schedule(self) -> None:
        if self.window.settings.get("update_notifications"):
            GLib.timeout_add(4000, self.check, False)

    def check(self, manual: bool = False) -> bool:
        if self.checking or self.downloading:
            if manual:
                self.window.notify("Já existe uma verificação ou download em andamento.")
            return False
        self.checking = True

        def work() -> None:
            try:
                result = self.manager.check()
                GLib.idle_add(self._check_ready, result, None, manual)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._check_ready, None, str(error), manual)

        threading.Thread(target=work, daemon=True).start()
        return False

    def _check_ready(self, result: UpdateInfo | None, error: str | None, manual: bool) -> bool:
        self.checking = False
        if error:
            if manual:
                self.window.notify(error)
        elif result:
            self.show_update(result)
        elif manual:
            self.window.notify("Você já está usando a versão mais recente publicada.")
        return False

    def show_update(self, update: UpdateInfo) -> None:
        if self.dialog_open or self.downloading:
            return
        self.dialog_open = True
        notes = update.notes.strip()
        if len(notes) > 1800:
            notes = notes[:1800].rstrip() + "…"
        details = tr(
            "Sua versão: {current}. Nova versão: {version}.\nO download só começa se você autorizar.",
            current=update.current_version,
            version=update.version,
        )
        if notes:
            details += f"\n\n{notes}"
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            text=tr("Proton Phantom {version} está disponível", version=update.version),
            secondary_text=details,
        )
        dialog.add_button(tr("Agora não"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Baixar atualização"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            self.dialog_open = False
            if response == Gtk.ResponseType.ACCEPT:
                self.start_download(update)

        dialog.connect("response", chosen)
        dialog.show()

    def start_download(self, update: UpdateInfo) -> None:
        if self.downloading:
            return
        self.downloading = True
        self.cancel = threading.Event()
        progress = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            text=tr("Baixando Proton Phantom {version}", version=update.version),
            secondary_text=tr("O arquivo atual não será substituído. Aguarde a verificação do download."),
        )
        progress.add_button(tr("Cancelar"), Gtk.ResponseType.CANCEL)
        progress.set_default_response(Gtk.ResponseType.CANCEL)
        bar = Gtk.ProgressBar()
        bar.set_hexpand(True)
        bar.set_size_request(380, -1)
        progress.get_content_area().append(bar)
        progress.get_content_area().append(label("A nova versão será salva como um AppImage separado.", "caption", wrap=True))

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            if self.cancel:
                self.cancel.set()
            source.set_deletable(False)
            source.set_secondary_text(tr("Cancelando o download... Nenhum arquivo será instalado."))

        progress.connect("response", chosen)
        progress.show()

        def report(current: int, total: int) -> None:
            GLib.idle_add(self._download_progress, bar, current, total)

        def work() -> None:
            try:
                result = self.manager.download(update, report, self.cancel)
                GLib.idle_add(self._download_ready, progress, update, result, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._download_ready, progress, update, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _download_progress(self, bar: Gtk.ProgressBar, current: int, total: int) -> bool:
        if total:
            bar.set_fraction(min(1.0, current / total))
            bar.set_text(tr("{percent}% baixado", percent=round(current / total * 100)))
            bar.set_show_text(True)
        return False

    def _download_ready(
        self,
        progress: Gtk.MessageDialog,
        update: UpdateInfo,
        result: UpdateDownload | None,
        error: str | None,
    ) -> bool:
        progress.destroy()
        self.downloading = False
        self.cancel = None
        if error:
            self.window.notify(error)
            return False
        details = tr(
            "Arquivo salvo em:\n{path}\n\nO AppImage atual continua intacto. Abra o novo arquivo quando quiser usar a atualização.",
            path=str(result.path),
        )
        if result.already_downloaded:
            details = tr("A atualização já estava baixada e o checksum foi confirmado.") + "\n\n" + details
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            text=tr("Proton Phantom {version} baixado", version=update.version),
            secondary_text=details,
        )
        dialog.add_button(tr("Concluir"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Abrir pasta"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                try:
                    Gio.AppInfo.launch_default_for_uri(result.path.parent.as_uri(), None)
                except (GLib.Error, OSError) as open_error:
                    self.window.notify(str(open_error))

        dialog.connect("response", chosen)
        dialog.show()
        return False
