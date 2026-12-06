# Proton Phantom

Assistente gratuito e open source para organizar, diagnosticar e configurar jogos Steam no Linux e no Steam Deck. Em português e inglês.

Free and open source compatibility assistant for Steam games on Linux and Steam Deck. Available in Portuguese and English.

## Recursos / Features

- Perfis por jogo, recomendação de Proton, diagnóstico guiado, backups e relatórios de suporte.
- Download verificado de Proton-GE, Proton-CachyOS e Wine-GE diretamente das releases oficiais no GitHub.
- Instalação de dependências com Winetricks, backup do prefixo e sugestões de uma base local limitada.
- Detecção de EAC/BattlEye e instalação dos runtimes oficiais da Steam quando houver suporte.
- GameMode, Gamescope, FSR pelo Proton, FSR externo sem suporte nativo, limite de FPS e frame generation experimental por jogo.
- Análise local do PC e dos arquivos do jogo, com preset gráfico e orientações sobre opções recomendadas, opcionais e a evitar.
- Ficha com CPU, threads, RAM, GPUs, VRAM, distribuição, kernel e área de trabalho.
- Driver gráfico em uso, versão, pacotes instalados e atualizações pendentes registradas pelo pacman no Arch Linux.
- Otimização do PC com CPU, RAM, swap, pressão no disco e ranking dos programas que mais pesam.
- Recomendações de gargalos e encerramento opcional de apps conhecidos selecionados pelo usuário, com confirmação e sem `sudo`.
- Limpeza opcional de caches de navegadores, Discord, Spotify, miniaturas, AUR, Winetricks, temporários antigos e lixeira, com tamanho por categoria e bloqueio de apps em uso.
- Download opcional do MangoHud oficial, ativação no perfil e monitoramento local da sessão com métricas e dicas ao final.
- Aviso de novas releases com download autorizado, checksum obrigatório e preservação do AppImage atual.
- Interface em português e inglês, sem assinatura, demo ou limites artificiais.

## Capturas reais / Real screenshots

### Visão geral / Overview

![Visão geral do Proton Phantom / Proton Phantom overview](docs/screenshots/overview-en.png)

### Runners, dependências e anti-cheat / Runners, dependencies and anti-cheat

![Área de Runners do Proton Phantom / Proton Phantom runners](docs/screenshots/runners-en.png)

### Análise e desempenho / Analysis and performance

![Análise e recomendações por jogo / Per-game analysis and recommendations](docs/screenshots/analysis-en.png)

### Otimização do PC / PC optimization

![Programas que mais pesam / Most demanding programs](docs/screenshots/optimization-en.png)

### Limpeza de arquivos / File cleanup

![Seleção de caches e arquivos dispensáveis / Cache and dispensable-file selection](docs/screenshots/cleanup-en.png)

## Baixar / Download

