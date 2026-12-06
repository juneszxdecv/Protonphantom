from __future__ import annotations

import threading
from datetime import datetime
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .analysis import GameAnalysis, GameAnalyzer
from .i18n import current_language, tr
from .models import Game, SystemInfo
from .monitor import GameMonitor, SessionSummary
from .system import collect_system_info
from .tools import ToolManager
from .widgets import box, button, game_dropdown, label, margins

if TYPE_CHECKING:
    from .ui import PhantomWindow


class PerformancePanel:
    def __init__(self, window: PhantomWindow) -> None:
        self.window = window
        self.monitor = GameMonitor()
        self.tools = ToolManager()
        self.analyzer = GameAnalyzer(window.system_info)
        self.analysis: GameAnalysis | None = None
        self.summary: SessionSummary | None = None
        self.busy = False
        self.progress_label: Gtk.Label | None = None
        self.progress_bar: Gtk.ProgressBar | None = None
        self.analyze_button: Gtk.Button | None = None
        self.preset_button: Gtk.Button | None = None
        self.download_button: Gtk.Button | None = None
        self.monitor_button: Gtk.Button | None = None
        self.monitor_status: Gtk.Label | None = None

    def build(self) -> None:
        content = self.window._page("performance")
        self.window._header_actions(
            content,
            "Desempenho do seu jeito",
            "Analise seu PC, receba sugestões e compare os resultados depois de jogar.",
        )
        game = self.window.current_game or (self.window.games[0] if self.window.games else None)
        self.window.current_game = game
        self.download_button = None
        self.preset_button = None
        if game and (not self.summary or self.summary.app_id != game.app_id):
            self.summary = self.monitor.latest(game.app_id)
        if not game:
            content.append(label("Instale um jogo para analisar a compatibilidade e acompanhar o desempenho.", "page-subtitle", wrap=True))
            return
        selector = box(spacing=10, css="card performance-card")
        selector.append(label("Jogo", "field-label"))
        dropdown, games = game_dropdown(self.window.games, game.app_id)
        selector.append(dropdown)
        self.analyze_button = button("Analisar PC e jogo", "primary-button", "system-search-symbolic")
        self.analyze_button.connect("clicked", lambda *_: self.analyze(game))
        selector.append(self.analyze_button)
        content.append(selector)

        def choose_game(*_args) -> None:
            index = dropdown.get_selected()
            if index < len(games) and games[index].app_id != game.app_id:
                self.window.current_game = games[index]
                self.analysis = None
                self.summary = self.monitor.latest(games[index].app_id)
                self.build()

        dropdown.connect("notify::selected", choose_game)
        controls = box(spacing=10)
        self.monitor_button = button(
            "Encerrar monitoramento" if self.monitor.active_game else "Monitorar próxima execução",
            "secondary-button",
            "utilities-system-monitor-symbolic",
        )
        self.monitor_button.connect("clicked", lambda *_: self.toggle_monitor(game))
        controls.append(self.monitor_button)
        content.append(controls)
        self.monitor_status = label(self._monitor_text(), "caption", wrap=True)
        content.append(self.monitor_status)
        self.progress_label = label("", "caption", wrap=True)
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_hexpand(True)
        content.append(self.progress_label)
        content.append(self.progress_bar)
        self._sync_busy()
        if self.analysis:
            self._build_analysis(content)
        else:
            content.append(label("Ainda não há uma análise deste jogo. A leitura dos arquivos e do PC é feita localmente, sem executar scripts de terceiros.", "page-subtitle", wrap=True))
        self._build_summary(content)

    def _build_analysis(self, content: Gtk.Box) -> None:
        analysis = self.analysis
        assert analysis is not None
        card = box(True, 12, css="card performance-card")
        card.append(label(analysis.summary, "section-title"))
        card.append(label(f"{tr('Confiança')}: {tr(analysis.confidence)}  •  {tr(analysis.engine)}  •  {tr(analysis.architecture)}", "caption", wrap=True))
        card.append(label(tr("Executável identificado: {executable}", executable=analysis.executable), "small muted", wrap=True))
        self.preset_button = button("Aplicar preset recomendado", "primary-button", "emblem-system-symbolic")
        self.preset_button.set_halign(Gtk.Align.START)
        self.preset_button.connect("clicked", lambda *_: self.apply_preset())
        card.append(self.preset_button)
        card.append(label("A previsão é uma estimativa baseada no seu PC e nos arquivos do jogo, não uma garantia de funcionamento.", "field-help", wrap=True))
        content.append(card)
        self._build_system(content, analysis.system)
        content.append(label("Recomendações e cuidados", "section-title"))
        for item in analysis.advice:
            row = box(True, 8, css="card performance-card")
            kind = {"recommended": "RECOMENDADO", "optional": "OPCIONAL", "avoid": "EVITE"}.get(item.kind, "OPCIONAL")
            color = {"recommended": "mint", "optional": "muted", "avoid": "status-warning"}.get(item.kind, "muted")
            row.append(label(kind, f"small {color}"))
            row.append(label(item.title, "field-label"))
            row.append(label(item.detail, "caption", wrap=True))
            if item.action == "download_mangohud":
                self.download_button = button("Baixar e ativar", "secondary-button", "document-download-symbolic")
                self.download_button.set_halign(Gtk.Align.START)
                self.download_button.connect("clicked", lambda *_: self.download_mangohud())
                row.append(self.download_button)
            content.append(row)
        self._sync_busy()

    def _build_system(self, content: Gtk.Box, system: SystemInfo) -> None:
        content.append(label("Seu PC", "section-title"))
        card = box(True, 12, css="card performance-card")
        grid = Gtk.Grid(column_spacing=24, row_spacing=17)
        grid.set_column_homogeneous(True)
        unknown = tr("Não identificado")
        cpu = system.cpu or unknown
        if system.cpu_threads:
            cpu = tr("{cpu}  •  {count} threads", cpu=cpu, count=system.cpu_threads)
        specifications = [
            ("Processador (CPU)", cpu),
            ("Memória RAM", f"{system.memory_gb:.1f} GB" if system.memory_gb else unknown),
            ("Placas de vídeo (GPU)", system.gpu),
            ("VRAM detectada", f"{system.gpu_memory_gb:.1f} GB" if system.gpu_memory_gb else unknown),
            ("Sistema Linux", system.distribution),
            ("Versão do kernel", system.kernel or unknown),
            ("Área de trabalho", system.desktop or unknown),
        ]
        for index, (title, value) in enumerate(specifications):
            item = box(True, 5)
            item.set_hexpand(True)
            item.append(label(title, "small muted"))
            item.append(label(value, "field-label", wrap=True))
            grid.attach(item, index % 2, index // 2, 1, 1)
        card.append(grid)
        content.append(card)

        driver_card = box(True, 10, css="card performance-card")
        driver_card.append(label("Driver de vídeo", "section-title"))
        driver = tr(system.driver_name)
        if system.driver_version:
            driver = tr("{driver}  •  versão {version}", driver=driver, version=system.driver_version)
        driver_card.append(label(tr("Em uso no Linux: {driver}", driver=driver), "field-label", wrap=True))
        if system.driver_packages:
            driver_card.append(label(tr(
                "Pacotes instalados: {packages}",
                packages=", ".join(system.driver_packages),
            ), "small muted", wrap=True))
        if system.driver_name == "Não identificado":
            compatibility = "Não foi possível confirmar o driver em uso."
            compatibility_css = "status-warning"
        elif system.vulkan:
            compatibility = "Driver ativo no Linux e Vulkan disponível."
            compatibility_css = "mint"
        else:
            compatibility = "Driver ativo no Linux, mas Vulkan não foi detectado."
            compatibility_css = "status-warning"
        driver_card.append(label(compatibility, f"small {compatibility_css}", wrap=True))
        if system.driver_check == "update_available":
            update_title = "Atualização de driver disponível"
            update_detail = tr(
                "O pacman encontrou: {updates}. Atualize pelo gerenciador de pacotes da sua distribuição.",
                updates="; ".join(system.driver_updates),
            )
            update_css = "status-warning"
        elif system.driver_check == "no_pending_updates":
            update_title = "Nenhuma atualização pendente nos dados locais"
            update_detail = "O pacman não encontrou atualizações para os pacotes de vídeo na última sincronização. Isso não confirma a versão mais recente oferecida pelo fabricante."
            update_css = "mint"
        else:
            update_title = "Atualização do driver não confirmada"
            update_detail = "Não há dados confiáveis do gerenciador de pacotes para dizer se existe uma versão mais recente. O app não instala nem atualiza drivers automaticamente."
            update_css = "status-warning"
        driver_card.append(label(update_title, f"field-label {update_css}", wrap=True))
        driver_card.append(label(update_detail, "caption", wrap=True))
        driver_card.append(label("Um driver carregado confirma que o módulo foi aceito pelo kernel atual; não garante compatibilidade com todos os jogos.", "field-help", wrap=True))
        content.append(driver_card)

    def _build_summary(self, content: Gtk.Box) -> None:
        content.append(label("Depois de jogar", "section-title"))
        summary = self.summary
        if not summary:
            content.append(label("Jogue com o monitor ativo para receber tempo de sessão, uso de recursos, FPS quando disponível e dicas personalizadas.", "page-subtitle", wrap=True))
            return
        card = box(True, 12, css="card performance-card")
        card.append(label(summary.game_name, "field-label"))
        try:
            started = datetime.fromisoformat(summary.started_at).strftime("%m/%d/%Y %H:%M" if current_language() == "en_US" else "%d/%m/%Y %H:%M")
        except ValueError:
            started = summary.started_at
        card.append(label(tr(
            "{started}  •  {duration}s  •  {count} amostras",
            started=started,
            duration=summary.duration_seconds,
            count=summary.samples,
        ), "caption", wrap=True))
        stats = box(spacing=12)
        stats.set_homogeneous(True)
        values = [
            ("CPU média", f"{summary.cpu_average:.1f}%"),
            ("RAM de pico", f"{summary.ram_peak_gb:.2f} GB"),
            ("FPS médio", f"{summary.fps_average:.1f}" if summary.fps_samples else "Sem dados"),
            ("FPS mínimo", f"{summary.fps_min:.1f}" if summary.fps_samples else "Sem dados"),
        ]
        if summary.gpu_peak:
            values.append(("GPU do sistema — pico", f"{summary.gpu_peak:.1f}%"))
        for title_value, value in values:
            stat = box(True, 5, css="stat-card performance-stat")
            stat.append(label(value, "stat-value"))
            stat.append(label(title_value, "stat-label", wrap=True))
            stats.append(stat)
        card.append(stats)
        content.append(card)
        tips = box(True, 9, css="form-card performance-card")
        tips.append(label("Dicas desta sessão", "section-title"))
        for advice in summary.advice:
            tips.append(label(advice, "caption", wrap=True))
        content.append(tips)

    def _monitor_text(self) -> str:
        if not self.monitor.active_game:
            return "Nenhuma sessão em andamento."
        if self.monitor.waiting:
            return "Aguardando o jogo abrir. Você pode iniciá-lo quando quiser."
        return "Coletando métricas durante o jogo. O resumo aparece quando ele fechar."

    def _sync_busy(self) -> None:
        for widget in [self.analyze_button, self.preset_button, self.download_button]:
            if widget:
                widget.set_sensitive(not self.busy)
        if self.progress_label:
            self.progress_label.set_visible(self.busy)
        if self.progress_bar:
            self.progress_bar.set_visible(self.busy)

    def analyze(self, game: Game) -> None:
        if self.busy:
            return
        self.busy = True
        self._sync_busy()
        if self.progress_label:
            self.progress_label.set_text(tr("Lendo os arquivos do jogo e as informações do PC..."))

        def work() -> None:
            try:
                profile = self.window.store.get(game.app_id, game.proton, game.launch_options)
                self.analyzer.system_info = collect_system_info()
                result = self.analyzer.analyze(game, profile)
                GLib.idle_add(self._analysis_ready, result, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._analysis_ready, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _analysis_ready(self, result: GameAnalysis | None, error: str | None) -> bool:
        self.busy = False
        if error:
            self.window.notify(error)
        else:
            self.analysis = result
            self.window.system_info = result.system
            self.window.diagnostics_service.system_info = result.system
            self.window.notify("Análise concluída. Confira as sugestões para este jogo.")
        self.build()
        return False

    def apply_preset(self) -> None:
        if not self.analysis or self.busy or not self.window.current_game:
            return
        self.window._backup_and_apply_profile(self.window.current_game, self.analysis.recommended_profile)

    def download_mangohud(self) -> None:
        game = self.window.current_game
        if not game or self.busy:
            return
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=tr("Baixar e ativar o MangoHud?"),
            secondary_text=tr("O pacote oficial será baixado e validado por usuário, sem escrever em /usr. Depois disso, o MangoHud será ativado neste perfil para mostrar métricas e registrar FPS."),
        )
        dialog.add_button(tr("Cancelar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Baixar e ativar"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            if response != Gtk.ResponseType.ACCEPT:
                return
            self.busy = True
            self._sync_busy()
            if self.progress_label:
                self.progress_label.set_text(tr("Baixando o MangoHud oficial..."))

            def work() -> None:
                try:
                    record = self.tools.install_mangohud(self._tool_progress)
                    GLib.idle_add(self._mangohud_ready, game, record, None)
                except (OSError, RuntimeError, ValueError) as error:
                    GLib.idle_add(self._mangohud_ready, game, None, str(error))

            threading.Thread(target=work, daemon=True).start()

        dialog.connect("response", chosen)
        dialog.show()

    def _tool_progress(self, stage: str, current: int, total: int) -> None:
        GLib.idle_add(self._download_progress, current, total)

    def _download_progress(self, current: int, total: int) -> bool:
        if self.progress_bar and total:
            self.progress_bar.set_fraction(current / total)
        if self.progress_label and total:
            self.progress_label.set_text(tr("Baixando o MangoHud... {percent}%", percent=round(current / total * 100)))
        return False

    def _mangohud_ready(self, game: Game, record, error: str | None) -> bool:
        self.busy = False
        if error:
            self.build()
            self.window.notify(error)
            return False
        profile = self.window.store.get(game.app_id, game.proton, game.launch_options)
        profile.mangohud = True
        profile.monitor_performance = True
        self.window._backup_and_apply_profile(game, profile)
        self.build()
        self.window.notify("MangoHud baixado e ativado neste perfil.")
        return False

    def toggle_monitor(self, game: Game) -> None:
        if self.monitor.active_game:
            self.monitor.stop()
            if self.monitor_status:
                self.monitor_status.set_text(tr("Encerrando a sessão e preparando as estatísticas..."))
            return
        self.start_monitor(game)

    def start_monitor(self, game: Game) -> None:
        try:
            self.monitor.start(game, self._session_finished, self._monitor_status_changed)
        except RuntimeError as error:
            self.window.notify(str(error))
            return
        self.build()

    def _monitor_status_changed(self, status: str) -> None:
        GLib.idle_add(self._update_monitor_status, status)

    def _update_monitor_status(self, status: str) -> bool:
        if self.monitor_status:
            self.monitor_status.set_text(tr("Aguardando o jogo abrir..." if status == "waiting" else "Coletando métricas durante o jogo..."))
        return False

    def _session_finished(self, summary: SessionSummary) -> None:
        GLib.idle_add(self._session_ready, summary)

    def _session_ready(self, summary: SessionSummary) -> bool:
        self.summary = summary
        self.build()
        self.window.notify("Sessão analisada. Confira as estatísticas e as dicas.")
        return False
