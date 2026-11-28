# Proton Phantom 0.6.0 — Edição comunitária

## Português

O Proton Phantom agora é **gratuito e open source sob licença MIT**, sem demo, edição paga, assinatura ou limite artificial de perfis.

### Novidades

- Download de Proton-GE, Proton-CachyOS e Wine-GE pelas APIs oficiais do GitHub.
- Verificação SHA-256/SHA-512 e extração com proteção contra caminhos e links inseguros.
- Instalação idempotente: versões já presentes não são baixadas novamente.
- Wrapper de compatibilidade para registrar o Wine-GE na Steam sem alterar seus binários.
- Winetricks por jogo com backup do prefixo, cancelamento e instalação automática do Wine-GE quando necessário.
- Sugestões de `vcrun2019`, `d3dcompiler_47`, `dotnet48` e `mf` em uma base local limitada.
- Detecção local e comunitária de EAC/BattlEye, com instalação dos runtimes oficiais quando houver suporte.
- Interface em português e inglês, opções gráficas por jogo e frame generation experimental.

### Arquivos da release

- `Proton-Phantom-0.6.0-x86_64.AppImage`: aplicativo completo e gratuito.
- `Proton-Phantom-0.6.0-source.zip`: código-fonte com a licença MIT.
- Arquivos `.sha256` para verificar os downloads com `sha256sum -c NOME.sha256`.

### Como usar

```bash
chmod +x Proton-Phantom-0.6.0-x86_64.AppImage
./Proton-Phantom-0.6.0-x86_64.AppImage
```

Sem FUSE, use `./Proton-Phantom-0.6.0-x86_64.AppImage --appimage-extract-and-run`.

### Limites

- PC Linux x86_64, incluindo Steam Deck. Não há pacote ARM64.
- A base de dependências é limitada; jogos desconhecidos exigem escolha manual.
- `dotnet48` pode demorar e exigir interação com o instalador do Windows.
- Anti-cheat não é contornado e o suporte pode mudar com atualizações.
- Frame generation é experimental, para jogos solo com Vulkan 64-bit. Não use com anti-cheat ou recursos on-line.

## English

Proton Phantom is now **free and open source under the MIT license**, with no demo, paid edition, subscription or artificial profile limits.

### What's new

- Proton-GE, Proton-CachyOS and Wine-GE downloads through official GitHub APIs.
- SHA-256/SHA-512 verification and safe archive extraction.
- Idempotent installation: existing versions aren't downloaded again.
- A compatibility wrapper registers Wine-GE with Steam without modifying its binaries.
- Per-game Winetricks packages with prefix backups, cancellation and automatic Wine-GE installation when needed.
- A limited local database for `vcrun2019`, `d3dcompiler_47`, `dotnet48` and `mf` suggestions.
- Local and community anti-cheat detection, with official runtimes when supported.
- Portuguese and English interface, per-game graphics options and experimental frame generation.

### Release files

- `Proton-Phantom-0.6.0-x86_64.AppImage`: the complete, free application.
- `Proton-Phantom-0.6.0-source.zip`: source code under the MIT license.
- `.sha256` files to verify downloads with `sha256sum -c NAME.sha256`.

Run with `chmod +x Proton-Phantom-0.6.0-x86_64.AppImage` and then open it. If FUSE isn't available, add `--appimage-extract-and-run`.

Requirements: an x86_64 Linux PC with Steam. Dependencies for unknown games must be selected manually. Anti-cheat is never bypassed. Frame generation is experimental and must not be used with anti-cheat or online features.
