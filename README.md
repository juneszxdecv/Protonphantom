# Proton Phantom

Assistente gratuito e open source para organizar, diagnosticar e configurar jogos Steam no Linux e no Steam Deck. Em português e inglês.

Free and open source compatibility assistant for Steam games on Linux and Steam Deck. Available in Portuguese and English.

## Recursos / Features

- Perfis por jogo, recomendação de Proton, diagnóstico guiado, backups e relatórios de suporte.
- Download verificado de Proton-GE, Proton-CachyOS e Wine-GE diretamente das releases oficiais no GitHub.
- Instalação de dependências com Winetricks, backup do prefixo e sugestões de uma base local limitada.
- Detecção de EAC/BattlEye e instalação dos runtimes oficiais da Steam quando houver suporte.
- GameMode, Gamescope, FSR, limite de FPS e frame generation experimental por jogo.
- Interface em português e inglês, sem assinatura, demo ou limites artificiais.

## Capturas reais / Real screenshots

### Visão geral / Overview

![Visão geral do Proton Phantom / Proton Phantom overview](docs/screenshots/overview-en.png)

### Runners, dependências e anti-cheat / Runners, dependencies and anti-cheat

![Área de Runners do Proton Phantom / Proton Phantom runners](docs/screenshots/runners-en.png)

### Opções gráficas / Graphics options

![Opções de desempenho por jogo / Per-game performance options](docs/screenshots/performance-en.png)

## Baixar / Download