- [Baixar o AppImage 0.12.0](https://github.com/juneszxdecv/Protonphantom/releases/download/v0.12.0/Proton-Phantom-0.12.0-x86_64.AppImage)
- [Checksum do AppImage](https://github.com/juneszxdecv/Protonphantom/releases/download/v0.12.0/Proton-Phantom-0.12.0-x86_64.AppImage.sha256)
- [Código-fonte em ZIP](https://github.com/juneszxdecv/Protonphantom/releases/download/v0.12.0/Proton-Phantom-0.12.0-source.zip)
- [Todas as releases](https://github.com/juneszxdecv/Protonphantom/releases)

### Português

1. Baixe o AppImage e, se quiser, o arquivo `.sha256` para conferir a integridade.
2. Coloque os dois arquivos na mesma pasta e execute `sha256sum -c Proton-Phantom-0.12.0-x86_64.AppImage.sha256`.
3. Permita a execução do AppImage nas propriedades do arquivo ou pelo terminal:

```bash
chmod +x Proton-Phantom-0.12.0-x86_64.AppImage
./Proton-Phantom-0.12.0-x86_64.AppImage
```

4. Se o sistema não tiver FUSE, abra com `./Proton-Phantom-0.12.0-x86_64.AppImage --appimage-extract-and-run`.

O AppImage inclui Python, GTK e as ferramentas do Winetricks. Não exige Flatpak nem instalação com `sudo`.

Requisitos: PC Linux x86_64 com Steam, driver gráfico funcional e, para frame generation, Vulkan. GameMode e Gamescope são usados quando já estão instalados. O MangoHud pode ser baixado e ativado na área Desempenho, depois da sua autorização.

### English

1. Download the AppImage and, optionally, its `.sha256` file to verify the download.
2. Put both files in the same folder and run `sha256sum -c Proton-Phantom-0.12.0-x86_64.AppImage.sha256`.
3. Allow execution in the file properties or run:

```bash
chmod +x Proton-Phantom-0.12.0-x86_64.AppImage
./Proton-Phantom-0.12.0-x86_64.AppImage
```

4. If FUSE is unavailable, run `./Proton-Phantom-0.12.0-x86_64.AppImage --appimage-extract-and-run`.

The AppImage bundles Python, GTK and the Winetricks helpers. Flatpak and `sudo` are not required.

Requirements: an x86_64 Linux PC with Steam and a working graphics driver. Vulkan is required for frame generation. GameMode and Gamescope are used when already installed. MangoHud can be downloaded and enabled from the Performance page after your approval.

## Como funciona / How it works

1. **Abra o aplicativo.** A biblioteca da Steam é lida para mostrar os jogos instalados.
2. **Analise em Desempenho.** Escolha um jogo e clique em **Analisar PC e jogo**. O app atualiza a leitura do hardware, mostra as especificações e os drivers e lê os arquivos sem executar código do jogo. Revise a estimativa, as recomendações e os cuidados antes de aplicar o preset.
3. **Baixe um runner, se necessário.** Em Runners, escolha Proton-GE, Proton-CachyOS ou Wine-GE e clique em instalar. O download é verificado antes de entrar em `compatibilitytools.d`; depois da confirmação, a versão é ativada no perfil com backup quando necessário.
4. **Instale dependências por jogo.** Selecione o jogo e os pacotes desejados, confirme e aguarde. O Wine-GE é instalado se necessário, e um backup do prefixo é criado antes da alteração.
5. **Confira o anti-cheat.** O app analisa os arquivos do jogo e o catálogo comunitário. Se houver suporte, você pode instalar o runtime oficial EAC/BattlEye pela Steam.
6. **Ajuste o perfil.** Escolha Proton, resolução, FSR, limite de FPS e outras opções. O FSR pelo Proton funciona em versões compatíveis; o FSR externo usa [Gamescope](https://github.com/ValveSoftware/gamescope), não depende de FSR nativo e permite escolher a resolução interna. Salve para gerar as opções de inicialização sem editar arquivos manualmente.
7. **Meça e compare.** Baixe e ative o MangoHud em Desempenho para registrar FPS. Ao abrir o jogo pelo Phantom com o monitor ativo, o app coleta métricas locais e mostra estatísticas e dicas depois que o jogo fecha.
8. **Otimize quando quiser.** Em Otimização, clique em Analisar agora para encontrar uso alto de recursos e receber recomendações. Se desejar, selecione apps conhecidos e confirme o encerramento. Processos do sistema, jogos, Steam e Phantom ficam fora da lista. Em Limpeza de arquivos, verifique os tamanhos, marque somente as categorias desejadas e confirme. Nada vem marcado por padrão.
9. **Use diagnóstico e backups.** Investigue problemas comuns, exporte um relatório com dados pessoais filtrados e restaure backups quando precisar.

Na área **Runners**:

- **Proton-GE** e **Proton-CachyOS** são instalados com os manifestos oficiais.
- **Wine-GE** recebe um pequeno wrapper de compatibilidade criado pelo Proton Phantom, pois o pacote oficial não inclui o manifesto da Steam. Os binários do Wine-GE não são modificados.
- A extração verifica caminhos, links, tamanho e tipos de arquivos antes de instalar em `compatibilitytools.d`.
- Downloads são verificados com SHA-256 ou SHA-512, conforme a release. Se a mesma versão já estiver instalada, nenhum novo download é feito.

Para dependências, selecione o jogo e os pacotes. O Wine-GE é instalado primeiro se necessário. O Winetricks é obtido do repositório oficial e validado pelo hash do objeto do GitHub. O prefixo é copiado antes da primeira alteração.

A base de sugestões é deliberadamente pequena. Para jogos desconhecidos, escolha os pacotes manualmente em vez de instalar DLLs desnecessárias. `dotnet48` pode demorar e exigir interação com instaladores do Windows.

## Anti-cheat

O Proton Phantom consulta arquivos locais e o catálogo público [AreWeAntiCheatYet](https://areweanticheatyet.com/). Ele oferece:

- Proton EasyAntiCheat Runtime (`1826330`).
- Proton BattlEye Runtime (`1161040`).

Runtimes são oferecidos apenas quando o catálogo indica **Supported** ou **Running**. Não há contorno de anti-cheat nem garantia de compatibilidade futura. Verifique o status atual antes de jogar on-line.

## Dados locais

- Configurações: `~/.config/proton-phantom/`
- Downloads e logs: `~/.local/share/proton-phantom/`
- Backups: `~/.local/share/proton-phantom/backups/`
- Ferramentas por usuário: `~/.local/share/proton-phantom/tools/`
- Resumos e logs de desempenho: `~/.local/share/proton-phantom/monitor/`

A consulta à ProtonDB é opcional e desativada por padrão. O aviso de atualizações consulta somente as releases públicas do repositório ao abrir e pode ser desativado nas Configurações. Nenhum download começa sem autorização. O catálogo de anti-cheat é baixado como um conjunto público de dados; nenhuma credencial é usada. O envio de logs do MangoHud é desativado, e os resumos permanecem no PC. A análise de processos da Otimização é local e não envia nomes ou métricas para servidores.

A estimativa de compatibilidade é uma heurística, não uma garantia. O driver em uso é lido pelo `lspci`; no Arch, o `pacman -Qu` informa atualizações conforme a última sincronização local, sem baixar ou instalar atualizações. Ausência de pendências não prova que o fabricante não tenha uma versão mais recente. Em outras distribuições, a atualização pode ficar como “não confirmada”. FPS aparece somente com dados reais do MangoHud. A GPU medida pelo `nvidia-smi` representa o sistema inteiro, não apenas o jogo; outras GPUs podem não oferecer essa métrica. GameMode e Gamescope dependem de instalação no sistema. O FSR externo só é ativado com Gamescope disponível; menor resolução interna pode melhorar o desempenho, mas reduz nitidez e não funciona igualmente em todos os jogos. A análise de processos representa um instante, não um monitoramento contínuo; 100% de CPU por processo equivale a um núcleo, e RAM compartilhada pode ser contada em mais de um processo. O encerramento usa SIGTERM somente após seleção e confirmação, mas trabalho não salvo pode ser perdido. A limpeza é permanente e não segue links; caches de apps abertos são bloqueados, temporários precisam ter sete dias e pastas temporárias não são apagadas. Jogos, saves, prefixos, shaders, senhas, documentos e caches do sistema ficam excluídos. Frame generation continua experimental e proibido pelo app em jogos com anti-cheat conhecido.

## Atualizações / Updates

A partir desta versão, o Phantom avisa quando uma release mais recente estiver publicada no GitHub. Depois da sua autorização, baixa o AppImage e confirma o checksum SHA-256. O arquivo atual não é substituído: a nova versão é salva separadamente e você escolhe quando abri-la.

**Versões antigas sem este verificador não recebem aviso retroativamente.** Quem baixou a primeira release precisa instalar manualmente uma versão com esse recurso uma vez. As atualizações seguintes poderão ser anunciadas pelo app.

Starting with this version, Phantom can announce newer GitHub releases. After approval, it downloads the AppImage and verifies its SHA-256 checksum. The current file isn't replaced; the update is saved separately. Older versions without this checker can't be notified retroactively and need one manual update.

## Compilar

O build usa Python, curl, GPG e bubblewrap. O script baixa as ferramentas do AppImage e, quando necessário, prepara o APT local sem `sudo`.

```bash
python3 -m compileall -q proton_phantom
./build-release.sh
```

Os arquivos são criados em `dist/github-release-v0.12.0/`:

- AppImage comunitário e checksum.
- ZIP do código-fonte e checksum.
- Notas de release, README, LICENSE e avisos de terceiros.

## Contribuir

Envie issues e pull requests com descrição do problema, logs sem dados pessoais e passos para reproduzir. Preserve perfis existentes, valide downloads e evite alterações globais no sistema. Execute o build antes de propor mudanças no empacotamento.

## English

Proton Phantom is a free and open source Proton compatibility assistant. There is no demo, paid edition, subscription or artificial profile limit.

### How it works

1. **Open the app.** It scans your Steam libraries and lists installed games without changing them.
2. **Analyze under Performance.** Choose a game and select **Analyze PC & game**. Phantom refreshes hardware details, displays PC specifications and graphics drivers, and reads local files without executing game code. Review the estimate and precautions before applying a preset.
3. **Install runners when needed.** In the Runners page, choose Proton-GE, Proton-CachyOS or Wine-GE. Downloads are checked before being extracted into `compatibilitytools.d`. Existing versions aren't downloaded again. After confirmation, the runner is enabled in the profile with a backup when needed.
4. **Install game dependencies.** Select a game and the packages you want, then confirm. Wine-GE is installed first if necessary, and a prefix backup is created before any changes. Unknown games don't receive automatic DLL changes.
5. **Review anti-cheat support.** The app inspects local files and the public AreWeAntiCheatYet catalog. When the status is Supported or Running, you can install the official EAC/BattlEye runtime through Steam. Anti-cheat is never bypassed.
6. **Customize each profile.** Choose Proton, graphics options, resolution and FPS limits, then save. Proton FSR works with compatible versions; external FSR uses [Gamescope](https://github.com/ValveSoftware/gamescope), doesn't require native FSR and lets you choose internal resolution. Proton Phantom writes the launch configuration for you and keeps backups available.
7. **Measure and compare.** Download and enable MangoHud under Performance to record FPS. Games launched through Phantom with monitoring enabled receive a local post-game summary with statistics and tips.
8. **Optimize when you want.** Under Optimization, select Check now to identify resource pressure and get recommendations. You can select known apps and confirm closing them. System processes, games, Steam and Phantom stay off the list. Under File cleanup, review category sizes, select only what you want and confirm. Nothing is selected by default.
9. **Diagnose and protect.** Use guided diagnostics, export a support report with personal-data filters and restore backups when needed.

The local dependency recommendation database is intentionally small. `dotnet48` can take longer and may require interaction with the Windows installer. GameMode and Gamescope require system installation; MangoHud can be downloaded separately after approval. External FSR activates only when Gamescope is available; lower internal resolution can improve performance but reduces sharpness and doesn't work equally well in every game. Frame generation is experimental and must not be used with anti-cheat or online features.

Compatibility predictions are heuristics, not guarantees. The active driver is read through `lspci`; on Arch Linux, `pacman -Qu` reports pending graphics-package updates from the last local synchronization without downloading or installing anything. No pending updates doesn't prove that the manufacturer has no newer version. On other distributions, update status may be shown as unconfirmed. FPS is shown only when real MangoHud data is available. NVIDIA GPU utilization is system-wide rather than exclusive to the game, and other GPU vendors may not expose this metric. Update notifications contact only the project's public GitHub releases and can be disabled in Settings. No download starts without approval. MangoHud log uploads are disabled, and session summaries stay on the PC. Optimization process names and metrics are analyzed locally and never sent to servers. Process measurements are snapshots rather than continuous monitoring; per-process CPU can exceed 100% when using multiple cores, and shared RAM can be counted more than once. Closing selected apps uses SIGTERM only after confirmation, but unsaved work can still be lost. Cleanup is permanent and doesn't follow links; caches of running apps are blocked, temporary files must be seven days old and temporary folders aren't deleted. Games, saves, prefixes, shaders, passwords, documents and system caches are excluded.

### Build from source

```bash
git clone https://github.com/juneszxdecv/Protonphantom.git
cd Protonphantom
python3 -m compileall -q proton_phantom
./build-release.sh
```

The build downloads the AppImage tooling and, when needed, prepares a local APT environment without `sudo`. You can also download the source ZIP instead of cloning the repository. Output is written to `dist/github-release-v0.12.0/` with the AppImage, source archive, checksums and release notes.

The AppImage is portable for x86_64 Linux PCs, including Steam Deck. Linux ARM64 and compatibility with every game or distribution aren't guaranteed.

## Licença / License

[MIT](LICENSE). Consulte também [avisos de terceiros](packaging/THIRD_PARTY_NOTICES.md).
