# Third-party notices / Avisos de terceiros

## lsfg-vk 1.0.0

Proton Phantom can download the optional frame-generation component lsfg-vk 1.0.0, only after user authorization. The binary is downloaded separately from the official release and is not bundled into the AppImage.

- Project and source: https://github.com/PancakeTAS/lsfg-vk/tree/v1.0.0
- Release: https://github.com/PancakeTAS/lsfg-vk/releases/tag/v1.0.0
- License: MIT, Copyright (c) 2025 lsfg-vk
- SHA-256 checked before installation: `af5ee1626d9543349245520689da107c3ebc5ef3755086441fbb854173b8e096`

The complete MIT license is included in `proton_phantom/assets/lsfg-vk-LICENSE.txt` and next to the downloaded component.

Proton Phantom does not include or download lsfg-vk v2, whose current license is different. No code or assets from the newer version are used.

---

O Proton Phantom pode baixar o componente opcional de frame generation lsfg-vk 1.0.0 somente após autorização do usuário. O binário é obtido separadamente na versão oficial e não acompanha o AppImage.

A licença MIT completa está incluída no aplicativo e junto ao componente baixado. O Proton Phantom não inclui nem baixa o lsfg-vk v2, cuja licença atual é diferente.


## MangoHud

MangoHud is downloaded separately from its official releases after user authorization. It is not bundled into the AppImage. Package contents, native-library availability and release checksums are validated before activation, and the upstream license is preserved beside the downloaded tool. MangoHud log uploads are disabled by Proton Phantom.

- Project and source: https://github.com/flightlessmango/MangoHud
- Releases: https://github.com/flightlessmango/MangoHud/releases
- License: MIT, https://github.com/flightlessmango/MangoHud/blob/master/LICENSE
- Version validated with Proton Phantom: 0.8.4
- Validated 0.8.4 package SHA-256: `aa0b2a009552f5e7c50baabf361267a79ea5e5c0fea440786f3b202d51f57753`

O MangoHud é baixado separadamente da release oficial após autorização do usuário e não acompanha o AppImage. A licença original é preservada junto à ferramenta, e o envio de logs é desativado pelo Proton Phantom.

## Community runners

The following components are downloaded separately from their official releases, only after user authorization. Their archives and license notices are preserved.

- Proton-GE: https://github.com/GloriousEggroll/proton-ge-custom
- Proton-CachyOS: https://github.com/CachyOS/proton-cachyos
- Wine-GE: https://github.com/GloriousEggroll/wine-ge-custom

Proton Phantom does not bundle those runner binaries in the AppImage. For Wine-GE, it generates a small compatibility wrapper and a `compatibilitytool.vdf`, because the official package doesn't provide a Steam manifest. The original Wine-GE binaries are not modified.

## Gamescope

Gamescope is an optional external dependency for external FSR. Proton Phantom does not bundle, download or install it automatically.

- Project and source: https://github.com/ValveSoftware/gamescope
- License: https://github.com/ValveSoftware/gamescope/blob/master/LICENSE

O Gamescope é uma dependência externa opcional para o FSR externo. O Proton Phantom não o inclui, baixa nem instala automaticamente.

## Winetricks

Winetricks is downloaded from the official repository and verified using the GitHub blob hash. It is licensed under LGPL-2.1.

- Project: https://github.com/Winetricks/winetricks
- License: https://github.com/Winetricks/winetricks/blob/master/LICENSE

## AreWeAntiCheatYet

The public compatibility catalog is downloaded from https://areweanticheatyet.com/ and https://github.com/Starz0r/AreWeAntiCheatYet. No account, credentials or personal game data are sent.

---

Os runners são baixados separadamente das releases oficiais após autorização do usuário, com seus avisos de licença preservados. O Winetricks é obtido do repositório oficial sob LGPL-2.1. O catálogo público de anti-cheat não exige conta nem recebe dados pessoais.
