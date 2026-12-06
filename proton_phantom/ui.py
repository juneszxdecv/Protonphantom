from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from . import __version__
from .backups import BackupManager, format_bytes
from .community import CommunityService, CommunitySummary
from .graphics import LSFG_SOURCE_URL, FrameGenerationService, tool_available
from .i18n import current_language, set_language, tr
from .models import BackupRecord, Diagnostic, Game, Profile
from .optimizer import GameOptimizer, OptimizationCancelled, OptimizationPlan, OptimizationResult
from .performance_ui import PerformancePanel
from .pc_optimizer_ui import PCOptimizerPanel
from .reports import export_support_package
from .runner_ui import RunnerPanel
from .steam import SteamLibrary
from .storage import ProfileStore, SettingsStore, config_dir, data_dir
from .system import DiagnosticsService, SystemInfo, collect_system_info
from .themes import THEMES, theme_css
from .updates_ui import UpdateNotifier
from .widgets import (
    backdrop_picture, box, button, clear, game_dropdown, heading, icon,
    label, margins, scaled_picture,
)


ASSETS = Path(__file__).parent / "assets"


class PhantomWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title="Proton Phantom")
        self.set_default_size(1360, 850)
        self.set_size_request(1024, 700)
        self.settings = SettingsStore()
        language = self.settings.get("language")
        set_language(language if language in {"pt_BR", "en_US"} else "pt_BR")
        configured_root = self.settings.get("steam_root")
        self.library = SteamLibrary(Path(configured_root) if configured_root else None)
        self.theme_provider = Gtk.CssProvider()
        self.theme_provider.load_from_data(theme_css(self.settings.get("theme")).encode("utf-8"))
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(display, self.theme_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self.store = ProfileStore()
        self.backups = BackupManager(steam_root=self.library.root)
        self.community = CommunityService()
        self.frame_generation = FrameGenerationService()
        self.frame_generation_installing = False
        self.optimizer = GameOptimizer(
            self.library,
            self.backups,
            self.store,
            self.community,
            prefer_installed=self.settings.get("prefer_installed"),
        )
        self.optimization_active = False
        self.runner_panel = RunnerPanel(self)
        self.community_results: dict[str, CommunitySummary | None] = {}
        self.community_loading: set[str] = set()
        self.community_attempted: set[str] = set()
        self.system_info: SystemInfo = collect_system_info()
        self.diagnostics_service = DiagnosticsService(self.system_info)
        self.performance_panel = PerformancePanel(self)
        self.pc_optimizer_panel = PCOptimizerPanel(self)
        self.optimizer.monitor = self.performance_panel.monitor
        self.games: list[Game] = []
        self.current_game: Game | None = None
        self.current_diagnostics: list[Diagnostic] = []
        self.diagnostic_game: Game | None = None
        self.current_page = "dashboard"
        self.detail_widgets: dict = {}
        self.backup_widgets: dict = {}
        self._build_shell()
        self._load_library()
        self.update_notifier = UpdateNotifier(self)
        self.update_notifier.schedule()

    def _build_shell(self) -> None:
        self.overlay = Gtk.Overlay()
        self.set_child(self.overlay)
        root = box()
        self.overlay.set_child(root)
        self._build_sidebar(root)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(180)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        root.append(self.stack)
        self.pages: dict[str, Gtk.Box] = {}
        for name in ["dashboard", "library", "detail", "runners", "performance", "pc-optimization", "diagnostics", "backups", "settings"]:
            page = box(True, css="page")
            self.pages[name] = page
            self.stack.add_named(page, name)
        self.toast = label("", "toast", xalign=0.5)
        self.toast.set_halign(Gtk.Align.END)
        self.toast.set_valign(Gtk.Align.START)
        self.toast.set_margin_top(20)
        self.toast.set_margin_end(24)
        self.toast.set_visible(False)
        self.overlay.add_overlay(self.toast)

    def _build_sidebar(self, root: Gtk.Box) -> None:
        sidebar = box(True, css="sidebar")
        sidebar.set_size_request(224, -1)
        root.append(sidebar)
        brand = box(spacing=11)
        margins(brand, 22)
        brand.set_margin_bottom(26)
        logo = Gtk.Image.new_from_file(str(ASSETS / "logo.svg"))
        logo.set_pixel_size(39)
        brand.append(logo)
        names = box(True, 3)
        names.set_valign(Gtk.Align.CENTER)
        names.append(label("PROTON PHANTOM", "brand-name"))
        names.append(label("COMPATIBILITY STUDIO", "brand-subtitle"))
        brand.append(names)
        sidebar.append(brand)
        self.nav_buttons: dict[str, Gtk.Button] = {}
        items = [
            ("dashboard", "Visão geral", "view-grid-symbolic"),
            ("library", "Biblioteca", "applications-games-symbolic"),
            ("runners", "Runners", "applications-engineering-symbolic"),
            ("performance", "Desempenho", "utilities-system-monitor-symbolic"),
            ("pc-optimization", "Otimização", "speedometer-symbolic"),
            ("diagnostics", "Diagnóstico", "system-search-symbolic"),
            ("backups", "Backups", "document-save-symbolic"),
        ]
        for page, text, icon_name in items:
            nav = Gtk.Button()
            nav.add_css_class("nav-button")
            nav_content = box(spacing=12)
            nav_content.append(icon(icon_name, 18))
            nav_content.append(label(text))
            nav.set_child(nav_content)
            nav.connect("clicked", lambda _widget, target=page: self.show_page(target))
            sidebar.append(nav)
            self.nav_buttons[page] = nav
        spacer = box()
        spacer.set_vexpand(True)
        sidebar.append(spacer)
        local = box(True, 7, "sidebar-footer")
        margins(local, 12)
        local.set_margin_top(8)
        status = box(spacing=8)
        dot = label("●", "mint")
        status.append(dot)
        self.steam_status = label("Procurando Steam...", "caption")
        self.steam_status.set_ellipsize(Pango.EllipsizeMode.END)
        status.append(self.steam_status)
        local.append(status)
        local.append(label("Seus dados permanecem neste PC.", "small muted"))
        local.append(label("OPEN SOURCE • MIT", "brand-subtitle"))
        sidebar.append(local)
        settings = Gtk.Button()
        settings.add_css_class("nav-button")
        content = box(spacing=12)
        content.append(icon("emblem-system-symbolic", 18))
        content.append(label("Configurações"))
        settings.set_child(content)
        settings.connect("clicked", lambda *_: self.show_page("settings"))
        sidebar.append(settings)
        self.nav_buttons["settings"] = settings
        version = label(f"PHANTOM CORE  v{__version__}", "brand-subtitle", xalign=0.5)
        version.set_margin_top(8)
        version.set_margin_bottom(18)
        sidebar.append(version)

    def _load_library(self) -> None:
        self.games = self.library.scan()
        if self.library.root:
            self.steam_status.set_text(tr("Steam conectada"))
        else:
            self.steam_status.set_text(tr("Steam não encontrada"))
        if self.games:
            self.current_game = max(self.games, key=lambda game: game.last_updated)
        self.refresh_all()

    def refresh_all(self) -> None:
        self._build_dashboard()
        self._build_library()
        self._build_detail()
        self.runner_panel.build()
        self.performance_panel.build()
        self.pc_optimizer_panel.build()
        self._build_diagnostics()
        self._build_backups()
        self._build_settings()
        self.show_page(self.current_page)

    def show_page(self, name: str) -> None:
        if name == "detail" and not self.current_game:
            name = "library"
        if name == "detail":
            self._build_detail()
        elif name == "runners":
            self.runner_panel.refresh()
        elif name == "performance":
            self.performance_panel.build()
        elif name == "pc-optimization":
            self.pc_optimizer_panel.build()
        elif name == "backups":
            self._build_backups()
        elif name == "diagnostics":
            self._build_diagnostics()
        self.current_page = name
        self.stack.set_visible_child_name(name)
        for key, nav in self.nav_buttons.items():
            nav.remove_css_class("active")
        active_key = "library" if name == "detail" else name
        if active_key in self.nav_buttons:
            self.nav_buttons[active_key].add_css_class("active")

    def _page(self, name: str) -> Gtk.Box:
        page = self.pages[name]
        clear(page)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        content = box(True, 22)
        margins(content, 30)
        content.set_margin_top(26)
        scroll.set_child(content)
        page.append(scroll)
        return content

    def _header_actions(self, content: Gtk.Box, title: str, subtitle: str, action: Gtk.Widget | None = None) -> None:
        row = box(spacing=16)
        texts = heading(title, subtitle)
        texts.set_hexpand(True)
        row.append(texts)
        if action:
            action.set_valign(Gtk.Align.CENTER)
            row.append(action)
        content.append(row)

    def _build_dashboard(self) -> None:
        content = self._page("dashboard")
        scan = button("Atualizar biblioteca", "secondary-button", "view-refresh-symbolic")
        scan.connect("clicked", self._on_scan)
        self._header_actions(content, "Sua biblioteca, sob controle.", "Configure, diagnostique e proteja seus jogos — sem caçar arquivos por aí.", scan)
        if not self.games:
            content.append(self._empty_library())
            return
        featured = self.current_game or self.games[0]
        content.append(self._hero(featured))
        stats = box(spacing=14)
        stats.set_homogeneous(True)
        configured = sum(1 for game in self.games if game.app_id in self.store.profiles)
        backup_list = self.backups.list()
        for value_text, caption, icon_name in [
            (str(len(self.games)), "Jogos detectados", "applications-games-symbolic"),
            (str(configured), "Perfis personalizados", "emblem-system-symbolic"),
            (str(len(backup_list)), "Backups protegidos", "document-save-symbolic"),
        ]:
            card = box(spacing=14, css="stat-card")
            margins(card, 17)
            icon_box = box(css="stat-icon")
            icon_box.set_valign(Gtk.Align.CENTER)
            icon_box.append(icon(icon_name, 20))
            card.append(icon_box)
            texts = box(True, 2)
            texts.append(label(value_text, "stat-value"))
            texts.append(label(caption, "stat-label"))
            card.append(texts)
            stats.append(card)
        content.append(stats)
        recent_heading = box()
        recent_heading.append(label("Continue de onde parou", "section-title"))
        content.append(recent_heading)
        recent = sorted(self.games, key=lambda game: game.last_updated, reverse=True)[:3]
        for game in recent:
            content.append(self._game_row(game))
        library_header = box()
        title = label("Explorar biblioteca", "section-title")
        title.set_hexpand(True)
        library_header.append(title)
        see_all = button("Ver todos", "ghost-button", "go-next-symbolic")
        see_all.connect("clicked", lambda *_: self.show_page("library"))
        library_header.append(see_all)
        content.append(library_header)
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_homogeneous(False)
        flow.set_column_spacing(14)
        flow.set_row_spacing(14)
        flow.set_max_children_per_line(5)
        for game in sorted(self.games, key=lambda item: item.last_updated, reverse=True)[:5]:
            flow.append(self._game_card(game, 230))
        content.append(flow)

    def _empty_library(self) -> Gtk.Box:
        empty = box(True, 13, "empty-state")
        margins(empty, 48)
        image = Gtk.Image.new_from_file(str(ASSETS / "logo.svg"))
        image.set_pixel_size(72)
        empty.append(image)
        empty.append(label("Nenhum jogo encontrado", "section-title", xalign=0.5))
        text = label("Instale um jogo pela Steam ou verifique a pasta da biblioteca nas configurações.", "page-subtitle", xalign=0.5, wrap=True)
        text.set_justify(Gtk.Justification.CENTER)
        empty.append(text)
        retry = button("Procurar novamente", "primary-button", "view-refresh-symbolic")
        retry.set_halign(Gtk.Align.CENTER)
        retry.connect("clicked", self._on_scan)
        empty.append(retry)
        return empty

    def _hero(self, game: Game) -> Gtk.Overlay:
        overlay = Gtk.Overlay()
        overlay.add_css_class("hero")
        overlay.set_size_request(-1, 235)
        if game.hero_path:
            picture = backdrop_picture(game.hero_path)
            overlay.set_child(picture)
        else:
            base = box(css="hero")
            overlay.set_child(base)
        shade = box(css="hero-shade")
        overlay.add_overlay(shade)
        content = box(True, 10)
        content.set_valign(Gtk.Align.END)
        content.set_size_request(490, -1)
        margins(content, 26)
        tag = label("PERFIL EM DESTAQUE", "badge")
        tag.set_halign(Gtk.Align.START)
        content.append(tag)
        title = label(game.name, "hero-title", wrap=True)
        title.set_max_width_chars(29)
        content.append(title)
        profile = self.store.get(game.app_id, game.proton, game.launch_options)
        content.append(label(f"{profile.proton}  •  Perfil {'personalizado' if game.app_id in self.store.profiles else 'automático'}", "hero-description"))
        actions = box(spacing=9)
        actions.set_margin_top(5)
        open_profile = button("Abrir perfil", "primary-button", "emblem-system-symbolic")
        open_profile.connect("clicked", lambda *_: self.open_game(game))
        actions.append(open_profile)
        optimize = button("Jogar recomendado", "secondary-button", "media-playback-start-symbolic")
        optimize.connect("clicked", lambda *_: self._start_optimization(game))
        actions.append(optimize)
        diagnose = button("Diagnosticar", "secondary-button", "system-search-symbolic")
        diagnose.connect("clicked", lambda *_: self.open_diagnostics(game))
        actions.append(diagnose)
        content.append(actions)
        overlay.add_overlay(content)
        return overlay

    def _game_row(self, game: Game) -> Gtk.Button:
        row = Gtk.Button()
        row.add_css_class("list-row")
        content = box(spacing=13)
        content.append(self._cover(game, 132, 74, prefer_hero=True))
        texts = box(True, 4)
        texts.set_hexpand(True)
        texts.set_valign(Gtk.Align.CENTER)
        texts.append(label(game.name, "game-name", ellipsize=Pango.EllipsizeMode.END))
        profile = self.store.get(game.app_id, game.proton, game.launch_options)
        texts.append(label(f"{profile.proton}  •  {format_bytes(game.size_on_disk)}", "caption"))
        content.append(texts)
        configured = game.app_id in self.store.profiles
        status = label("CONFIGURADO" if configured else "PADRÃO", "badge" if configured else "badge badge-neutral")
        status.set_valign(Gtk.Align.CENTER)
        content.append(status)
        content.append(icon("go-next-symbolic"))
        row.set_child(content)
        row.connect("clicked", lambda *_: self.open_game(game))
        return row

    def _cover(self, game: Game, width: int, height: int, prefer_hero: bool = False) -> Gtk.Widget:
        artwork = game.hero_path if prefer_hero and game.hero_path else game.cover_path or game.hero_path
        if artwork:
            frame = box(css="game-cover")
            frame.set_size_request(width, height)
            frame.set_hexpand(False)
            frame.set_vexpand(False)
            frame.set_halign(Gtk.Align.START)
            frame.set_overflow(Gtk.Overflow.HIDDEN)
            picture = scaled_picture(artwork, width, height)
            picture.set_size_request(width, height)
            picture.set_hexpand(False)
            picture.set_vexpand(False)
            picture.set_halign(Gtk.Align.CENTER)
            frame.append(picture)
            return frame
        placeholder = box(css="cover-placeholder")
        placeholder.set_size_request(width, height)
        placeholder.set_hexpand(False)
        placeholder.set_halign(Gtk.Align.START)
        initials = "".join(word[0] for word in game.name.split()[:2]).upper()
        initials_label = label(initials, "cover-initials", xalign=0.5)
        initials_label.set_halign(Gtk.Align.CENTER)
        initials_label.set_valign(Gtk.Align.CENTER)
        placeholder.append(initials_label)
        return placeholder

    def _game_card(self, game: Game, cover_height: int = 260) -> Gtk.Button:
        card = Gtk.Button()
        card.add_css_class("game-card")
        card.set_size_request(200, -1)
        card.set_halign(Gtk.Align.START)
        content = box(True)
        cover = self._cover(game, 200, cover_height)
        cover.set_size_request(200, cover_height)
        content.append(cover)
        texts = box(True, 7)
        margins(texts, 11)
        name = label(game.name, "game-name", ellipsize=Pango.EllipsizeMode.END, max_width_chars=20)
        name.set_tooltip_text(game.name)
        texts.append(name)
        footer = box(spacing=5)
        configured = game.app_id in self.store.profiles
        dot = label("●", "mint" if configured else "muted")
        footer.append(dot)
        footer.append(label("Perfil ativo" if configured else "Perfil padrão", "small muted"))
        texts.append(footer)
        content.append(texts)
        card.set_child(content)
        card.connect("clicked", lambda *_: self.open_game(game))
        return card

    def _build_library(self) -> None:
        content = self._page("library")
        self._header_actions(content, "Biblioteca", f"{len(self.games)} jogos instalados em {len(self.library.library_paths)} bibliotecas Steam.")
        if not self.games:
            content.append(self._empty_library())
            return
        tools = box(spacing=10)
        search = Gtk.SearchEntry()
        search.set_property("placeholder-text", tr("Buscar na sua biblioteca..."))
        search.set_hexpand(True)
        tools.append(search)
        filter_dropdown = Gtk.DropDown.new_from_strings([tr("Todos os jogos"), tr("Com perfil"), tr("Sem perfil")])
        tools.append(filter_dropdown)
        content.append(tools)
        grid = Gtk.FlowBox()
        grid.set_selection_mode(Gtk.SelectionMode.NONE)
        grid.set_homogeneous(False)
        grid.set_column_spacing(15)
        grid.set_row_spacing(18)
        grid.set_max_children_per_line(6)
        grid.set_valign(Gtk.Align.START)
        content.append(grid)

        def update(*_args) -> None:
            child_widget = grid.get_first_child()
            while child_widget:
                next_widget = child_widget.get_next_sibling()
                grid.remove(child_widget)
                child_widget = next_widget
            query = search.get_text().casefold().strip()
            mode = filter_dropdown.get_selected()
            visible = []
            for game in self.games:
                configured = game.app_id in self.store.profiles
                if query and query not in game.name.casefold():
                    continue
                if mode == 1 and not configured or mode == 2 and configured:
                    continue
                visible.append(game)
            for game in visible:
                grid.append(self._game_card(game))
            if not visible:
                empty = label("Nenhum jogo corresponde a esta busca.", "page-subtitle", xalign=0.5)
                empty.set_margin_top(40)
                grid.append(empty)

        search.connect("search-changed", update)
        filter_dropdown.connect("notify::selected", update)
        update()

    def open_game(self, game: Game) -> None:
        self.current_game = game
        self.show_page("detail")

    def _build_detail(self) -> None:
        content = self._page("detail")
        game = self.current_game
        if not game:
            content.append(self._empty_library())
            return
        back = button("Voltar para a biblioteca", "ghost-button", "go-previous-symbolic")
        back.set_halign(Gtk.Align.START)
        back.connect("clicked", lambda *_: self.show_page("library"))
        content.append(back)
        content.append(self._detail_hero(game))
        profile = self.store.get(game.app_id, game.proton, game.launch_options)
        columns = box(spacing=18)
        form = box(True, 18, css="form-card")
        margins(form, 20)
        form.set_hexpand(True)
        columns.append(form)
        form.append(label("Perfil de compatibilidade", "section-title"))
        form.append(label("Ajustes aplicados à Steam ao salvar. Mude uma coisa por vez para comparar resultados.", "caption", wrap=True))
        proton_values = ["Automático"] + self.library.proton_versions
        if profile.proton not in proton_values:
            proton_values.append(profile.proton)
        proton = Gtk.DropDown.new_from_strings([tr(value) for value in proton_values])
        proton.set_selected(proton_values.index(profile.proton))
        form.append(self._field("Versão do Proton", "Use Automático para respeitar a escolha atual da Steam.", proton))
        launch = Gtk.Entry(text=profile.launch_options)
        launch.set_placeholder_text("Ex.: -windowed -novid")
        launch.set_hexpand(True)
        form.append(self._field("Argumentos de inicialização", "O app adiciona %command% quando variáveis forem necessárias.", launch))
        environment = Gtk.Entry(text=profile.environment)
        environment.set_placeholder_text("Ex.: PROTON_LOG=1 DXVK_HUD=fps")
        form.append(self._field("Variáveis de ambiente", "Evite variáveis de fontes desconhecidas, principalmente em jogos on-line.", environment))
        resolutions = ["Nativa", "1280 × 800", "1920 × 1080", "2560 × 1440", "3840 × 2160"]
        resolution = Gtk.DropDown.new_from_strings([tr(value) for value in resolutions])
        resolution.set_selected(resolutions.index(profile.resolution) if profile.resolution in resolutions else 0)
        form.append(self._field("Resolução preferida", "Com Gamescope, a resolução é aplicada ao abrir o jogo. Sem ele, fica apenas como referência.", resolution))
        gpu = self._switch_row("Usar GPU dedicada", "Adiciona variáveis para sistemas com gráficos híbridos.", profile.dedicated_gpu)
        mangohud = self._tool_switch_row(
            "Exibir MangoHud",
            "Sobreposição de desempenho, se o MangoHud estiver instalado." if tool_available("mangohud") else "MangoHud não está instalado neste PC.",
            profile.mangohud,
            "mangohud",
        )
        fsr = self._switch_row("FSR pelo Proton", "Escala jogos em tela cheia com Proton compatível, mesmo sem FSR nativo. Se não funcionar, experimente o FSR externo.", profile.fsr and profile.fsr_backend == "proton")
        fsr_external = self._tool_switch_row(
            "FSR externo pelo Gamescope",
            "Escala o jogo fora dele, sem precisar de suporte nativo. O Gamescope é ativado automaticamente." if tool_available("gamescope") else "Requer Gamescope instalado pela sua distribuição. Sem ele, o FSR externo não é ativado.",
            profile.fsr and profile.fsr_backend == "gamescope",
            "gamescope",
        )
        fsr_resolution_values = ["960 × 540", "1280 × 720", "1280 × 800", "1600 × 900", "1920 × 1080"]
        fsr_resolution = Gtk.DropDown.new_from_strings(fsr_resolution_values)
        fsr_resolution.set_selected(fsr_resolution_values.index(profile.fsr_resolution))
        for row in [gpu, mangohud]:
            form.append(row)
        form.append(label("Desempenho e imagem", "section-title"))
        form.append(label("Ajustes para deixar o jogo mais fluido e aproveitar melhor seu PC.", "caption", wrap=True))
        form.append(fsr)
        form.append(fsr_external)
        form.append(self._field("Resolução interna do FSR externo", "Menor resolução melhora o desempenho e reduz a nitidez. A saída usa a Resolução preferida ou a tela nativa.", fsr_resolution))
        gamemode = self._tool_switch_row(
            "Priorizar o jogo com GameMode",
            "O GameMode ajusta o sistema para dar prioridade ao jogo." if tool_available("gamemoderun") else "GameMode não está instalado neste PC.",
            profile.gamemode,
            "gamemoderun",
        )
        gamescope = self._tool_switch_row(
            "Usar Gamescope",
            "Aplica resolução e limite de FPS em uma janela organizada." if tool_available("gamescope") else "Gamescope não está instalado neste PC.",
            profile.gamescope,
            "gamescope",
        )
        def sync_fsr(*_args) -> None:
            external_active = fsr_external.switch_widget.get_active()
            if external_active:
                fsr.switch_widget.set_active(False)
                gamescope.switch_widget.set_active(True)
            gamescope.switch_widget.set_sensitive(tool_available("gamescope") and not external_active)
            fsr_resolution.set_sensitive(tool_available("gamescope") and external_active)

        fsr.switch_widget.connect("notify::active", lambda *_: fsr_external.switch_widget.set_active(False) if fsr.switch_widget.get_active() else None)
        fsr_external.switch_widget.connect("notify::active", sync_fsr)
        sync_fsr()
        form.append(gamemode)
        form.append(gamescope)
        fps_values = [0, 30, 40, 45, 60, 90, 120, 144]
        fps_limit = Gtk.DropDown.new_from_strings([tr("Sem limite")] + [f"{value} FPS" for value in fps_values[1:]])
        fps_limit.set_selected(fps_values.index(profile.fps_limit) if profile.fps_limit in fps_values else 0)
        form.append(self._field("Limite de FPS", "Funciona no DXVK/VKD3D. Com Gamescope, o limite é aplicado por ele.", fps_limit))
        monitor = self._switch_row(
            "Analisar desempenho durante o jogo",
            "Coleta métricas locais e gera um resumo ao fechar. Com MangoHud, também registra FPS. Nada é enviado para servidores.",
            profile.monitor_performance,
        )
        form.append(monitor)
        experimental = label("FRAME GENERATION • EXPERIMENTAL", "badge")
        experimental.set_halign(Gtk.Align.START)
        form.append(experimental)
        frame_generation = self._switch_row(
            "Gerar quadros adicionais",
            "Usa Vulkan para criar quadros extras, mesmo sem DLSS ou FSR nativo.",
            profile.frame_generation,
        )
        if self.frame_generation.is_blocked(game):
            frame_generation.switch_widget.set_active(False)
            frame_generation.switch_widget.set_sensitive(False)
            frame_generation.set_tooltip_text(tr("Frame generation está desativado neste jogo por segurança."))
        form.append(frame_generation)
        frame_generation_mode = Gtk.DropDown.new_from_strings([tr("Leve — mais desempenho"), tr("Qualidade — melhor imagem")])
        frame_generation_mode.set_selected(0 if profile.frame_generation_performance else 1)
        form.append(self._field("Modo do frame generation", "O modo leve usa menos recursos; o modo Qualidade preserva mais detalhes.", frame_generation_mode))
        frame_generation_multiplier_values = [2, 3, 4]
        frame_generation_multiplier = Gtk.DropDown.new_from_strings([tr("2× — recomendado"), "3×", "4×"])
        frame_generation_multiplier.set_selected(frame_generation_multiplier_values.index(profile.frame_generation_multiplier))
        form.append(self._field("Multiplicador de quadros", "Comece com 2×. Mais quadros gerados também aumentam a latência.", frame_generation_multiplier))
        form.append(label("Somente para jogos solo. Não use com anti-cheat ou recursos on-line: a camada Vulkan pode causar instabilidade ou banimento.", "field-help status-warning", wrap=True))
        component_status = "Componente lsfg-vk 1.0.0 pronto para usar." if self.frame_generation.installed else "O lsfg-vk 1.0.0 (MIT) será baixado e verificado somente depois da sua autorização."
        form.append(label(component_status, "caption", wrap=True))
        credits = button("Sobre o lsfg-vk e sua licença", "ghost-button", "external-link-symbolic")
        credits.set_halign(Gtk.Align.START)
        credits.connect("clicked", lambda *_: Gio.AppInfo.launch_default_for_uri(LSFG_SOURCE_URL, None))
        form.append(credits)
        save = button("Salvar e aplicar perfil", "primary-button", "document-save-symbolic")
        save.set_halign(Gtk.Align.START)
        save.connect("clicked", self._save_profile)
        form.append(save)
        self.detail_widgets = {
            "proton": proton, "proton_values": proton_values, "launch": launch,
            "environment": environment, "resolution": resolution, "resolutions": resolutions,
            "gpu": gpu, "mangohud": mangohud, "fsr": fsr,
            "fsr_external": fsr_external, "fsr_resolution": fsr_resolution,
            "fsr_resolution_values": fsr_resolution_values,
            "gamemode": gamemode, "gamescope": gamescope,
            "monitor": monitor,
            "fps_limit": fps_limit, "fps_values": fps_values,
            "frame_generation": frame_generation,
            "frame_generation_mode": frame_generation_mode,
            "frame_generation_multiplier": frame_generation_multiplier,
            "frame_generation_multiplier_values": frame_generation_multiplier_values,
        }
        side = box(True, 16)
        side.set_size_request(300, -1)
        columns.append(side)
        side.append(self._community_card(game))
        side.append(self._health_card(game, profile))
        side.append(self._quick_actions(game))
        content.append(columns)

    def _detail_hero(self, game: Game) -> Gtk.Overlay:
        overlay = Gtk.Overlay()
        overlay.add_css_class("hero")
        overlay.set_size_request(-1, 165)
        if game.hero_path:
            picture = backdrop_picture(game.hero_path)
            overlay.set_child(picture)
        else:
            overlay.set_child(box(css="hero"))
        overlay.add_overlay(box(css="hero-shade"))
        content = box(spacing=18)
        content.set_valign(Gtk.Align.END)
        margins(content, 22)
        content.append(self._cover(game, 78, 105))
        texts = box(True, 7)
        texts.set_valign(Gtk.Align.CENTER)
        texts.append(label(game.name, "hero-title", ellipsize=Pango.EllipsizeMode.END))
        texts.append(label(f"Steam AppID {game.app_id}  •  {format_bytes(game.size_on_disk)}", "hero-description"))
        content.append(texts)
        overlay.add_overlay(content)
        return overlay

    def _field(self, title: str, help_text: str, widget: Gtk.Widget) -> Gtk.Box:
        field = box(True, 7)
        field.append(label(title, "field-label"))
        field.append(widget)
        field.append(label(help_text, "field-help", wrap=True))
        return field

    def _switch_row(self, title: str, description: str, active: bool) -> Gtk.Box:
        row = box(spacing=15)
        row.set_margin_top(3)
        texts = box(True, 3)
        texts.set_hexpand(True)
        texts.append(label(title, "field-label"))
        texts.append(label(description, "field-help", wrap=True))
        row.append(texts)
        switch = Gtk.Switch(active=active)
        switch.set_valign(Gtk.Align.CENTER)
        row.append(switch)
        row.switch_widget = switch
        return row

    def _tool_switch_row(self, title: str, description: str, active: bool, command: str) -> Gtk.Box:
        row = self._switch_row(title, description, active)
        if not tool_available(command):
            row.switch_widget.set_active(False)
            row.switch_widget.set_sensitive(False)
            row.set_tooltip_text(tr(f"{command} não está instalado neste PC."))
        return row

    def _community_card(self, game: Game) -> Gtk.Box:
        card = box(True, 11, css="card")
        margins(card, 18)
        header = box(spacing=8)
        title = label("Comunidade ProtonDB", "field-label")
        title.set_hexpand(True)
        header.append(title)
        card.append(header)
        if not self.settings.get("community_enabled"):
            card.append(label("Consulta online desativada. Ative para ver a classificação enviada por outros usuários.", "caption", wrap=True))
            enable = button("Ativar consulta", "secondary-button", "network-server-symbolic")
            enable.connect("clicked", lambda *_: self._set_community_enabled(True))
            card.append(enable)
            return card
        if game.app_id not in self.community_results:
            self.community_results[game.app_id] = self.community.cached(game.app_id)
        summary = self.community_results[game.app_id]
        if summary:
            badge = label(summary.tier_label.upper(), "badge")
            badge.set_halign(Gtk.Align.START)
            card.append(badge)
            card.append(label(f"{summary.total} relatórios  •  Confiança {summary.confidence}", "caption", wrap=True))
            card.append(label("A experiência pode variar conforme driver, Proton e atualizações do jogo.", "field-help", wrap=True))
            source = button("Ver relatórios", "ghost-button", "external-link-symbolic")
            source.set_halign(Gtk.Align.START)
            source.connect("clicked", lambda *_: Gio.AppInfo.launch_default_for_uri(summary.source_url, None))
            card.append(source)
        elif game.app_id in self.community_loading:
            card.append(label("Consultando a ProtonDB...", "caption"))
        else:
            card.append(label("Ainda não há uma classificação disponível para este jogo.", "caption", wrap=True))
            retry = button("Consultar novamente", "secondary-button", "view-refresh-symbolic")
            retry.connect("clicked", lambda *_: self._load_community(game))
            card.append(retry)
        if summary is None and game.app_id not in self.community_loading and game.app_id not in self.community_attempted:
            self._load_community(game)
        return card

    def _load_community(self, game: Game) -> None:
        if game.app_id in self.community_loading or not self.settings.get("community_enabled"):
            return
        self.community_loading.add(game.app_id)
        self.community_attempted.add(game.app_id)

        def work() -> None:
            try:
                result = self.community.get(game.app_id, allow_network=True)
                GLib.idle_add(self._community_loaded, game.app_id, result, None)
            except (RuntimeError, OSError, ValueError) as error:
                GLib.idle_add(self._community_loaded, game.app_id, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _community_loaded(self, app_id: str, result: CommunitySummary | None, error: str | None) -> bool:
        self.community_loading.discard(app_id)
        self.community_results[app_id] = result
        if self.current_game and self.current_game.app_id == app_id and self.current_page == "detail":
            self._build_detail()
        if error:
            self.notify(error)
        return False

    def _set_community_enabled(self, enabled: bool) -> None:
        self.settings.set("community_enabled", enabled)
        if enabled and self.current_game:
            self.community_results.pop(self.current_game.app_id, None)
            self.community_attempted.discard(self.current_game.app_id)
        if self.current_page == "detail":
            self._build_detail()
        if self.current_page == "settings":
            self._build_settings()

    def _health_card(self, game: Game, profile: Profile) -> Gtk.Box:
        card = box(True, 13, css="card")
        margins(card, 18)
        card.append(label("Saúde do jogo", "section-title"))
        checks = self.diagnostics_service.run(game, profile)
        for item in checks[:4]:
            row = box(spacing=9)
            row.append(label("●", f"status-{item.status}"))
            text = label(item.title, "caption", ellipsize=Pango.EllipsizeMode.END)
            text.set_hexpand(True)
            row.append(text)
            card.append(row)
        diagnose = button("Ver diagnóstico completo", "secondary-button")
        diagnose.connect("clicked", lambda *_: self.open_diagnostics(game))
        card.append(diagnose)
        return card

    def _quick_actions(self, game: Game) -> Gtk.Box:
        card = box(True, 11, css="card")
        margins(card, 18)
        card.append(label("Ações rápidas", "section-title"))
        backup = button("Criar backup", "secondary-button", "document-save-symbolic")
        backup.connect("clicked", lambda *_: self.open_backup(game))
        card.append(backup)
        report = button("Relatório de suporte", "secondary-button", "document-send-symbolic")
        report.connect("clicked", lambda *_: self.open_diagnostics(game, export=True))
        card.append(report)
        play = button("Recomendar e jogar", "primary-button", "media-playback-start-symbolic")
        play.connect("clicked", lambda *_: self._start_optimization(game))
        card.append(play)
        return card

    def _start_optimization(self, game: Game) -> None:
        if self.runner_panel.busy:
            self.notify("Termine a operação atual antes de iniciar outra.")
            return
        if self.optimization_active:
            self.notify("Já existe uma preparação em andamento.")
            return
        self.optimization_active = True
        self.notify(f"Pesquisando a melhor estratégia para {game.name}...")

        def work() -> None:
            try:
                plan = self.optimizer.prepare(game)
                GLib.idle_add(self._optimization_authorization, plan, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._optimization_authorization, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _optimization_authorization(self, plan: OptimizationPlan | None, error: str | None) -> bool:
        if error or not plan:
            self.optimization_active = False
            self.notify(error or "Não foi possível preparar o jogo.")
            return False
        recommendation = plan.recommendation
        details = [tr(recommendation.reason)]
        if recommendation.needs_install:
            details.append(f"O {recommendation.version} será baixado e instalado pela Steam.")
        elif recommendation.version != "Automático":
            details.append(f"O {recommendation.version} já está instalado.")
        details.extend([
            "Um backup do prefixo, Steam Cloud e controles será criado antes da alteração.",
            "A Steam será fechada e reaberta. Feche o jogo e outros jogos antes de continuar.",
            "Depois da confirmação, o perfil será aplicado e o jogo será iniciado.",
        ])
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=tr(f"{recommendation.version} para {plan.game.name}"),
            secondary_text="\n\n".join(tr(item) for item in details),
        )
        dialog.add_button(tr("Cancelar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Autorizar e iniciar"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                self._execute_optimization(plan)
            else:
                self.optimization_active = False

        dialog.connect("response", chosen)
        dialog.show()
        return False

    def _execute_optimization(self, plan: OptimizationPlan) -> None:
        self.optimization_cancel = threading.Event()
        self.optimization_progress_window = Gtk.Window(title=tr(f"Preparando {plan.game.name}"))
        self.optimization_progress_window.set_transient_for(self)
        self.optimization_progress_window.set_modal(True)
        self.optimization_progress_window.set_deletable(False)
        self.optimization_progress_window.set_default_size(480, 210)
        content = box(True, 14, "dialog-card")
        margins(content, 22)
        self.optimization_step = label("Preparando operação", "section-title")
        content.append(self.optimization_step)
        self.optimization_detail = label("Aguarde...", "caption", wrap=True)
        content.append(self.optimization_detail)
        spinner = Gtk.Spinner()
        spinner.start()
        content.append(spinner)
        cancel = button("Cancelar após a etapa atual", "secondary-button", "process-stop-symbolic")
        cancel.connect("clicked", self._cancel_optimization)
        content.append(cancel)
        self.optimization_progress_window.set_child(content)
        self.optimization_progress_window.present()

        def work() -> None:
            try:
                result = self.optimizer.execute(plan, self._optimization_progress, self.optimization_cancel)
                GLib.idle_add(self._optimization_finished, result, None)
            except OptimizationCancelled as error:
                GLib.idle_add(self._optimization_finished, None, str(error))
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._optimization_finished, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _optimization_progress(self, step: str, detail: str) -> None:
        GLib.idle_add(self._update_optimization_progress, step, detail)

    def _update_optimization_progress(self, step: str, detail: str) -> bool:
        titles = {
            "backup": "1 de 4 • Protegendo seus dados",
            "install": "2 de 4 • Instalando o Proton",
            "steam": "3 de 4 • Preparando a Steam",
            "profile": "Aplicando o perfil recomendado",
            "launch": "4 de 4 • Iniciando o jogo",
        }
        self.optimization_step.set_text(tr(titles.get(step, "Preparando o jogo")))
        self.optimization_detail.set_text(tr(detail))
        return False

    def _cancel_optimization(self, widget: Gtk.Button) -> None:
        self.optimization_cancel.set()
        widget.set_sensitive(False)
        self.optimization_detail.set_text(tr("Cancelando após a etapa atual. Não feche o aplicativo."))

    def _optimization_finished(self, result: OptimizationResult | None, error: str | None) -> bool:
        if self.optimization_progress_window:
            self.optimization_progress_window.destroy()
            self.optimization_progress_window = None
        self.optimization_active = False
        self._build_dashboard()
        self._build_library()
        self._build_detail()
        if error:
            self.notify(error)
        elif result:
            backup = " Backup criado." if result.backup else ""
            self.notify(f"{result.plan.game.name} iniciado com {result.plan.recommendation.version}.{backup}")
            if (
                self.settings.get("monitor_enabled")
                and result.plan.profile.monitor_performance
                and not self.performance_panel.monitor.active_game
            ):
                self.performance_panel.start_monitor(result.plan.game)
        return False

    def _save_profile(self, _widget: Gtk.Button) -> None:
        game = self.current_game
        if not game:
            return
        widgets = self.detail_widgets
        current = self.store.get(game.app_id, game.proton, game.launch_options)
        profile = Profile(
            app_id=game.app_id,
            proton=widgets["proton_values"][widgets["proton"].get_selected()],
            launch_options=widgets["launch"].get_text(),
            environment=widgets["environment"].get_text(),
            resolution=widgets["resolutions"][widgets["resolution"].get_selected()],
            dedicated_gpu=widgets["gpu"].switch_widget.get_active(),
            mangohud=widgets["mangohud"].switch_widget.get_active(),
            monitor_performance=widgets["monitor"].switch_widget.get_active(),
            fsr=widgets["fsr"].switch_widget.get_active() or widgets["fsr_external"].switch_widget.get_active(),
            fsr_backend="gamescope" if widgets["fsr_external"].switch_widget.get_active() else "proton",
            fsr_resolution=widgets["fsr_resolution_values"][widgets["fsr_resolution"].get_selected()],
            gamemode=widgets["gamemode"].switch_widget.get_active(),
            gamescope=widgets["gamescope"].switch_widget.get_active(),
            fps_limit=widgets["fps_values"][widgets["fps_limit"].get_selected()],
            frame_generation=widgets["frame_generation"].switch_widget.get_active(),
            frame_generation_multiplier=widgets["frame_generation_multiplier_values"][widgets["frame_generation_multiplier"].get_selected()],
            frame_generation_performance=widgets["frame_generation_mode"].get_selected() == 0,
            frame_generation_acknowledged=current.frame_generation_acknowledged,
        )
        if profile.frame_generation and self.frame_generation.is_blocked(game):
            self.notify("Frame generation está desativado neste jogo por segurança.")
            return
        if profile.frame_generation and not profile.frame_generation_acknowledged:
            self._confirm_frame_generation(game, profile)
            return
        self._prepare_profile_save(game, profile)

    def _confirm_frame_generation(self, game: Game, profile: Profile) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            text=tr("Antes de ativar o frame generation"),
            secondary_text=tr(
                f"Confirme que {game.name} é um jogo solo e não usa anti-cheat. "
                "Não ative em jogos on-line: a camada Vulkan pode causar instabilidade ou banimento.\n\n"
                "O lsfg-vk 1.0.0 será baixado do projeto oficial, verificado e ativado somente neste jogo. "
                "O recurso é experimental e pode não funcionar com todos os jogos Vulkan 64-bit."
            ),
        )
        dialog.add_button(tr("Voltar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Entendo e quero continuar"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                profile.frame_generation_acknowledged = True
                self._prepare_profile_save(game, profile)

        dialog.connect("response", chosen)
        dialog.show()

    def _prepare_profile_save(self, game: Game, profile: Profile) -> None:
        if profile.frame_generation and not self.frame_generation.installed:
            if self.frame_generation_installing:
                self.notify("O download do frame generation já está em andamento.")
                return
            self.frame_generation_installing = True
            self.notify("Baixando e verificando o frame generation...")

            def work() -> None:
                try:
                    self.frame_generation.install()
                    GLib.idle_add(self._frame_generation_ready, game, profile, None)
                except (OSError, RuntimeError, ValueError) as error:
                    GLib.idle_add(self._frame_generation_ready, game, profile, str(error))

            threading.Thread(target=work, daemon=True).start()
            return
        self._backup_and_apply_profile(game, profile)

    def _frame_generation_ready(self, game: Game, profile: Profile, error: str | None) -> bool:
        self.frame_generation_installing = False
        if error:
            self.notify(f"Frame generation não ativado: {error}")
            if self.current_page == "detail":
                self._build_detail()
        else:
            self._backup_and_apply_profile(game, profile)
        return False

    def _backup_and_apply_profile(self, game: Game, profile: Profile) -> None:
        current = self.store.get(game.app_id, game.proton, game.launch_options)
        changed_proton = profile.proton != game.proton
        changed_frame_generation = profile.frame_generation != current.frame_generation
        has_data = game.prefix_path.is_dir() or bool(self.backups.external_paths(game))
        if self.settings.get("auto_backup") and (changed_proton or changed_frame_generation) and has_data:
            self.notify("Criando um backup de segurança antes de alterar o perfil...")

            def work() -> None:
                try:
                    record = self.backups.create(game, current, True, False, True)
                    GLib.idle_add(self._profile_backup_ready, game, profile, record, None)
                except (OSError, RuntimeError) as error:
                    GLib.idle_add(self._profile_backup_ready, game, profile, None, str(error))

            threading.Thread(target=work, daemon=True).start()
            return
        self._apply_profile(game, profile)

    def _profile_backup_ready(
        self,
        game: Game,
        profile: Profile,
        record: BackupRecord | None,
        error: str | None,
    ) -> bool:
        if error:
            self.notify(f"Perfil não aplicado porque o backup falhou: {error}")
            if self.current_page == "detail":
                self._build_detail()
        else:
            self._apply_profile(game, profile, backed_up=record is not None)
        return False

    def _apply_profile(self, game: Game, profile: Profile, backed_up: bool = False) -> None:
        try:
            if profile.frame_generation and (self.frame_generation.is_blocked(game) or not self.frame_generation.installed):
                raise RuntimeError("O componente de frame generation não está disponível para este jogo.")
            self.library.apply_profile(profile)
            self.store.save(profile)
            game.proton = profile.proton
            game.launch_options = profile.effective_launch_options()
            message = "Backup criado e perfil aplicado." if backed_up else "Perfil salvo."
            self.notify(f"{message} Reinicie a Steam se ela estiver aberta.")
            self._build_dashboard()
            self._build_library()
            self._build_detail()
        except (OSError, RuntimeError) as error:
            self.notify(f"Não foi possível aplicar: {error}")
            if self.current_page == "detail":
                self._build_detail()

    def open_diagnostics(self, game: Game, export: bool = False) -> None:
        self.diagnostic_game = game
        self.current_diagnostics = []
        self.show_page("diagnostics")
        if export:
            self._run_diagnostics()
            self._export_report()

    def _build_diagnostics(self) -> None:
        content = self._page("diagnostics")
        game = self.diagnostic_game or self.current_game or (self.games[0] if self.games else None)
        self.diagnostic_game = game
        export = button("Exportar pacote de suporte", "secondary-button", "document-send-symbolic")
        export.connect("clicked", lambda *_: self._export_report())
        self._header_actions(content, "Diagnóstico guiado", "Entenda o que está acontecendo sem decifrar logs ou comandos.", export)
        if not game:
            content.append(self._empty_library())
            return
        selection = box(spacing=10, css="card")
        margins(selection, 15)
        selection.append(label("Jogo", "field-label"))
        dropdown, games = game_dropdown(self.games, game.app_id)
        selection.append(dropdown)
        run = button("Analisar agora", "primary-button", "system-search-symbolic")
        selection.append(run)
        content.append(selection)
        results = box(True, 12)
        content.append(results)

        def render_checks() -> None:
            clear(results)
            if not self.current_diagnostics:
                empty = box(True, 9, "empty-state")
                margins(empty, 28)
                empty.append(label("Pronto para investigar", "section-title", xalign=0.5))
                empty.append(label("A análise verifica instalação, Vulkan, prefixo, shaders, disco e configuração. Nenhum arquivo é alterado.", "caption", xalign=0.5, wrap=True))
                results.append(empty)
                return
            counts = {status: sum(item.status == status for item in self.current_diagnostics) for status in ["ok", "warning", "error", "neutral"]}
            summary = box(spacing=12)
            summary.set_homogeneous(True)
            for status, title in [("ok", "Tudo certo"), ("warning", "Atenção"), ("error", "Problemas")]:
                card = box(spacing=10, css="stat-card")
                margins(card, 13)
                card.append(label(str(counts[status]), f"stat-value status-{status}"))
                card.append(label(title, "stat-label"))
                summary.append(card)
            results.append(summary)
            for item in self.current_diagnostics:
                results.append(self._diagnostic_card(item))
            note = label("O diagnóstico identifica sinais comuns, mas não substitui a análise de um problema específico do jogo.", "caption", wrap=True)
            results.append(note)

        def run_analysis(*_args) -> None:
            index = dropdown.get_selected()
            if index >= len(games):
                return
            self.diagnostic_game = games[index]
            self._run_diagnostics()
            render_checks()

        run.connect("clicked", run_analysis)
        dropdown.connect("notify::selected", lambda *_: self._clear_diagnostic_results(results))
        self._diagnostics_render = render_checks
        self._run_diagnostics()
        render_checks()

    def _clear_diagnostic_results(self, results: Gtk.Box) -> None:
        self.current_diagnostics = []
        clear(results)
        message = label("Clique em “Analisar agora” para verificar este jogo.", "page-subtitle", xalign=0.5)
        message.set_margin_top(35)
        results.append(message)

    def _run_diagnostics(self) -> None:
        game = self.diagnostic_game
        if not game:
            return
        profile = self.store.get(game.app_id, game.proton, game.launch_options)
        self.current_diagnostics = self.diagnostics_service.run(game, profile)

    def _diagnostic_card(self, item: Diagnostic) -> Gtk.Box:
        card = box(spacing=14, css="diagnostic-card")
        margins(card, 16)
        icon_name = {
            "ok": "object-select-symbolic", "warning": "dialog-warning-symbolic",
            "error": "dialog-error-symbolic", "neutral": "dialog-information-symbolic",
        }[item.status]
        icon_container = box(css=f"diagnostic-icon status-{item.status}")
        icon_container.set_valign(Gtk.Align.START)
        icon_container.append(icon(icon_name, 21))
        card.append(icon_container)
        texts = box(True, 5)
        texts.set_hexpand(True)
        title_row = box(spacing=8)
        title_row.append(label(item.title, "field-label"))
        title_row.append(label(item.summary, "caption", wrap=True))
        texts.append(title_row)
        if item.detail:
            detail = label(item.detail, "small muted", wrap=True)
            detail.set_selectable(True)
            texts.append(detail)
        if item.action and item.status != "ok":
            action = label(item.action, "small status-warning", wrap=True)
            texts.append(action)
        card.append(texts)
        return card

    def _export_report(self) -> None:
        game = self.diagnostic_game or self.current_game
        if not game:
            self.notify("Selecione um jogo antes de exportar.")
            return
        if not self.current_diagnostics:
            self._run_diagnostics()
        dialog = Gtk.FileChooserNative(
            title=tr("Exportar pacote de suporte"),
            transient_for=self,
            action=Gtk.FileChooserAction.SAVE,
            accept_label=tr("Exportar"),
            cancel_label=tr("Cancelar"),
        )
        safe_name = "".join(char if char.isalnum() else "-" for char in game.name).strip("-")
        dialog.set_current_name(f"phantom-{safe_name}-{game.app_id}.zip")

        def finished(source: Gtk.FileChooserNative, response: int) -> None:
            try:
                if response != Gtk.ResponseType.ACCEPT:
                    return
                file = source.get_file()
                if not file or not file.get_path():
                    return
                profile = self.store.get(game.app_id, game.proton, game.launch_options)
                export_support_package(
                    Path(file.get_path()), game, profile, self.current_diagnostics,
                    self.system_info, self.library.proton_versions, self.library.root,
                )
                self.notify("Pacote exportado. Revise os logs antes de compartilhar.")
            except (GLib.Error, OSError, RuntimeError) as error:
                self.notify(f"Falha ao exportar: {error}")
            finally:
                source.destroy()

        dialog.connect("response", finished)
        dialog.show()

    def open_backup(self, game: Game) -> None:
        self.current_game = game
        self.show_page("backups")

    def _build_backups(self) -> None:
        content = self._page("backups")
        self._header_actions(content, "Backups e restauração", "Proteja prefixos, saves e shaders antes de experimentar outra versão do Proton.")
        if not self.games:
            content.append(self._empty_library())
            return
        game = self.current_game or self.games[0]
        creator = box(True, 13, css="form-card")
        margins(creator, 17)
        creator.append(label("Novo backup", "section-title"))
        selection = box(spacing=11)
        dropdown, games = game_dropdown(self.games, game.app_id)
        selection.append(dropdown)
        prefix = Gtk.CheckButton(label="Prefixo e saves", active=True)
        shaders = Gtk.CheckButton(label="Cache de shaders")
        external = Gtk.CheckButton(label="Steam Cloud e controles", active=True)
        create = button("Criar backup", "primary-button", "document-save-symbolic")
        selection.append(create)
        creator.append(selection)
        options = box(spacing=16)
        options.append(prefix)
        options.append(external)
        options.append(shaders)
        creator.append(options)
        creator.append(label("Inclui dados de Steam Cloud e Steam Input encontrados em userdata. Saves fora da Steam ainda exigem mapeamento por jogo.", "field-help", wrap=True))
        content.append(creator)
        self.backup_widgets = {"dropdown": dropdown, "games": games, "prefix": prefix, "shaders": shaders, "external": external, "create": create}
        create.connect("clicked", self._create_backup)
        records = self.backups.list()
        heading_row = box()
        title = label("Backups disponíveis", "section-title")
        title.set_hexpand(True)
        heading_row.append(title)
        heading_row.append(label(f"{len(records)} itens", "caption"))
        content.append(heading_row)
        if not records:
            empty = box(True, 8, "empty-state")
            margins(empty, 30)
            empty.append(label("Nenhum backup ainda", "section-title", xalign=0.5))
            empty.append(label("Crie seu primeiro backup antes de trocar o Proton ou reinstalar um jogo.", "caption", xalign=0.5))
            content.append(empty)
            return
        for record in records:
            content.append(self._backup_row(record))

    def _backup_row(self, record: BackupRecord) -> Gtk.Box:
        card = box(spacing=14, css="backup-card")
        margins(card, 15)
        icon_container = box(css="stat-icon")
        icon_container.set_valign(Gtk.Align.CENTER)
        icon_container.append(icon("document-save-symbolic", 20))
        card.append(icon_container)
        texts = box(True, 5)
        texts.set_hexpand(True)
        texts.append(label(record.game_name, "field-label"))
        try:
            date_format = "%d/%m/%Y às %H:%M" if current_language() == "pt_BR" else "%m/%d/%Y at %H:%M"
            created = datetime.fromisoformat(record.created_at).strftime(date_format)
        except ValueError:
            created = record.created_at
        contents = []
        if record.includes_prefix:
            contents.append(tr("prefixo"))
        if record.includes_shaders:
            contents.append(tr("shaders"))
        if record.includes_external:
            contents.append(tr("Cloud/controles"))
        texts.append(label(f"{created}  •  {format_bytes(record.size_bytes)}  •  {', '.join(contents) or tr('somente perfil')}", "caption"))
        card.append(texts)
        restore = button("Restaurar", "secondary-button", "document-revert-symbolic")
        restore.connect("clicked", lambda *_: self._confirm_restore(record))
        card.append(restore)
        return card

    def _create_backup(self, widget: Gtk.Button) -> None:
        data = self.backup_widgets
        index = data["dropdown"].get_selected()
        if index >= len(data["games"]):
            return
        game = data["games"][index]
        if not any(data[key].get_active() for key in ["prefix", "shaders", "external"]):
            self.notify("Selecione ao menos um tipo de dado.")
            return
        widget.set_sensitive(False)
        widget.set_tooltip_text("Copiando arquivos...")
        self.notify("Backup iniciado. Você pode continuar usando o app.")
        profile = self.store.get(game.app_id, game.proton, game.launch_options)
        prefix = data["prefix"].get_active()
        shaders = data["shaders"].get_active()
        external = data["external"].get_active()

        def work() -> None:
            try:
                record = self.backups.create(game, profile, prefix, shaders, external)
                GLib.idle_add(self._backup_created, record, None)
            except (OSError, RuntimeError) as error:
                GLib.idle_add(self._backup_created, None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _backup_created(self, record: BackupRecord | None, error: str | None) -> bool:
        if self.backup_widgets.get("create"):
            self.backup_widgets["create"].set_sensitive(True)
        if error:
            self.notify(f"Backup não concluído: {error}")
        else:
            self.notify(f"Backup de {record.game_name} concluído ({format_bytes(record.size_bytes)}).")
            if self.current_page == "backups":
                self._build_backups()
            self._build_dashboard()
        return False

    def _confirm_restore(self, record: BackupRecord) -> None:
        game = self.library.get_game(record.app_id)
        if not game:
            self.notify("O jogo deste backup não está mais instalado.")
            return
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            text=tr(f"Restaurar {record.game_name}?"),
            secondary_text=tr("Um backup de segurança do estado atual será criado antes da restauração. Feche o jogo e a Steam para evitar conflitos."),
        )
        dialog.add_button(tr("Cancelar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Restaurar"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def chosen(source: Gtk.MessageDialog, response: int) -> None:
            source.destroy()
            if response != Gtk.ResponseType.ACCEPT:
                return
            self.notify("Restauração iniciada. Mantenha o jogo e a Steam fechados.")
            profile = self.store.get(game.app_id, game.proton, game.launch_options)

            def work() -> None:
                try:
                    self.backups.restore(record, game, profile)
                    GLib.idle_add(self._restore_finished, None)
                except (OSError, RuntimeError, ValueError) as error:
                    GLib.idle_add(self._restore_finished, str(error))

            threading.Thread(target=work, daemon=True).start()

        dialog.connect("response", chosen)
        dialog.show()

    def _restore_finished(self, error: str | None) -> bool:
        if error:
            self.notify(f"Não foi possível restaurar: {error}")
        else:
            self.notify("Backup restaurado. Um ponto de segurança também foi criado.")
            if self.current_page == "backups":
                self._build_backups()
            self._build_dashboard()
        return False

    def _build_settings(self) -> None:
        content = self._page("settings")
        self._header_actions(content, "Configurações", "Aparência, pastas locais, privacidade e informações do Proton Phantom.")
        appearance = box(True, 13, css="form-card")
        margins(appearance, 19)
        appearance.append(label("Aparência", "section-title"))
        language_ids = ["pt_BR", "en_US"]
        language_dropdown = Gtk.DropDown.new_from_strings(["Português (Brasil)", "English"])
        language_dropdown.set_selected(language_ids.index(current_language()))
        appearance.append(self._field("Idioma do aplicativo", "Escolha Português ou English. A mudança é imediata.", language_dropdown))
        language_dropdown.connect("notify::selected", lambda *_: self._change_language(language_ids[language_dropdown.get_selected()]))
        theme_ids = list(THEMES)
        theme_dropdown = Gtk.DropDown.new_from_strings(list(THEMES.values()))
        current_theme = self.settings.get("theme")
        theme_dropdown.set_selected(theme_ids.index(current_theme) if current_theme in theme_ids else 0)
        appearance.append(self._field("Tema da interface", "Paletas originais incluídas no aplicativo. A mudança é imediata.", theme_dropdown))
        theme_dropdown.connect("notify::selected", lambda *_: self._change_theme(theme_ids[theme_dropdown.get_selected()]))
        content.append(appearance)
        steam_card = box(True, 13, css="form-card")
        margins(steam_card, 19)
        steam_card.append(label("Instalação da Steam", "section-title"))
        steam_row = box(spacing=12)
        steam_path = label(str(self.library.root) if self.library.root else "Steam não encontrada", "caption", wrap=True)
        steam_path.set_hexpand(True)
        steam_path.set_valign(Gtk.Align.CENTER)
        steam_row.append(steam_path)
        choose = button("Alterar pasta", "secondary-button", "folder-open-symbolic")
        choose.connect("clicked", self._choose_steam_root)
        steam_row.append(choose)
        steam_card.append(steam_row)
        steam_card.append(label("Use uma pasta que contenha steamapps. A detecção automática funciona para instalações nativas, Flatpak e Snap.", "field-help", wrap=True))
        content.append(steam_card)
        general = box(True, 15, css="form-card")
        margins(general, 19)
        general.append(label("Ambiente detectado", "section-title"))
        rows = [
            ("Sistema", self.system_info.distribution),
            ("Steam", str(self.library.root) if self.library.root else "Não encontrada"),
            ("Bibliotecas", str(len(self.library.library_paths))),
            ("Proton instalado", ", ".join(self.library.proton_versions) or "Gerenciado automaticamente pela Steam"),
            ("Perfis", str(config_dir() / "profiles.json")),
            ("Backups", str(data_dir() / "backups")),
            ("Log da automação", str(data_dir() / "optimizer.log")),
        ]
        for title, value_text in rows:
            row = box(spacing=15)
            name = label(title, "field-label")
            name.set_size_request(135, -1)
            row.append(name)
            value_label = label(value_text, "caption", wrap=True, selectable=True)
            value_label.set_hexpand(True)
            row.append(value_label)
            general.append(row)
        content.append(general)
        protection = box(True, 13, css="form-card")
        margins(protection, 19)
        protection.append(label("Proteção e edição", "section-title"))
        auto_backup = self._switch_row(
            "Backup antes de trocar o Proton",
            "Inclui prefixo, Steam Cloud e controles antes de aplicar uma versão diferente.",
            self.settings.get("auto_backup"),
        )
        auto_backup.switch_widget.connect(
            "notify::active", lambda switch, *_: self.settings.set("auto_backup", switch.get_active())
        )
        protection.append(auto_backup)
        monitor_enabled = self._switch_row(
            "Analisar desempenho ao jogar pelo Phantom",
            "Ao abrir o jogo pelo app, coleta métricas locais e mostra um resumo ao final. Nenhum dado é enviado.",
            self.settings.get("monitor_enabled"),
        )
        monitor_enabled.switch_widget.connect(
            "notify::active", lambda switch, *_: self.settings.set("monitor_enabled", switch.get_active())
        )
        protection.append(monitor_enabled)
        prefer_installed = self._switch_row(
            "Preferir Proton já instalado",
            "Evita downloads quando uma versão instalada é adequada ou não há evidência de problema.",
            self.settings.get("prefer_installed"),
        )
        prefer_installed.switch_widget.connect(
            "notify::active", lambda switch, *_: self._set_prefer_installed(switch.get_active())
        )
        protection.append(prefer_installed)
        protection.append(label("Gratuito e open source (MIT): todos os recursos, sem limites artificiais ou assinatura.", "caption", wrap=True))
        content.append(protection)
        privacy = box(True, 12, css="form-card")
        margins(privacy, 19)
        privacy.append(label("Privacidade por padrão", "section-title"))
        community_row = self._switch_row(
            "Compatibilidade da comunidade",
            "Consulta à ProtonDB usando somente o AppID. Desativada por padrão.",
            self.settings.get("community_enabled"),
        )
        community_row.switch_widget.connect(
            "notify::active", lambda switch, *_: self._set_community_enabled(switch.get_active())
        )
        privacy.append(community_row)
        update_row = self._switch_row(
            "Avisar sobre novas versões",
            "Consulta somente as releases públicas do GitHub ao abrir. Nenhum download é feito automaticamente.",
            self.settings.get("update_notifications"),
        )
        update_row.switch_widget.connect(
            "notify::active", lambda switch, *_: self.settings.set("update_notifications", switch.get_active())
        )
        privacy.append(update_row)
        check_update = button("Verificar atualização agora", "secondary-button", "view-refresh-symbolic")
        check_update.set_halign(Gtk.Align.START)
        check_update.connect("clicked", lambda *_: self.update_notifier.check(True))
        privacy.append(check_update)
        privacy.append(label("Nenhum arquivo ou perfil é enviado para servidores. A consulta opcional à ProtonDB envia apenas o AppID. A busca de atualizações consulta apenas o repositório público do projeto. Relatórios são criados somente quando você exporta, com filtros para remover dados pessoais. Revise o conteúdo antes de compartilhar.", "page-subtitle", wrap=True))
        privacy.append(label(f"Proton Phantom {__version__}  •  Identidade e código originais  •  Não afiliado à Valve", "small muted"))
        content.append(privacy)

    def _change_language(self, language: str) -> None:
        if language == current_language():
            return
        self.settings.set("language", language)
        set_language(language)
        self.set_child(None)
        self._build_shell()
        self.refresh_all()

    def _set_prefer_installed(self, enabled: bool) -> None:
        self.settings.set("prefer_installed", enabled)
        self.optimizer.prefer_installed = enabled

    def _change_theme(self, theme: str) -> None:
        if theme == self.settings.get("theme"):
            return
        self.settings.set("theme", theme)
        self.theme_provider.load_from_data(theme_css(theme).encode("utf-8"))

    def _choose_steam_root(self, _widget: Gtk.Button) -> None:
        dialog = Gtk.FileChooserNative(
            title=tr("Selecionar pasta da Steam"),
            transient_for=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
            accept_label=tr("Selecionar"),
            cancel_label=tr("Cancelar"),
        )

        def finished(source: Gtk.FileChooserNative, response: int) -> None:
            try:
                if response != Gtk.ResponseType.ACCEPT:
                    return
                file = source.get_file()
                if not file or not file.get_path():
                    return
                path = Path(file.get_path())
                if not (path / "steamapps").is_dir():
                    self.notify("A pasta selecionada não contém steamapps.")
                    return
                self.settings.set("steam_root", str(path))
                self.library = SteamLibrary(path)
                self.backups.steam_root = path
                self.optimizer.library = self.library
                self.runner_panel.update_library()
                self._load_library()
                self.notify("Pasta da Steam atualizada.")
            except GLib.Error as error:
                self.notify(f"Não foi possível selecionar a pasta: {error}")
            finally:
                source.destroy()

        dialog.connect("response", finished)
        dialog.show()

    def _on_scan(self, _widget: Gtk.Button) -> None:
        self._load_library()
        self.notify(f"{len(self.games)} jogos encontrados.")

    def notify(self, message: str) -> None:
        self.toast.set_text(tr(message))
        self.toast.set_visible(True)
        if hasattr(self, "_toast_source"):
            GLib.source_remove(self._toast_source)
        self._toast_source = GLib.timeout_add(4500, self._hide_toast)

    def _hide_toast(self) -> bool:
        self.toast.set_visible(False)
        if hasattr(self, "_toast_source"):
            del self._toast_source
        return False


class PhantomApplication(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="com.protonphantom.app", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self) -> None:
        display = Gdk.Display.get_default()
        if display:
            provider = Gtk.CssProvider()
            provider.load_from_path(str(ASSETS / "style.css"))
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        window = self.get_active_window()
        if not window:
            window = PhantomWindow(self)
        window.present()
