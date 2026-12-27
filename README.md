<div align="center">

# It Takes One - Solo Campaign Mod

### Experience It Takes Two on your own with an automated companion, character switching, puzzle assistance, fullscreen camera adaptations and a dedicated launcher, on Windows and, experimentally, on Linux and Steam Deck

[![Latest release](https://img.shields.io/github/v/release/saulob/it-takes-one?style=for-the-badge&label=release&color=b8321f&labelColor=542719&include_prereleases&cacheSeconds=300)](https://github.com/saulob/it-takes-one/releases/latest)
[![Windows downloads](https://img.shields.io/github/downloads/saulob/it-takes-one/ItTakesOne-v0.2.0-windows-x64.zip?displayAssetName=false&style=for-the-badge&label=Windows%20v0.2.0%20downloads&color=b8321f&labelColor=542719&cacheSeconds=300)](https://github.com/saulob/it-takes-one/releases)
[![Linux downloads](https://img.shields.io/github/downloads/saulob/it-takes-one/ItTakesOne-v0.2.0-x86_64.AppImage?displayAssetName=false&style=for-the-badge&label=Linux%20v0.2.0%20downloads&color=b8321f&labelColor=542719&cacheSeconds=300)](https://github.com/saulob/it-takes-one/releases)
![Platforms](https://img.shields.io/badge/platforms-Windows%20x64%20%7C%20Linux%20Experimental%20%7C%20Steam%20Deck%20Experimental-b8321f?style=for-the-badge&labelColor=542719)

<sub><b>It Takes Two must be installed separately.</b> This free, unofficial mod uses your existing game installation, keeps its own saves and leaves your original game files unchanged. No original game files are included.</sub>

</div>

<p align="center">
  <img src="mod/textures/title_logo.png" width="640" alt="It Takes One logo">
</p>

<p align="center">
  <a href="#download">Download</a> ·
  <a href="#installing">Installing</a> ·
  <a href="#linux-experimental">Linux</a> ·
  <a href="#steam-deck-experimental">Steam Deck</a> ·
  <a href="#controls">Controls</a> ·
  <a href="#mod-menu">Mod Menu</a> ·
  <a href="#game-compatibility">Compatibility</a> ·
  <a href="#bug-report">Bug Report</a> ·
  <a href="#sponsoring">Sponsor</a>
</p>

## Features

- **Solo campaign**: play It Takes Two by yourself, as Cody or May, with its cooperative puzzles, platforming, combat and boss
  fights adapted for one player
- **Automated companion**: the other character follows you, takes the other side of cooperative interactions, fights beside you
  and catches up when it falls behind
- **Character switching**: take control of the other character whenever you like
- **Puzzle assistance**: ask the companion to do its part of the current puzzle
- **Camera adaptations**: the whole screen for the character you control, with dynamic and shared cameras where a sequence needs them
- **Companion recall**: bring the companion to you, or make it let go of what it holds
- **Built-in Mod Menu**: optional movement and player settings, all off by default
- **Dedicated launcher**: install, reinstall, remove and play, with keyboard, mouse or controller, on Windows and, experimentally, as
  a native program on Linux and Steam Deck
- **Automatic game detection**: finds the Steam copy and recognizes the game version
- **Linux and Steam Deck (experimental)**: one AppImage with its own Python, Steam and Proton detection, saves kept apart and controller navigation
- **Faster startup**: the launcher prepares the mod's scripts once, so the game does not have to at every start
- **Separate save files**: your original saves are never changed by the mod
- **Automatic updates**: new versions are installed from inside the launcher
- **Built-in bug reporting**: capture a problem in the game with F5 or from the Mod Menu, preview the report, send it and
  follow the developer's replies

## What you need

- Windows 10 or 11, 64-bit (x64)
- Or, experimentally, 64-bit x86 Linux with glibc 2.31 or newer (such as Ubuntu 20.04 or later) or a Steam Deck, with Steam and Proton
- A full installation of It Takes Two for PC
- About 200 MB free, plus about 2.5 GB for a few minutes while the game is prepared. Linux needs about 800 MB more for the mod's own
  Proton folder

No Python or development tools are needed. The mod uses your existing game installation without copying it.

## Download

### [Download the latest release](https://github.com/saulob/it-takes-one/releases/latest)

| Your system | File to download | Then follow |
|---|---|---|
| Windows x64 | `ItTakesOne-v<version>-windows-x64.zip` | [Installing](#installing) |
| Linux x86_64 (experimental) | `ItTakesOne-v<version>-x86_64.AppImage` | [Linux](#linux-experimental) |
| Steam Deck (experimental) | `ItTakesOne-v<version>-x86_64.AppImage` | [Steam Deck](#steam-deck-experimental) |

The `.sha256` file beside each download holds its checksum. Every version and its notes are on the
[Releases](https://github.com/saulob/it-takes-one/releases) page. Download only from there.

## Screenshots

<img width="1578" height="886" alt="2026-12-24_19-23" src="https://github.com/user-attachments/assets/6ec3f6e0-2f4d-41df-8989-2c134a05ea59" />

<img width="1582" height="890" alt="2026-12-24_19-24_1" src="https://github.com/user-attachments/assets/db2b19ea-d605-49b1-8efe-50249cf788a6" />

<img width="1585" height="872" alt="2026-12-24_19-24" src="https://github.com/user-attachments/assets/c66bf8d3-42e0-413d-a4b8-cab59acbdd90" />

## Installing

These steps are for Windows. For the others, see [Linux](#linux-experimental) and [Steam Deck](#steam-deck-experimental).

1. Extract the ZIP into a writable folder, outside the game folder and with a short path (64 characters at most). Do not use
   `Program Files`
2. Open It Takes One (`it_takes_one.exe`)
3. Click **Detect Steam**, or select your It Takes Two game folder
4. Click **Install Mod**
5. Click **PLAY**

The programs are not code-signed: if Windows SmartScreen warns, choose **More info**, then **Run anyway**.

Start the game from It Takes One to play with the mod. Starting it the usual way still starts the original game.

It Takes One stays open until the game's window appears, then minimizes itself. While the game loads, its window can stay black
and not answer clicks for a moment, longer on a slow disk. If it never reaches the title screen, close the game and make a bug
report. Closing It Takes One while you play does not close the game.

### Your game and the mod

The Play page shows three things:

| Area | What it is for |
|---|---|
| Active Game Installation | The copy of the game that **PLAY** starts. **Change...** selects another one |
| Steam Installation | **Detect Steam** finds the Steam copy and **Use Steam Version** moves the mod to it |
| Mod Installation | The mod's version and folder, with **Open Folder**, **Reinstall...** and **Uninstall...** |

Changing the game or reinstalling the mod keeps your saves and settings. After an update of It Takes One that brings newer mod
files, or an update of the game, the next **PLAY** adapts the mod by itself.

**To remove the mod,** choose **Uninstall...**. Only the mod's own files are deleted. Your game, saves and settings stay, and
**Install Mod** brings the mod back without a download. To remove everything, uninstall first and then delete the It Takes One
folder; that also deletes the mod's saves.

### Administrator permission required

Some copies are set to run as administrator. It Takes One does not start the game that way, because the mod's saves would no
longer be kept apart from your original ones. Turn the setting off:

1. Right-click `ItTakesTwo.exe`. **Open Game Folder** in the launcher shows it.
2. Select **Properties**.
3. Open the **Compatibility** tab.
4. Uncheck **Run this program as an administrator**. If the launcher asks for it, do the same under **Change settings for all
   users**.
5. Click **Apply** and **OK**, then **Try Again**.

The launcher changes no Windows setting. You can also use another copy of the game, such as the Steam version.

## Linux (Experimental)

The launcher is a native Linux program in one AppImage file. It needs no Wine, Python or other package. It Takes Two itself is still the
Windows game and runs through Steam's Proton. This support is checked by automated tests, but it has not yet been confirmed in play on
real Linux PCs. Please send a [bug report](#bug-report) with what you find.

1. Install It Takes Two with Steam and start it once from there. This installs Proton and what it needs. Then close the game.
2. Put the AppImage in a folder of your own, such as one in your home folder.
3. Make it executable: right-click it and allow it to run as a program in **Properties**, or use a terminal:

   ```sh
   chmod +x ItTakesOne-v*-x86_64.AppImage
   ```

4. Open the AppImage itself, not through Proton. Click **Detect Steam** or select your It Takes Two game folder, then
   **Install Mod** and **PLAY**. Keep Steam open.

- **Steam**: the system's own Steam and the Flatpak version are searched, with every library Steam knows, also on other drives and
  memory cards. Any other copy can be selected by hand.
- **Proton**: the game needs Proton and the Steam Linux Runtime that this Proton asks for, both installed by Steam. The launcher
  uses the version you chose for the game in Steam (**Properties > Compatibility**), official or GE-Proton. It never changes that
  choice, and says so when that version is not installed.
- **Separate from Steam's own Proton folder**: the mod runs in a Proton folder of its own, so your original saves stay untouched. It is
  made at the first installation. Launch options you typed in Steam are not used.
- **Your files**: saves, settings and logs are in a folder named `ItTakesOne` beside the AppImage. When the AppImage is somewhere that
  cannot be written, they are in `~/.local/share/ItTakesOne`. Move the AppImage and that folder together.

## Steam Deck (Experimental)

The same AppImage is meant for the Steam Deck and other SteamOS devices. It has not been tested on a real Steam Deck yet.

1. Switch to **Desktop Mode** and follow the [Linux steps](#linux-experimental) up to **Install Mod**.
2. In Steam, still in Desktop Mode, choose **Games > Add a Non-Steam Game to My Library**, select **Browse** and pick the AppImage.
3. Return to **Gaming Mode** and start It Takes One from your library, under **Non-Steam**. Leave Proton off for this entry: the
   launcher is a Linux program and starts the game with Proton by itself.

The whole launcher can be used with the controls: move with the D-pad, choose with A, go back with B and press the main button, such as
**PLAY**, with Start. In the game, use the Xbox column of the [controls](#controls); LS and RS are pressed as L3 and R3.

## Playing solo

With the mod, the main menu has no **Play Online**. Start your solo game with **Play Local**.

The companion does its part by itself: it holds, mirrors or completes your action. It never finishes your part for you, and it
should never block your progress. Cutscenes can be skipped with one button.

- A character you switch away from at a puzzle step stays there. Recall Companion brings them back.
- When a puzzle has two handles, levers or sides, take one and the companion takes the other.
- Clock tower gate and moving walls: climb, or hold a wall, and the companion does the other part.
- Snow Globe: switch freely. Whoever stands on a magnet platform or holds a magnet stays that way.
- Garden mole tunnels: you still have to sneak, and the companion is silent. As May, stay inside Cody's bush. As Cody, May walks
  under you.
- Chases: if you die, the chase restarts from its last checkpoint. In the Attic's microphone chase, press the grapple in both
  falls.
- Light room: as May, keep one light ahead of Cody and charge the panels with the other.
- Final show: you make every walk, and control passes to the next character by itself. At the very end, hold the interaction
  button.

## Campaign

The adaptations cover all seven chapters:

1. The Shed
2. The Tree
3. Rose's Room
4. Cuckoo Clock
5. Snow Globe
6. Garden
7. The Attic

Not every possible situation has been checked in play. If something blocks you, make a [bug report](#bug-report).

## Controls

| Action | Keyboard | Xbox | PlayStation |
|---|---|---|---|
| Open Mod Menu | F10 | Hold LS + RS | Hold L3 + R3 |
| Recall Companion | F6 | LB | L1 |
| Switch Character | F7 | View | Touchpad |
| Assist Puzzle | | LB + View | L1 + Touchpad |
| Bug Report | F5 | Mod Menu | Mod Menu |

- **Recall Companion:** tap to bring the companion to you. Hold for one second to make it only let go of what it holds.
- **Assist Puzzle:** hold the recall button, then press the switch button. A short message says what the companion does, or why
  nothing applies.
- **D-pad** (arrow keys): steers what the companion is operating, such as a hose end, a piston or a valve.
- **Spaced Out:** as May, RT flips her gravity boots. As Cody, D-pad up flips May's.
- **Stuck?** Hold Find Other Player and Crouch for three seconds to ask the companion for help.

The keyboard also works while a controller is in use.

## Mod Menu

The **MOD MENU** pauses the game. Open it with the shortcut above or from the pause menu.

| Section | Options |
|---|---|
| Action shortcuts | Recall Companion, Switch Character and Assist Puzzle, shown for reference, and Capture Bug Report |
| Movement | Infinite Jump, Jump Height, Air Dash Multiplier, Movement Speed, Walk Through Walls (No Clip), Infinite Spinner Flight (Hopscotch), Disable Mole Detection (Garden) |
| Player | Infinite Health, Damage Multiplier, No Spell Cooldown (Dungeon Crawler), Fast Ultimate Recharge (Dungeon Crawler) |
| General | Reset to Defaults, Close Menu |

Every option starts off, or at 1x, each time the game starts. Infinite Health does not prevent scripted deaths.

## Game compatibility

| Version | Status |
|---|---|
| Steam build 26237470 | Supported |
| Version 1.0.0.4 (May 2024) | Supported |
| Version 1.0.0.4 (December 2022) | Supported |
| Version 1.0.0.2 (April 2021) | Supported |
| Version 1.0.0.1 (March 2021) | Supported |

Other versions install when the mod's changes fit their files. When they do not, nothing is installed and a bug report has the
details.

## Saves and settings

Everything the mod writes stays in the It Takes One folder: saves and settings in `user`, logs in `logs`. You can move the whole
folder. On Linux it is the `ItTakesOne` folder [beside the AppImage](#linux-experimental). **About** has buttons that open the mod, save, game and logs folders.

The mod uses its own saves. The first installation copies your original saves and settings there; after that, neither side
changes the other. The mod's saves are not in the Steam Cloud.

The saves are backed up to `logs\save_backups` before every session. If you move to an older game version and a save does not load
there, copy a backup back into `user\AppData\Local\ItTakesTwo`.

## Faster startup

The installation also prepares the mod's scripts. It Takes Two does this work in the background, without a window or sound, in a
few minutes. After an update, the next **PLAY** does it once more. For that time it needs about 2.5 GB more free space. With less
space, or with a copy of the game that does not support it, the mod works the same and the game prepares its scripts while it
starts.

## Automatic updates

It Takes One looks for a new release on GitHub each time it opens. When there is one, a box at the top right shows its version and
a link to the release notes:

1. Click **UPDATE NOW**. The download is checked before anything is changed.
2. Click **RESTART TO UPDATE**. The launcher closes, installs the new version and opens again. Close the game first.

You can keep playing without updating. Your saves, settings, reports, logs and the chosen game folder stay as they are. If a file
cannot be replaced or the new version cannot be opened, the previous one is put back by itself, and the launcher says so.

On Linux the new AppImage takes the place and the name of the one you opened, and `ItTakesOne` is not touched. If it is on a disk or in a
folder that cannot be written, the launcher says so; move it to a folder of your own.

**If an update was interrupted on Windows,** for instance by a power cut, open It Takes One again: it puts the previous version back first. If
the launcher does not open, open `trg-updater.exe` in its folder once, which does the same. If neither helps, download the release
and extract it over the It Takes One folder, keeping `user` and `logs`. What happened is in `logs\launcher_window.log`.

## Bug Report

Capture the problem in the game at the moment it happens if you can: press **F5**, or open the **Mod Menu** and choose
**Capture Bug Report** with the keyboard, the mouse or a controller. The menu closes first, so the screenshot shows the game;
when you opened it over the pause menu, close the pause menu first. A short
message confirms it with the report's ID, or says why it was not possible. It saves the chapter, checkpoint and puzzle you are in,
only on your PC. Then open **Bug Report** in It Takes One:

1. **Report the problem.** Say what you were doing, what went wrong and whether it happens every time.
2. **Choose one game log.** The newest is at the top. An F5 report of that session can go with it.
3. **Preview what will be sent.** It shows the whole report.
4. **Send.** You get a report ID.

A report has your description, the chosen log, versions and basic facts about your PC. Names, private folders, addresses and
passwords are taken out before anything leaves your PC. This is automatic and may miss something, so look at the preview. Nothing is
sent without pressing **Send report**, and saves and screenshots are never sent. After a crash you can also attach the crash
report. It is a binary file with parts of the game's memory, which cannot be filtered, so it is off until you tick it.

**My reports**, below, shows the status of what you sent, the developer's replies and the version with the correction. When a
correction needs your test, answer **Yes, fixed** or **No, still happening**. The list is kept only on your PC.

You can also open an [issue on GitHub](https://github.com/saulob/it-takes-one/issues).

## Troubleshooting

| What happens | What to do |
|---|---|
| The game is not found | Click **Browse Game Folder** and choose the folder that contains `Nuts` |
| **Linux:** the AppImage does not open | Check that it is allowed to run. On a system without FUSE it unpacks itself, which takes a little longer |
| **Linux:** Proton or the Steam Linux Runtime is not installed | Start It Takes Two once from Steam, close it and try again |
| **Linux:** Steam is not running | Open Steam, then click **PLAY** again |
| **Linux:** the drive has no symbolic links | Put the AppImage on a Linux drive. Your game can stay where it is |
| **Linux:** the game closes before the title screen | Send a bug report with that session's log. It has the Proton version, how far the start got and how the game ended. Choosing another Proton version for the game in Steam can help |

If you used the Windows version of It Takes One through Proton before, use the AppImage instead. The launcher itself does not need Proton.

## Known limitations

- Some cooperative sequences may still need character switching, companion recall or manual help
- Some camera transitions and scripted sequences may behave unexpectedly
- Compatibility may vary between game versions
- Online multiplayer is not available while playing with the mod
- Linux and Steam Deck support is experimental, and Faster startup has not been confirmed in the game there
- The game window may stay black for a moment while loading, longer on a slow disk
- A game set to run as administrator is not started; see [Administrator permission required](#administrator-permission-required)
- The mod's saves are not in the Steam Cloud

## Building from source

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and, for the AppImage, [docs/LINUX.md](docs/LINUX.md). The sections of the campaign and their tests are listed in
[docs/CAMPAIGN_MATRIX.md](docs/CAMPAIGN_MATRIX.md).

## Sponsoring

It Takes One is a free, independent project developed in spare time. If you enjoy it and would like to support its continued
development, you can sponsor the developer on GitHub.

<p align="center">
  <a href="https://github.com/sponsors/saulob" target="_blank"><img src="https://img.shields.io/badge/GitHub%20Sponsors-Sponsor-EA4AAA?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="GitHub Sponsors"></a>
</p>

## Credits and licenses

| Component | Author | License |
|---|---|---|
| TRG Launcher | TekRantGaming | MIT |
| Dear ImGui | Omar Cornut | MIT |
| SDL3 | Sam Lantinga | Zlib |
| LLVM libraries | The LLVM Project | Apache 2.0 with LLVM exception |
| mingw-w64, winpthreads | mingw-w64 project | MIT and others |
| DejaVu fonts | DejaVu project | Bitstream Vera and public domain |
| Python | Python Software Foundation | PSF |
| miniz | Rich Geldreich | MIT |
| Heart icon | SVG Repo | CC0 |

The license texts ship with the program. The launcher is built with the
[TRG Launcher](https://github.com/TekRantGaming/trg-launcher).

## License

Original code in this project is licensed under the GNU General Public License v2.0 or later (GPL-2.0-or-later). See [LICENSE](LICENSE).

The bug reporting service in `server/it-takes-one-bug-reports` is licensed under GPL-2.0-only and is not part of the
distributed programs.

Third-party libraries and components remain subject to their respective licenses.

The original game and its assets remain the property of their respective owners and are not covered by this license.

## Disclaimer

It Takes One is an independent fan-made modification and is not affiliated with or endorsed by Hazelight Studios or Electronic
Arts. It Takes Two and its characters belong to their respective owners. A separately installed copy of It Takes Two is required.
No original game files are included.
