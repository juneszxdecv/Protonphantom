# Proton Phantom 0.12.0 — Atualizações com escolha

## Português

O Proton Phantom agora pode avisar sobre uma nova release publicada no GitHub e baixar o AppImage depois da sua autorização. O projeto continua **gratuito e open source sob licença MIT**.

### Novidades

- Verificação opcional da release pública mais recente ao abrir o aplicativo.
- Aviso com versão atual, nova versão e notas da release.
- Nenhum download começa antes de clicar em **Baixar atualização**.
- Download com tamanho, checksum SHA-256 e assinatura ELF do AppImage verificados.
- A nova versão é salva como um arquivo separado; o AppImage em execução nunca é substituído.
- Se a versão já estiver baixada e o checksum estiver correto, nenhum novo download é feito.
- Cancelamento sem instalação e opção de abrir a pasta somente depois da conclusão.
- Preferência para desativar o aviso e botão de verificação manual nas Configurações.
- Interface em português e inglês.

### Importante para a primeira versão

**Instalações antigas que não possuem este verificador não podem receber o aviso retroativamente.** Quem baixou a primeira release precisa baixar manualmente uma versão com o recurso uma vez. Depois disso, as próximas releases poderão ser anunciadas pelo app.

### Arquivos da release

- `Proton-Phantom-0.12.0-x86_64.AppImage`: aplicativo completo e gratuito.
- `Proton-Phantom-0.12.0-source.zip`: código-fonte com a licença MIT.
- Arquivos `.sha256` para verificar os downloads com `sha256sum -c NOME.sha256`.

### Como usar

```bash
chmod +x Proton-Phantom-0.12.0-x86_64.AppImage
./Proton-Phantom-0.12.0-x86_64.AppImage
```

Sem FUSE, use `./Proton-Phantom-0.12.0-x86_64.AppImage --appimage-extract-and-run`.

Para revisar a preferência ou procurar manualmente, abra **Configurações → Privacidade**.

### Limites importantes

- A verificação precisa de internet, mas uma falha de conexão não impede o uso do app.
- A consulta envia somente uma requisição ao repositório público do projeto, sem perfis ou arquivos.
- O checksum confirma integridade conforme a release publicada; não substitui a necessidade de confiar no repositório oficial.
- O download não abre nem instala a nova versão automaticamente.
- Pacote para Linux x86_64, incluindo Steam Deck. Não há pacote ARM64.

## English

Proton Phantom can now announce a new GitHub release and download its AppImage after your approval. The project remains **free and open source under the MIT license**.

### What's new

- Optional check for the latest public release on startup.
- Notification with current version, new version and release notes.
- No download starts before selecting **Download update**.
- Download size, SHA-256 checksum and AppImage ELF signature are verified.
- The new version is saved separately; the running AppImage is never replaced.
- If the version is already downloaded with the correct checksum, no new download is made.
- Cancellation without installation and an optional Open folder action after completion.
- A preference to disable notifications and a manual check button in Settings.
- Portuguese and English interface.

### Important for the first version

**Older installations without this checker can't receive notifications retroactively.** Users of the first release need to manually download a version with this feature once. Later releases can then be announced by the app.

### Release files

- `Proton-Phantom-0.12.0-x86_64.AppImage`: the complete, free application.
- `Proton-Phantom-0.12.0-source.zip`: source code under the MIT license.
- `.sha256` files to verify downloads with `sha256sum -c NAME.sha256`.

Run with `chmod +x Proton-Phantom-0.12.0-x86_64.AppImage` and then open it. If FUSE isn't available, add `--appimage-extract-and-run`.

To review the preference or check manually, open **Settings → Privacy**.

### Important limitations

- Checking requires internet, but a connection failure doesn't prevent app use.
- The check sends only a request to the project's public repository, without profiles or files.
- The checksum confirms integrity against the published release; trusting the official repository is still required.
- The download doesn't open or install the new version automatically.
- The package supports x86_64 Linux, including Steam Deck. No ARM64 package is provided.
