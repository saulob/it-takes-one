# It Takes One v0.2.0 - Linux and Steam Deck Support

**Play It Takes Two on your own, now on Linux and Steam Deck too (experimental).**

It Takes One is a free, open source solo campaign mod for It Takes Two on PC. Choose May or Cody, switch whenever you need to, and
play through the adventure with an automated companion that takes care of the other side of puzzles, platforming, combat and
cooperative challenges.

> **You need your own copy of It Takes Two, already installed.** No game files are included.

[Source code on GitHub](https://github.com/saulob/it-takes-one) · [Nexus Mods](https://www.nexusmods.com/ittakestwo/mods/25)

## ✨ What's new

- **Native Linux launcher**
- **Linux AppImage**: one file with everything the launcher needs
- **Experimental Steam Deck support**
- **Proton integration**: the game runs through the Proton version you chose in Steam
- **Improved vacuum puzzle** in The Shed
- **Improved companion assistance** with the vacuum hose
- **Controller support for bug report capture**, with **Capture Bug Report** in the Mod Menu
- **Improved bug report diagnostics**, with a clearer confirmation in the game
- **Improved startup reliability**: the launcher watches the start of the game and says why when it closes early
- **Automatic updates**, now also for the Linux AppImage

## 🐧 Linux and Steam Deck

The main addition of this version ([issue #1](https://github.com/saulob/it-takes-one/issues/1)). The launcher is a native Linux
program; It Takes Two itself is still the Windows game and runs through Steam's Proton.

- One **AppImage** that brings its own Python: nothing to install in the system
- Finds the game in Steam, in the **Flatpak** version of Steam and in additional Steam libraries, also on other drives and memory
  cards; any other copy can be selected by hand
- Uses the Proton version you chose for the game in Steam, official or GE-Proton
- Gives the mod a **Proton prefix of its own**, so its saves and settings stay apart from your original ones
- **Controller navigation** in the launcher, and support for Gamescope and the Steam Deck's Gaming Mode
- Updates its own AppImage from inside the launcher
- Watches the start of the game, says why when it closes early, and adds Linux facts to bug reports

**This support is experimental.** It is checked by automated tests, but it has not yet been confirmed in play on a real Linux PC or
a Steam Deck, and it is not certified by Valve. Not every distribution, graphics card or Proton version will work. Your feedback is
what moves it forward.

## 🎮 Gameplay improvements

The vacuum puzzle in **The Shed** ([issue #2](https://github.com/saulob/it-takes-one/issues/2)):

- The moving platform first stops where a double jump reaches it, and completes its rise once you stand on it
- The companion helps better with the hose, and aims it more accurately
- If you miss the platform or fall off, it waits for you at the reachable height again, so the puzzle goes on

The new way across was confirmed in play on Windows.

## 🐞 Bug fixes

- The vacuum platform in The Shed could be too high to reach
- The companion's aim of the vacuum hose was unreliable
- Some details of in-game bug reports came out empty

## 🛠️ Mod Menu and bug reports

Capture a problem at the moment it happens:

| Action | Keyboard | Xbox | PlayStation |
| --- | --- | --- | --- |
| Open Mod Menu | F10 | Hold LS + RS | Hold L3 + R3 |
| Recall Companion | F6 | LB | L1 |
| Switch Character | F7 | View | Touchpad |
| Assist Puzzle | — | LB + View | L1 + Touchpad |
| Bug Report | F5 | Mod Menu | Mod Menu |

- Press **F5**, or choose **Capture Bug Report** in the Mod Menu. The menu closes before the screenshot is taken. If you opened it
  over the pause menu, close the pause menu first
- A message in the game, sized to fit its text, shows the report's ID or why it could not be captured
- Reports say more about what was happening, with the newest events of the session first

A capture stays **on your PC**. Nothing is sent until you open **Bug Report** in the launcher, preview the report and click
**Send report**.

## 📦 Installation

**Windows x64**

1. Download `ItTakesOne-v0.2.0-windows-x64.zip`
2. Extract it into a writable folder, outside the game folder and with a short path (64 characters at most)
3. Run `it_takes_one.exe`
4. Click **Detect Steam**, or select your game folder
5. Click **Install Mod**, then **PLAY**

The programs are not code-signed: if SmartScreen warns, choose **More info**, then **Run anyway**.

**Linux x86_64 (experimental)**

1. Install It Takes Two with Steam, start it once from there, then close it. This also installs Proton and what it needs
2. Download `ItTakesOne-v0.2.0-x86_64.AppImage` into a folder of your own
3. Allow it to run as a program in its **Properties**, or use `chmod +x ItTakesOne-v0.2.0-x86_64.AppImage`
4. Open the AppImage itself, not through Proton. Click **Detect Steam** or select your game folder, then **Install Mod** and **PLAY**.
   Keep Steam open

You need glibc 2.31 or newer (such as Ubuntu 20.04 or later).

**Steam Deck (experimental)**

1. In **Desktop Mode**, follow the Linux steps up to **Install Mod**
2. In Steam, choose **Games > Add a Non-Steam Game to My Library** and pick the AppImage. Leave Proton off for this entry
3. Start it from your library in **Gaming Mode**

More details are in the [README](https://github.com/saulob/it-takes-one/blob/v0.2.0/README.md#linux-experimental).

## 🔄 Updating from v0.1.0

On Windows, open your It Takes One, click **UPDATE NOW** and then **RESTART TO UPDATE**. Close the game first. Your saves,
settings, reports, logs and chosen game folder stay as they are, and the next **PLAY** brings the new mod files into the game.

If you ran the Windows launcher of v0.1.0 through Proton on Linux, use the AppImage instead.

## ✅ Game compatibility

| Version | Status |
| --- | --- |
| Steam build 26237470 | Supported |
| Version 1.0.0.4 (May 2024) | Supported |
| Version 1.0.0.4 (December 2022) | Supported |
| Version 1.0.0.2 (April 2021) | Supported |
| Version 1.0.0.1 (March 2021) | Supported |

Automated compatibility checks were performed across these five versions. That is not a full playthrough of each one.

## ⬇️ Downloads

| File | For | Size |
| --- | --- | --- |
| `ItTakesOne-v0.2.0-windows-x64.zip` | Windows x64 | 17.60 MiB (18,453,461 bytes) |
| `ItTakesOne-v0.2.0-windows-x64.zip.sha256` | Checksum of the ZIP | |
| `ItTakesOne-v0.2.0-x86_64.AppImage` | Linux x86_64 and Steam Deck (experimental) | 17.56 MiB (18,409,792 bytes) |
| `ItTakesOne-v0.2.0-x86_64.AppImage.sha256` | Checksum of the AppImage | |

## 🔐 File verification

`ItTakesOne-v0.2.0-windows-x64.zip`

```
711af9811eab6fef80d8415de40812d3228be3680d3523c637c7de3e54a9f13c
```

VirusTotal: [No security vendors flagged this file](https://www.virustotal.com/gui/file/711af9811eab6fef80d8415de40812d3228be3680d3523c637c7de3e54a9f13c?nocache=1)

`ItTakesOne-v0.2.0-x86_64.AppImage`

```
efdea991e22d45a981e55b3a91fd365eef823dea1adfb349abfdfd80ad5cbb5a
```

VirusTotal: [No security vendors flagged this file](https://www.virustotal.com/gui/file/efdea991e22d45a981e55b3a91fd365eef823dea1adfb349abfdfd80ad5cbb5a?nocache=1)

Download only from this repository's Releases page. A VirusTotal result is one more signal, not a guarantee of safety.

## ⚠️ Known limitations

- Linux and Steam Deck support is experimental, and Faster startup has not been confirmed in the game there
- An exit of the game about 20 seconds after its start, reported with the Windows launcher running inside Proton
  ([issue #1](https://github.com/saulob/it-takes-one/issues/1)), has not been explained. If the game closes early, send a bug report
- Some cooperative sequences may still need character switching, companion recall or manual help
- Some camera transitions and scripted sequences may behave unexpectedly
- Compatibility may vary between game versions
- Online multiplayer is not available while playing with the mod
- The game window may stay black for a moment while loading, longer on a slow disk
- A game set to run as administrator is not started on Windows; the launcher shows how to turn that off
- The mod's saves are not in the Steam Cloud

## ❤️ Support the project

This is a free, independent project developed in my spare time. If you enjoy It Takes One and would like to support its
continued development, you can [sponsor my work on GitHub](https://github.com/sponsors/saulob).

Thank you to everyone who plays, contributes and sends feedback.

## Credits and license

Built with the [TRG Launcher](https://github.com/TekRantGaming/trg-launcher), Dear ImGui, SDL3, LLVM, mingw-w64, Python, miniz and
the DejaVu fonts, and packaged with AppImage on Linux. See the
[full credits and licenses](https://github.com/saulob/it-takes-one/blob/v0.2.0/README.md#credits-and-licenses); the license texts
ship with each download.

The original code of the program is licensed under
[GPL-2.0-or-later](https://github.com/saulob/it-takes-one/blob/v0.2.0/LICENSE). Third-party components keep their own licenses;
the game and its assets are not covered.

It Takes One is an independent fan-made modification and is not affiliated with or endorsed by Hazelight Studios or
Electronic Arts. It Takes Two and its characters belong to their respective owners. A separately installed copy of It Takes Two
is required. No original game files are included.
