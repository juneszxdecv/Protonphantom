from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from .anticheat import AntiCheatService, AntiCheatStatus
from .dependencies import PACKAGES, DependencyManager, DependencyResult
from .i18n import tr
from .models import Game
from .runners import RUNNER_SOURCES, RunnerManager, RunnerRecord
from .widgets import box, button, game_dropdown, label, margins

if TYPE_CHECKING:
    from .ui import PhantomWindow


class RunnerPanel:
    def __init__(self, window: PhantomWindow) -> None:
        self.window = window
        self.runners = RunnerManager(window.library)
        self.dependencies = DependencyManager(window.library, window.backups, self.runners)
        self.anti_cheat = AntiCheatService()
        self.busy = False
        self.cancel: threading.Event | None = None
        self.anti_cheat_results: dict[str, AntiCheatStatus] = {}
        self.anti_cheat_loading: set[str] = set()
        self.source_buttons: dict[str, Gtk.Button] = {}
        self.runtime_buttons: list[Gtk.Button] = []
        self.package_checkboxes: dict[str, Gtk.CheckButton] = {}
        self.dependencies_button: Gtk.Button | None = None
        self.game_selector: Gtk.DropDown | None = None
        self.progress_bar: Gtk.ProgressBar | None = None
        self.progress_label: Gtk.Label | None = None
        self.cancel_button: Gtk.Button | None = None
        self.activation_game: Game | None = None

    def update_library(self) -> None:
        self.runners.library = self.window.library
        self.runners.tools_dir = self.window.library.root / "compatibilitytools.d" if self.window.library.root else None
        self.dependencies.library = self.window.library

    def refresh(self) -> None:
        self.build()
        if self.window.current_game:
            self._load_anti_cheat(self.window.current_game)

    def build(self) -> None:
        content = self.window._page("runners")
        self.window._header_actions(
            content,
            "Runners e dependências",
            "Baixe Proton, Wine e bibliotecas sem caçar arquivos por aí.",
        )
        content.append(label("Runners da comunidade", "section-title"))
        if self.runners.tools_dir:
            content.append(label(f"Instalação por usuário em {self.runners.tools_dir}. A Steam pode precisar ser reiniciada.", "caption", wrap=True))
        else:
            content.append(label("Localize a Steam nas configurações para instalar runners.", "caption status-warning", wrap=True))
        cards = box(spacing=14)
        cards.set_homogeneous(True)
        self.source_buttons = {}
        for source in RUNNER_SOURCES:
            card = box(True, 9, css="card")
            margins(card, 17)
            card.append(label(source.name, "field-label"))
            card.append(label(source.description, "caption", wrap=True))
            card.append(label(source.repository, "small muted", wrap=True))
            install = button("Instalar versão mais recente", "secondary-button", "document-download-symbolic")
            install.set_halign(Gtk.Align.START)
            install.connect("clicked", lambda _widget, key=source.key: self._install_runner(key))
            card.append(install)
            self.source_buttons[source.key] = install
            cards.append(card)
        content.append(cards)
        game = self.window.current_game or (self.window.games[0] if self.window.games else None)
        self.window.current_game = game
        if not game:
            content.append(label("Instale um jogo para gerenciar dependências e anti-cheat.", "page-subtitle", wrap=True))
            self._sync_busy()
            return
        content.append(label("Anti-cheat", "section-title"))
        content.append(self._anti_cheat_view(game))
        content.append(label("Dependências do jogo", "section-title"))
        selector = box(spacing=10, css="card")
        margins(selector, 15)
        selector.append(label("Jogo", "field-label"))
        dropdown, games = game_dropdown(self.window.games, game.app_id)
        self.game_selector = dropdown
        selector.append(dropdown)
        content.append(selector)

        def choose_game(*_args) -> None:
            index = dropdown.get_selected()
            if index < len(games) and games[index].app_id != self.window.current_game.app_id:
                self.window.current_game = games[index]
                self.build()
                self._load_anti_cheat(games[index])

        dropdown.connect("notify::selected", choose_game)
        packages = box(True, 9, css="form-card")
        margins(packages, 18)
        recommendations = self.dependencies.recommendations(game)
        self.package_checkboxes = {}
        for key, definition in PACKAGES.items():
            present = self.dependencies.is_installed(game, key)
            check = Gtk.CheckButton(label=key, active=key in recommendations)
            check.set_tooltip_text(tr(definition.description))
            packages.append(check)
            description = definition.description
            if present:
                description += " Arquivos já encontrados no prefixo. Selecione somente para reinstalar."
            packages.append(label(description, "field-help", wrap=True))
            self.package_checkboxes[key] = check
        packages.append(label("As sugestões vêm de uma base local limitada. Para outros jogos, escolha manualmente. Um backup será criado antes de alterar o prefixo.", "field-help", wrap=True))
        self.dependencies_button = button("Instalar selecionadas", "primary-button", "document-download-symbolic")
        self.dependencies_button.set_halign(Gtk.Align.START)
        self.dependencies_button.connect("clicked", lambda *_: self._confirm_dependencies(game))
        packages.append(self.dependencies_button)
        content.append(packages)
        self.progress_label = label("", "caption", wrap=True)
        content.append(self.progress_label)
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_hexpand(True)
        content.append(self.progress_bar)
        self.cancel_button = button("Cancelar", "secondary-button", "process-stop-symbolic")
        self.cancel_button.set_halign(Gtk.Align.START)
        self.cancel_button.connect("clicked", lambda *_: self.cancel_operation())
        content.append(self.cancel_button)
        self._sync_busy()

    def _anti_cheat_view(self, game: Game) -> Gtk.Box:
        card = box(True, 10, css="card")
        margins(card, 17)
        card.append(label(f"Anti-cheat — {game.name}", "field-label"))
        status = self.anti_cheat_results.get(game.app_id)
        self.runtime_buttons = []
        if not status:
            card.append(label("Verificando arquivos e o catálogo da comunidade...", "caption", wrap=True))
            return card
        engine = tr({
            "eac": "Easy Anti-Cheat",
            "battleye": "BattlEye",
            "other": "Outro anti-cheat",
            "none": "Nenhum anti-cheat conhecido",
        }.get(status.engine, "EAC/BattlEye não identificado"))
        support = tr({
            "supported": "compatível",
            "running": "funcionando, mas pode quebrar com atualizações",
            "unsupported": "sem suporte confirmado no Linux",
            "unknown": "suporte ainda não confirmado",
        }[status.support])
        card.append(label(f"{engine} • {support}", "caption", wrap=True))
        if status.detail:
            card.append(label(status.detail, "small muted", wrap=True))
        runtime = status.runtime
        if runtime:
            app_id, name = runtime
            if self.window.library.is_app_installed(app_id):
                card.append(label(f"{name} já está instalado.", "caption status-ok", wrap=True))
            else:
                install = button("Instalar runtime oficial", "secondary-button", "document-download-symbolic")
                install.set_halign(Gtk.Align.START)
                install.connect("clicked", lambda *_: self._install_runtime(status))
                card.append(install)
                self.runtime_buttons.append(install)
        elif status.support == "unsupported":
            card.append(label("O Proton Phantom não contorna anti-cheat. Consulte o status atual antes de tentar jogar on-line.", "field-help status-warning", wrap=True))
        elif status.engine == "other":
            card.append(label("Este jogo usa outro sistema de anti-cheat; não há runtime EAC/BattlEye para instalar.", "field-help", wrap=True))
        else:
            card.append(label("Nenhum runtime EAC/BattlEye precisa ser instalado agora.", "field-help", wrap=True))
        source = button("Ver status na comunidade", "ghost-button", "external-link-symbolic")
        source.set_halign(Gtk.Align.START)
        source.connect("clicked", lambda *_: Gio.AppInfo.launch_default_for_uri(status.source_url, None))
        card.append(source)
        return card

    def _load_anti_cheat(self, game: Game) -> None:
        if game.app_id in self.anti_cheat_results or game.app_id in self.anti_cheat_loading:
            return
        self.anti_cheat_loading.add(game.app_id)

        def work() -> None:
            result = self.anti_cheat.check(game, allow_network=True)
            GLib.idle_add(self._anti_cheat_loaded, game.app_id, result)

        threading.Thread(target=work, daemon=True).start()

    def _anti_cheat_loaded(self, app_id: str, result: AntiCheatStatus) -> bool:
        self.anti_cheat_loading.discard(app_id)
        self.anti_cheat_results[app_id] = result
        if self.window.current_page == "runners" and self.window.current_game and self.window.current_game.app_id == app_id:
            self.build()
        return False

    def _can_start(self) -> bool:
        if self.busy or self.window.optimization_active:
            self.window.notify("Termine a operação atual antes de iniciar outra.")
            return False
        return True

    def _start_operation(self, message: str) -> None:
        self.busy = True
        self.cancel = threading.Event()
        self._sync_busy()
        if self.progress_label:
            self.progress_label.set_text(tr(message))
        if self.progress_bar:
            self.progress_bar.set_fraction(0)

    def _sync_busy(self) -> None:
        for widget in self.source_buttons.values():
            widget.set_sensitive(not self.busy)
        for widget in self.runtime_buttons:
            widget.set_sensitive(not self.busy)
        if self.dependencies_button:
            self.dependencies_button.set_sensitive(not self.busy)
        if self.game_selector:
            self.game_selector.set_sensitive(not self.busy)
        if self.progress_label:
            self.progress_label.set_visible(self.busy)
        if self.progress_bar:
            self.progress_bar.set_visible(self.busy)
        if self.cancel_button:
            self.cancel_button.set_visible(self.busy)
            self.cancel_button.set_sensitive(True)

    def cancel_operation(self) -> None:
        if self.cancel:
            self.cancel.set()
        if self.cancel_button:
            self.cancel_button.set_sensitive(False)
        if self.progress_label:
            self.progress_label.set_text(tr("Cancelando depois da etapa atual..."))

    def _install_runner(self, source_key: str) -> None:
        if not self._can_start():
            return
        source = next(item for item in RUNNER_SOURCES if item.key == source_key)
        game = self.window.current_game
        if game:
            detail = f"O runner será baixado e ativado no perfil de {game.name}. Se o Proton atual mudar, um backup será criado antes. A Steam pode precisar ser reiniciada."
            accept = "Baixar e ativar"
        else:
            detail = "O runner será instalado na sua pasta de usuário. Nenhum jogo será alterado."
            accept = "Instalar"
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=tr(f"Instalar {source.name}?"),
            secondary_text=tr(detail),
        )
        dialog.add_button(tr("Cancelar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr(accept), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source_dialog: Gtk.MessageDialog, response: int) -> None:
            source_dialog.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                self.activation_game = game
                self._start_runner_download(source_key)

        dialog.connect("response", chosen)
        dialog.show()

    def _start_runner_download(self, source_key: str) -> None:
        self._start_operation("Consultando a versão mais recente no GitHub...")

        def work() -> None:
            try:
                record = self.runners.install(source_key, self._runner_progress, self.cancel)
                GLib.idle_add(self._runner_finished, record, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._runner_finished, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _runner_progress(self, stage: str, current: int, total: int) -> None:
        GLib.idle_add(self._update_progress, stage, current, total)

    def _update_progress(self, stage: str, current: int, total: int) -> bool:
        fraction = current / total if total else 0
        if self.progress_bar:
            self.progress_bar.set_fraction(min(1, fraction))
        if self.progress_label:
            if stage == "download":
                text = tr("Baixando... {percent}%", percent=round(fraction * 100))
            elif stage == "extract":
                text = tr("Extraindo com segurança... {percent}%", percent=round(fraction * 100))
            else:
                text = tr("Concluindo a instalação...")
            self.progress_label.set_text(text)
        return False

    def _runner_finished(self, record: RunnerRecord | None, error: str | None) -> bool:
        self.busy = False
        self.cancel = None
        if error:
            self.activation_game = None
            self.build()
            self.window.notify(error)
            return False
        assert record is not None
        self.window.library.scan()
        self.window.refresh_all()
        if record.already_installed:
            self.window.notify(f"{record.release} já estava instalado. Nenhum download foi necessário.")
        else:
            self.window.notify(f"{record.tool_name} foi instalado. Reinicie a Steam e escolha-o no perfil do jogo.")
        game = self.activation_game
        self.activation_game = None
        if game:
            profile = self.window.store.get(game.app_id, game.proton, game.launch_options)
            profile.proton = record.tool_name
            self.window._backup_and_apply_profile(game, profile)
        return False

    def _confirm_dependencies(self, game: Game) -> None:
        if not self._can_start():
            return
        selected = [key for key, check in self.package_checkboxes.items() if check.get_active()]
        if not selected:
            self.window.notify("Escolha ao menos uma dependência para instalar.")
            return
        warning = "O Wine-GE será instalado primeiro, se necessário. Um backup será criado antes de alterar o prefixo."
        status = self.anti_cheat_results.get(game.app_id)
        if status and status.engine not in {"", "none"}:
            warning += "\n\nEste jogo usa anti-cheat. Pacotes de terceiros podem causar instabilidade ou bloqueios. Continue somente se essas dependências forem realmente necessárias."
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=tr(f"Instalar dependências em {game.name}?"),
            secondary_text=tr(warning),
        )
        dialog.add_button(tr("Cancelar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Instalar"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                self._install_dependencies(game, selected)

        dialog.connect("response", chosen)
        dialog.show()

    def _install_dependencies(self, game: Game, selected: list[str]) -> None:
        self._start_operation("Preparando o Winetricks e o Wine...")

        def work() -> None:
            try:
                if not self.runners.wine_binary():
                    self.runners.install("wine-ge", self._runner_progress, self.cancel)
                force = any(self.dependencies.is_installed(game, key) for key in selected)
                result = self.dependencies.install(game, selected, self._dependency_progress, self.cancel, force=force)
                GLib.idle_add(self._dependencies_finished, result, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._dependencies_finished, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _dependency_progress(self, package: str, stage: str, current: int, total: int) -> None:
        GLib.idle_add(self._dependency_progress_update, package, stage, current, total)

    def _dependency_progress_update(self, package: str, stage: str, current: int, total: int) -> bool:
        if self.progress_bar:
            self.progress_bar.set_fraction(1 if stage == "done" else (current - 1) / max(1, total))
        if self.progress_label:
            self.progress_label.set_text(tr("Instalação concluída." if stage == "done" else f"Instalando {package} ({current}/{total})..."))
        return False

    def _dependencies_finished(self, result: DependencyResult | None, error: str | None) -> bool:
        self.busy = False
        self.cancel = None
        if error:
            self.build()
            self.window.notify(error)
            return False
        assert result is not None
        self.build()
        if not result.installed:
            self.window.notify("Esses arquivos já estavam no prefixo. Nenhuma reinstalação foi necessária.")
        else:
            backup = " Backup criado." if result.backup else ""
            self.window.notify(f"Dependências instaladas: {', '.join(result.installed)}.{backup}")
        return False

    def _install_runtime(self, status: AntiCheatStatus) -> None:
        runtime = status.runtime
        if not runtime or not self._can_start():
            return
        app_id, name = runtime
        self._start_operation(f"Instalando {name} pela Steam...")

        def work() -> None:
            try:
                changed = self.window.optimizer.install_steam_app(app_id, name, self.cancel)
                GLib.idle_add(self._runtime_finished, app_id, changed, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._runtime_finished, app_id, False, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _runtime_finished(self, app_id: str, changed: bool, error: str | None) -> bool:
        self.busy = False
        self.cancel = None
        if error:
            self.build()
            self.window.notify(error)
            return False
        self.window.library.scan()
        self.build()
        self.window.notify("Runtime instalado pela Steam." if changed else "Esse runtime já estava instalado.")
        return False