- [Baixar o AppImage 0.6.0](https://github.com/juneszxdecv/Protonphantom/releases/download/v0.6.0/Proton-Phantom-0.6.0-x86_64.AppImage)
- [Checksum do AppImage](https://github.com/juneszxdecv/Protonphantom/releases/download/v0.6.0/Proton-Phantom-0.6.0-x86_64.AppImage.sha256)
- [Código-fonte em ZIP](https://github.com/juneszxdecv/Protonphantom/releases/download/v0.6.0/Proton-Phantom-0.6.0-source.zip)
- [Todas as releases](https://github.com/juneszxdecv/Protonphantom/releases)

### Português

1. Baixe o AppImage e, se quiser, o arquivo `.sha256` para conferir a integridade.
2. Coloque os dois arquivos na mesma pasta e execute `sha256sum -c Proton-Phantom-0.6.0-x86_64.AppImage.sha256`.
3. Permita a execução do AppImage nas propriedades do arquivo ou pelo terminal:

```bash
chmod +x Proton-Phantom-0.6.0-x86_64.AppImage
./Proton-Phantom-0.6.0-x86_64.AppImage
```

4. Se o sistema não tiver FUSE, abra com `./Proton-Phantom-0.6.0-x86_64.AppImage --appimage-extract-and-run`.

O AppImage inclui Python, GTK e as ferramentas do Winetricks. Não exige Flatpak nem instalação com `sudo`.

Requisitos: PC Linux x86_64 com Steam, driver gráfico funcional e, para frame generation, Vulkan. GameMode, Gamescope e MangoHud são usados quando já estão instalados.

### English

1. Download the AppImage and, optionally, its `.sha256` file to verify the download.
2. Put both files in the same folder and run `sha256sum -c Proton-Phantom-0.6.0-x86_64.AppImage.sha256`.
3. Allow execution in the file properties or run:

```bash
chmod +x Proton-Phantom-0.6.0-x86_64.AppImage
./Proton-Phantom-0.6.0-x86_64.AppImage
```

4. If FUSE is unavailable, run `./Proton-Phantom-0.6.0-x86_64.AppImage --appimage-extract-and-run`.

The AppImage bundles Python, GTK and the Winetricks helpers. Flatpak and `sudo` are not required.

Requirements: an x86_64 Linux PC with Steam and a working graphics driver. Vulkan is required for frame generation. GameMode, Gamescope and MangoHud are used only when already installed.

## Como funciona / How it works

1. **Abra o aplicativo.** A biblioteca da Steam é lida para mostrar os jogos instalados.
2. **Baixe um runner, se necessário.** Em Runners, escolha Proton-GE, Proton-CachyOS ou Wine-GE e clique em instalar. O download é verificado antes de entrar em `compatibilitytools.d`.
3. **Instale dependências por jogo.** Selecione o jogo e os pacotes desejados, confirme e aguarde. O Wine-GE é instalado se necessário, e um backup do prefixo é criado antes da alteração.
4. **Confira o anti-cheat.** O app analisa os arquivos do jogo e o catálogo comunitário. Se houver suporte, você pode instalar o runtime oficial EAC/BattlEye pela Steam.
5. **Ajuste o perfil.** Escolha Proton, resolução, FSR, limite de FPS e outras opções. Salve para gerar as opções de inicialização sem editar arquivos manualmente.
6. **Use diagnóstico e backups.** Investigue problemas comuns, exporte um relatório com dados pessoais filtrados e restaure backups quando precisar.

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

A consulta à ProtonDB é opcional e desativada por padrão. O catálogo de anti-cheat é baixado como um conjunto público de dados; nenhuma credencial é usada.

## Compilar

O build usa Python, curl, GPG e bubblewrap. O script baixa as ferramentas do AppImage e, quando necessário, prepara o APT local sem `sudo`.

```bash
python3 -m compileall -q proton_phantom
./build-release.sh
```

Os arquivos são criados em `dist/github-release-v0.6.0/`:

- AppImage comunitário e checksum.
- ZIP do código-fonte e checksum.
- Notas de release, README, LICENSE e avisos de terceiros.

## Contribuir

Envie issues e pull requests com descrição do problema, logs sem dados pessoais e passos para reproduzir. Preserve perfis existentes, valide downloads e evite alterações globais no sistema. Execute o build antes de propor mudanças no empacotamento.

## English

Proton Phantom is a free and open source Proton compatibility assistant. There is no demo, paid edition, subscription or artificial profile limit.

### How it works

1. **Open the app.** It scans your Steam libraries and lists installed games without changing them.
2. **Install runners when needed.** In the Runners page, choose Proton-GE, Proton-CachyOS or Wine-GE. Downloads are checked before being extracted into `compatibilitytools.d`. Existing versions aren't downloaded again.
3. **Install game dependencies.** Select a game and the packages you want, then confirm. Wine-GE is installed first if necessary, and a prefix backup is created before any changes. Unknown games don't receive automatic DLL changes.
4. **Review anti-cheat support.** The app inspects local files and the public AreWeAntiCheatYet catalog. When the status is Supported or Running, you can install the official EAC/BattlEye runtime through Steam. Anti-cheat is never bypassed.
5. **Customize each profile.** Choose Proton, graphics options, resolution and FPS limits, then save. Proton Phantom writes the launch configuration for you and keeps backups available.
6. **Diagnose and protect.** Use guided diagnostics, export a support report with personal-data filters and restore backups when needed.

The local dependency recommendation database is intentionally small. `dotnet48` can take longer and may require interaction with the Windows installer. GameMode, Gamescope and MangoHud are optional and used only when installed. Frame generation is experimental and must not be used with anti-cheat or online features.

### Build from source

```bash
git clone https://github.com/juneszxdecv/Protonphantom.git
cd Protonphantom
python3 -m compileall -q proton_phantom
./build-release.sh
```

The build downloads the AppImage tooling and, when needed, prepares a local APT environment without `sudo`. You can also download the source ZIP instead of cloning the repository. Output is written to `dist/github-release-v0.6.0/` with the AppImage, source archive, checksums and release notes.

The AppImage is portable for x86_64 Linux PCs, including Steam Deck. Linux ARM64 and compatibility with every game or distribution aren't guaranteed.

## Licença / License

[MIT](LICENSE). Consulte também [avisos de terceiros](packaging/THIRD_PARTY_NOTICES.md).
