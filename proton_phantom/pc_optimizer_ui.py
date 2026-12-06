from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .cleanup_ui import CleanupPanel
from .i18n import tr
from .pc_optimizer import CloseAppsResult, PCOptimizer, PCSnapshot, ProcessUsage
from .widgets import box, button, label

if TYPE_CHECKING:
    from .ui import PhantomWindow


class PCOptimizerPanel:
    def __init__(self, window: PhantomWindow) -> None:
        self.window = window
        self.optimizer = PCOptimizer()
        self.cleanup = CleanupPanel(self.window)
        self.snapshot: PCSnapshot | None = None
        self.busy = False
        self.refresh_button: Gtk.Button | None = None
        self.close_button: Gtk.Button | None = None
        self.progress_label: Gtk.Label | None = None
        self.progress_bar: Gtk.ProgressBar | None = None
        self.selection: list[tuple[Gtk.CheckButton, ProcessUsage]] = []

    def build(self) -> None:
        content = self.window._page("pc-optimization")
        self.selection = []
        self.refresh_button = button("Analisar agora", "secondary-button", "view-refresh-symbolic")
        self.refresh_button.connect("clicked", lambda *_: self.analyze())
        self.window._header_actions(
            content,
            "Deixe seu PC mais leve",
            "Descubra o que está pesando e escolha o que fazer. Nada muda sem a sua autorização.",
            self.refresh_button,
        )
        self.progress_label = label("", "caption", wrap=True)
        self.progress_bar = Gtk.ProgressBar()
        content.append(self.progress_label)
        content.append(self.progress_bar)
        if not self.snapshot:
            empty = box(True, 12, css="card performance-card")
            empty.append(label("Veja o que está usando seu PC", "section-title"))
            empty.append(label("Clique em Analisar agora para medir CPU, memória e disco por um instante. Depois, você verá recomendações e os programas que mais pesam.", "page-subtitle", wrap=True))
            empty.append(label("Nenhum aplicativo é encerrado durante a análise.", "field-help", wrap=True))
            content.append(empty)
        else:
            self._build_snapshot(content, self.snapshot)
        self.cleanup.build(content)
        self._sync_busy()

    def _build_snapshot(self, content: Gtk.Box, snapshot: PCSnapshot) -> None:
        stats = box(spacing=12)
        stats.set_homogeneous(True)
        values = [
            ("CPU do sistema", f"{snapshot.cpu_percent:.1f}%"),
            (tr("RAM em uso de {total} GB", total=f"{snapshot.ram_total_gb:.1f}"), f"{snapshot.ram_used_gb:.1f} GB"),
            ("Swap em uso", f"{snapshot.swap_used_gb:.1f} GB" if snapshot.swap_total_gb else tr("Sem swap")),
            ("Pressão no disco", f"{snapshot.io_pressure:.1f}%"),
        ]
        if snapshot.gpu_percent is not None:
            values.append(("GPU NVIDIA do sistema", f"{snapshot.gpu_percent:.1f}%"))
        for title, value in values:
            card = box(True, 5, css="stat-card performance-stat")
            card.append(label(value, "stat-value"))
            card.append(label(title, "stat-label", wrap=True))
            stats.append(card)
        content.append(stats)
        content.append(label("O que pode estar atrapalhando", "section-title"))
        for item in snapshot.advice:
            card = box(True, 8, css="card performance-card")
            color = {"warning": "status-warning", "recommended": "mint", "ok": "mint"}.get(item.kind, "muted")
            card.append(label(item.title, f"field-label {color}", wrap=True))
            card.append(label(item.detail, "caption", wrap=True))
            content.append(card)

        content.append(label("Programas que mais pesam", "section-title"))
        content.append(label("Nos processos, 100% equivale a um núcleo da CPU; valores maiores indicam uso de vários núcleos. A RAM de apps com vários processos pode incluir áreas compartilhadas.", "field-help", wrap=True))
        for process in snapshot.processes:
            row = box(spacing=13, css="list-row")
            if process.closable:
                checkbox = Gtk.CheckButton(label=process.display_name)
                checkbox.connect("toggled", lambda *_: self._sync_close_button())
                row.append(checkbox)
                self.selection.append((checkbox, process))
            else:
                name = box(True, 3)
                name.append(label(process.display_name, "field-label"))
                name.append(label("Somente leitura", "small muted"))
                row.append(name)
            count_text = "{count} processo" if len(process.pids) == 1 else "{count} processos"
            count = label(tr(count_text, count=len(process.pids)), "small muted")
            count.set_size_request(105, -1)
            row.append(count)
            spacer = box()
            spacer.set_hexpand(True)
            row.append(spacer)
            cpu = label(f"{process.cpu_percent:.1f}% CPU", "field-label")
            cpu.set_size_request(105, -1)
            row.append(cpu)
            ram = label(f"{process.ram_gb:.2f} GB RAM", "field-label")
            ram.set_size_request(115, -1)
            row.append(ram)
            content.append(row)
        self.close_button = button("Encerrar apps selecionados", "secondary-button", "process-stop-symbolic")
        self.close_button.set_halign(Gtk.Align.START)
        self.close_button.connect("clicked", lambda *_: self.confirm_close())
        content.append(self.close_button)
        content.append(label("Você só pode selecionar apps conhecidos e pertencentes ao seu usuário. Processos do sistema, jogos, Steam e o próprio Phantom ficam fora da lista.", "field-help", wrap=True))

    def analyze(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.build()
        self.progress_label.set_text(tr("Medindo os recursos do PC por um instante..."))

        def work() -> None:
            try:
                result = self.optimizer.analyze()
                GLib.idle_add(self._analysis_ready, result, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._analysis_ready, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _analysis_ready(self, result: PCSnapshot | None, error: str | None) -> bool:
        self.busy = False
        if error:
            self.window.notify(error)
        else:
            self.snapshot = result
            self.window.notify("Análise do PC concluída. Veja o que está pesando.")
        self.build()
        return False

    def _sync_busy(self) -> None:
        if self.refresh_button:
            self.refresh_button.set_sensitive(not self.busy)
        if self.progress_label:
            self.progress_label.set_visible(self.busy)
        if self.progress_bar:
            self.progress_bar.set_visible(self.busy)
        self._sync_close_button()

    def _sync_close_button(self) -> None:
        if self.close_button:
            selected = any(check.get_active() for check, _process in self.selection)
            self.close_button.set_sensitive(selected and not self.busy)

    def confirm_close(self) -> None:
        selected = [process for check, process in self.selection if check.get_active()]
        if not selected or self.busy:
            return
        names = ", ".join(process.display_name for process in selected)
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            text=tr("Encerrar os apps selecionados?"),
            secondary_text=tr(
                "Apps a encerrar: {names}. Salve seu trabalho antes de continuar. O Phantom enviará somente um pedido de encerramento, sem forçar nem encerrar outros processos.",
                names=names,
            ),
        )
        dialog.add_button(tr("Cancelar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Encerrar apps"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            if response != Gtk.ResponseType.ACCEPT:
                return
            self.busy = True
            self._sync_busy()
            self.progress_label.set_text(tr("Encerrando somente os apps selecionados..."))

            def work() -> None:
                try:
                    result = self.optimizer.close_selected(selected)
                    GLib.idle_add(self._close_ready, result, None)
                except (OSError, RuntimeError) as error:
                    GLib.idle_add(self._close_ready, None, str(error))

            threading.Thread(target=work, daemon=True).start()

        dialog.connect("response", chosen)
        dialog.show()

    def _close_ready(self, result: CloseAppsResult | None, error: str | None) -> bool:
        self.busy = False
        if error:
            self.window.notify(error)
        elif result.failed:
            self.window.notify(tr(
                "{closed} processos receberam o pedido de encerramento; {failed} não puderam ser encerrados.",
                closed=result.closed,
                failed=result.failed,
            ))
        else:
            self.window.notify(tr("Pedido de encerramento enviado para {count} processos.", count=result.closed))
        self.analyze()
        return False
