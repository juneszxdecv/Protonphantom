from __future__ import annotations

import os
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .anticheat import AntiCheatService
from .graphics import tool_available
from .i18n import tr
from .models import Game, Profile, SystemInfo

if TYPE_CHECKING:
    from .anticheat import AntiCheatStatus


@dataclass(slots=True)
class Advice:
    title: str
    detail: str
    kind: str
    action: str = ""


@dataclass(slots=True)
class GameAnalysis:
    readiness: str
    confidence: str
    summary: str
    engine: str
    architecture: str
    executable: str
    system: SystemInfo
    advice: list[Advice]
    recommended_profile: Profile


class GameAnalyzer:
    def __init__(self, system_info: SystemInfo, anti_cheat: AntiCheatService | None = None) -> None:
        self.system_info = system_info
        self.anti_cheat = anti_cheat or AntiCheatService()

    def analyze(self, game: Game, profile: Profile) -> GameAnalysis:
        engine, architecture, executable = self._inspect_game(game)
        anti_cheat = self.anti_cheat.check(game, allow_network=False)
        issues = self._issues(game, engine, anti_cheat)
        readiness, summary = self._readiness(game, engine, issues)
        confidence = "Moderada" if engine != "Não identificado" and self.system_info.memory_gb else "Baixa"
        advice = self._advice(game, profile, engine, architecture, anti_cheat)
        return GameAnalysis(
            readiness=readiness,
            confidence=confidence,
            summary=summary,
            engine=engine,
            architecture=architecture,
            executable=executable,
            system=self.system_info,
            advice=advice,
            recommended_profile=self._preset(profile, engine),
        )

    def _inspect_game(self, game: Game) -> tuple[str, str, str]:
        candidates = []
        if not game.install_dir.is_dir():
            return "Não identificado", "Não identificada", "Não encontrado"
        excluded = ("unins", "setup", "installer", "crash", "redist", "vcredist", "dxsetup", "beservice")
        try:
            for root, directories, files in os.walk(game.install_dir):
                relative = Path(root).relative_to(game.install_dir)
                if len(relative.parts) >= 4:
                    directories[:] = []
                for filename in files:
                    path = Path(root) / filename
                    if any(part in filename.casefold() for part in excluded):
                        continue
                    try:
                        with path.open("rb") as source:
                            signature = source.read(5)
                        bits = ""
                        if signature[:4] == b"\x7fELF":
                            bits = {1: "32-bit", 2: "64-bit"}.get(signature[4], "")
                            engine = "Linux nativo"
                        elif path.suffix.casefold() == ".exe" and signature[:2] == b"MZ":
                            with path.open("rb") as source:
                                source.seek(0x3C)
                                offset = struct.unpack("<I", source.read(4))[0]
                                source.seek(offset + 4)
                                machine = struct.unpack("<H", source.read(2))[0]
                            bits = {0x8664: "64-bit", 0x14C: "32-bit"}.get(machine, "")
                            engine = "Windows / Proton"
                        else:
                            continue
                        candidates.append((path.stat().st_size, engine, bits, filename))
                    except (OSError, ValueError, struct.error):
                        continue
        except OSError:
            return "Não identificado", "Não identificada", "Não encontrado"
        if not candidates:
            return "Não identificado", "Não identificada", "Não encontrado"
        _, engine, architecture, executable = max(candidates, key=lambda item: item[0])
        return engine, architecture or "Não identificada", executable

    def _issues(self, game: Game, engine: str, anti_cheat: AntiCheatStatus) -> list[str]:
        issues = []
        if not game.install_dir.is_dir():
            issues.append("A pasta do jogo não está acessível.")
        elif engine == "Não identificado":
            issues.append("Não identifiquei o executável principal. A compatibilidade fica incerta e precisa de uma análise manual.")
        if engine == "Windows / Proton" and not self.system_info.vulkan:
            issues.append("Não foi detectado um driver Vulkan para os recursos modernos do Proton.")
        if engine == "Windows / Proton" and self.system_info.driver_name == "Não identificado":
            issues.append("Não identifiquei um driver de vídeo ativo no Linux.")
        if self.system_info.memory_gb and self.system_info.memory_gb < 8:
            issues.append("Há menos de 8 GB de RAM; jogos pesados podem precisar de configuração reduzida.")
        if self.system_info.cpu_threads and self.system_info.cpu_threads < 4:
            issues.append("A CPU tem poucos núcleos para jogos modernos.")
        if self.system_info.gpu_memory_gb and self.system_info.gpu_memory_gb < 2:
            issues.append("A VRAM detectada é limitada; evite texturas em qualidade muito alta.")
        try:
            free = shutil.disk_usage(game.library_path).free / 1024**3
            if free < 5:
                issues.append("Há pouco espaço livre para shaders, atualizações e backups.")
        except OSError:
            pass
        if anti_cheat.support == "unsupported":
            issues.append("O anti-cheat não tem suporte confirmado no Linux.")
        return issues

    @staticmethod
    def _readiness(game: Game, engine: str, issues: list[str]) -> tuple[str, str]:
        if not game.install_dir.is_dir():
            return "error", "A instalação precisa ser verificada antes de jogar."
        if engine == "Não identificado":
            return "warning", "A compatibilidade está incerta porque o executável principal não foi identificado."
        if not issues:
            return "ok", "Provavelmente vai rodar bem com a configuração recomendada."
        return "warning", "Deve funcionar, mas vale ajustar algumas opções antes de jogar."

    def _preset(self, profile: Profile, engine: str) -> Profile:
        preset = Profile.from_dict(profile.to_dict())
        weak = (
            (self.system_info.memory_gb and self.system_info.memory_gb < 12)
            or (self.system_info.gpu_memory_gb and self.system_info.gpu_memory_gb < 4)
            or (self.system_info.cpu_threads and self.system_info.cpu_threads < 6)
        )
        preset.dedicated_gpu = self.system_info.gpu_count > 1
        preset.gamemode = tool_available("gamemoderun")
        preset.gamescope = False
        preset.mangohud = tool_available("mangohud")
        preset.monitor_performance = True
        preset.frame_generation = False
        if weak:
            preset.resolution = "1280 × 800"
            preset.fps_limit = 40
            preset.fsr = engine == "Windows / Proton"
        else:
            preset.resolution = "Nativa"
            preset.fps_limit = 60
            preset.fsr = False
        return preset

    def _advice(
        self,
        game: Game,
        profile: Profile,
        engine: str,
        architecture: str,
        anti_cheat: AntiCheatStatus,
    ) -> list[Advice]:
        advice = []
        if not game.install_dir.is_dir():
            advice.append(Advice("Verifique os arquivos do jogo", "Use a verificação de integridade da Steam antes de aplicar o preset.", "avoid"))
        if engine == "Linux nativo":
            advice.append(Advice("Não use o FSR do Proton", "Este jogo parece ter versão Linux nativa; o FSR do Proton não se aplica. Para escalar, experimente o FSR externo pelo Gamescope.", "avoid"))
        elif engine == "Windows / Proton":
            advice.append(Advice("Use FSR somente se precisar", "O FSR do Proton funciona em versões compatíveis, mesmo sem FSR nativo, mas nem todo jogo aceita a variável.", "optional"))
        if tool_available("gamescope"):
            advice.append(Advice("FSR externo não depende de suporte do jogo", "O Gamescope renderiza em uma resolução menor e escala a imagem para a tela. Pode melhorar o desempenho, mas reduz a nitidez e não funciona igualmente em todo jogo.", "optional"))
        else:
            advice.append(Advice("Instale o Gamescope para usar FSR externo", "O FSR externo não depende de FSR nativo, mas precisa do Gamescope instalado pela sua distribuição. O Phantom não inclui um pacote portátil oficial dessa ferramenta.", "optional"))
        if self.system_info.gpu_count > 1:
            advice.append(Advice("Teste a GPU dedicada", "Seu sistema tem gráficos híbridos. O preset pode adicionar as variáveis corretas para usar a GPU dedicada.", "recommended"))
        if tool_available("mangohud"):
            advice.append(Advice("MangoHud para medir o desempenho", "Ative a sobreposição para acompanhar FPS e comparar os resultados antes e depois.", "recommended"))
        else:
            advice.append(Advice("Baixe o MangoHud para medir FPS", "O pacote oficial pode ser instalado por usuário e ativado no perfil depois do download.", "optional", "download_mangohud"))
        if architecture == "32-bit":
            advice.append(Advice("Evite frame generation neste jogo", "A edição lsfg-vk usada pelo Phantom é para Vulkan 64-bit. Este jogo parece ser 32-bit.", "avoid"))
        elif anti_cheat.engine not in {"", "none"}:
            advice.append(Advice("Não use frame generation", "Há anti-cheat detectado ou listado. Além do risco de banimento, a camada pode causar instabilidade.", "avoid"))
        else:
            advice.append(Advice("Frame generation é opcional", "Use apenas em jogos solo e depois de testar o jogo sem ele. O preset não ativa esse recurso.", "optional"))
        if "DXVK_ASYNC=1" in profile.environment:
            advice.append(Advice("Remova DXVK_ASYNC", "Não é uma otimização universal e pode causar problemas ou banimento em jogos on-line.", "avoid"))
        if (profile.gamescope or (profile.fsr and profile.fsr_backend == "gamescope")) and not tool_available("gamescope"):
            advice.append(Advice("Gamescope não está disponível", "Desative a opção até instalar o Gamescope. Não há um pacote portátil oficial incluído no Phantom.", "avoid"))
        if profile.frame_generation and anti_cheat.engine not in {"", "none"}:
            advice.append(Advice("Desative frame generation no perfil", "O perfil atual usa um recurso que não deve ser combinado com anti-cheat.", "avoid"))
        if profile.resolution != "Nativa" and not profile.gamescope:
            advice.append(Advice("Ajuste a resolução dentro do jogo", "Sem Gamescope, a resolução do perfil serve apenas como referência e não altera o jogo automaticamente.", "optional"))
        return advice
