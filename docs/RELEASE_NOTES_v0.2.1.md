# It Takes One v0.2.1 - Linux and Steam Deck Installation Fix

**A fix for the mod failing to install on Linux and Steam Deck.**

It Takes One is a free, open source solo campaign mod for It Takes Two on PC.

> **You need your own copy of It Takes Two, already installed.** No game files are included.

[Source code on GitHub](https://github.com/saulob/it-takes-one) · [Nexus Mods](https://www.nexusmods.com/ittakestwo/mods/25)

## 🐞 Fixed

- Fixed a mod installation failure on Linux and Steam Deck: **Could not install the mod. ConnectedHeightSplineComponent.as
  changed in this version of the game.** ([issue #1](https://github.com/saulob/it-takes-one/issues/1))
- Improved compatibility with case-sensitive filesystems
- Improved installation diagnostics: a missing, unreadable or duplicated game file is now told apart from a changed one, and bug
  reports about a failed installation include the game version and compatibility details
- Existing saves and settings are preserved

If the installation failed for you, update to v0.2.1 and click **Install Mod** again. You don't need to reinstall the game.

**Linux and Steam Deck are supported through the native AppImage.** Community testing confirmed Desktop Mode and Gaming Mode on Steam Deck. If you hear the game but see the launcher, press the STEAM button and switch to the game window. The full campaign has not yet been verified on Steam Deck. An exit of the game shortly after its start, reported earlier with the Windows launcher running
inside Proton, has not been explained and is not covered by this fix.

## 🔄 Updating

Open your It Takes One, click **UPDATE NOW** and then **RESTART TO UPDATE**. Close the game first. Your saves, settings, reports,
logs and chosen game folder stay as they are. If the launcher cannot update itself, download the new file below.

## ✅ Game compatibility

| Version | Status |
| --- | --- |
| Steam build 26237470 | Supported |
| Version 1.0.0.4 (May 2024) | Supported |
| Version 1.0.0.4 (December 2022) | Supported |
| Version 1.0.0.2 (April 2021) | Supported |
| Version 1.0.0.1 (March 2021) | Supported |

## ⬇️ Downloads

| File | For | Size |
| --- | --- | --- |
| `ItTakesOne-v0.2.1-windows-x64.zip` | Windows x64 | 17.60 MiB (18,456,196 bytes) |
| `ItTakesOne-v0.2.1-windows-x64.zip.sha256` | Checksum of the ZIP | |
| `ItTakesOne-v0.2.1-x86_64.AppImage` | Linux x86_64 and Steam Deck | 17.56 MiB (18,413,888 bytes) |
| `ItTakesOne-v0.2.1-x86_64.AppImage.sha256` | Checksum of the AppImage | |

## 🔐 File verification

`ItTakesOne-v0.2.1-windows-x64.zip`

```
1aef8c3d7f759f78e5559249a16c71fb98a49052b31217db4539404d0c7dfe8c
```

VirusTotal: [No security vendors flagged this file](https://www.virustotal.com/gui/file/1aef8c3d7f759f78e5559249a16c71fb98a49052b31217db4539404d0c7dfe8c?nocache=1)

`ItTakesOne-v0.2.1-x86_64.AppImage`

```
05d65eee2e01caa7c0046f0f9b0449379c05e7e55c1ee144cd968b2ba4d81431
```

VirusTotal: [View scan results](https://www.virustotal.com/gui/file/05d65eee2e01caa7c0046f0f9b0449379c05e7e55c1ee144cd968b2ba4d81431?nocache=1)

Download only from this repository's Releases page. A VirusTotal result is one more signal, not a guarantee of safety.

## Credits and license

See the [full credits and licenses](https://github.com/saulob/it-takes-one/blob/v0.2.1/README.md#credits-and-licenses). The
original code of the program is licensed under
[GPL-2.0-or-later](https://github.com/saulob/it-takes-one/blob/v0.2.1/LICENSE). It Takes One is an independent fan-made
modification and is not affiliated with or endorsed by Hazelight Studios or Electronic Arts.
