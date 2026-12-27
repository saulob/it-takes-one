# Architecture

## Fundamental rule

It Takes One is a single-player adaptation of It Takes Two, not an AI-controlled simulation of its original cooperative
gameplay. Cooperative complexity is simplified whenever possible, and the companion must never become an obstacle to the
player's progression.

A two-player contribution becomes one human action, in this order of preference: direct simplification of the mechanism,
a virtual contribution (the mechanism behaves as if the second player acted), an automatic complementary control, an
automatic sequence through the original events, and only then the physical companion.

* The companion holds, mirrors or complements the human's action through the original code path.
* No checkpoint skip, no completion of the human's part, no direct progression flag edit.
* A rule that needs both players dead, alive, in place or released is resolved through the game's own reset, respawn or
  game over.
* Contextual responsibilities come before following and regrouping, and a legitimate separation never triggers recovery.

## Repository

| Folder | Contents |
|---|---|
| `mod/Script` | The mod's AngelScript modules |
| `mod/patches`, `mod/variants` | Unified diffs of the original scripts, and their forms for other versions |
| `mod/manifest.json` | What is patched and added, with the SHA-256 of each original and result |
| `mod/catalogs`, `mod/textures`, `mod/input` | Shipped mechanism catalog, title screen images, input layer |
| `config` | Known versions, the game API the mod uses, compile offsets |
| `tools` | Launcher backend, installation, patching, logs, tests and build scripts |
| `launcher` | The window program for Windows and Linux; `launcher/updater` is its updater |
| `packaging/linux` | What the AppImage needs besides the program; see [LINUX.md](LINUX.md) |
| `tests` | Headless tests, run by `tools/test.ps1` |

No game file is distributed.

## Launcher

`launcher/` is the window (TRG Launcher, Dear ImGui and SDL3). `tools/launcher_backend.py` does the work, run by the
bundled Python, one process per command. Events are lines `@ito`, the event name and `key=value` fields, separated by
tabs. Exit codes: `0` ok, `1` failure, `2` usage, `4` cancelled.

Windows and Linux share the pages, the helper and the events. The parts that differ are in files of their own (`*_win32.cpp`,
`*_linux.cpp`, `*_posix.cpp`, `game_launch.py` and `proton.py`). This page describes Windows where the systems differ, and
[LINUX.md](LINUX.md) describes Linux: files, Steam and Proton, saves, updates, building and packaging.

| Command | Effect |
|---|---|
| `status` | Describes the installation from the launcher's own folder and, with nothing installed, names the version of the folder chosen last. The only command run when the window opens |
| `detect [--game G]` | Lists Steam's installs from its text files, or searches the chosen folder. With a mod installed, the Steam copy found is remembered in `user\launcher.json` |
| `install --game G [--steam] [--reinstall]` | Patches the originals the mod changes, builds the pak and puts it in place. `--steam`: `G` is the remembered Steam copy, forgotten when it is no longer there. `--reinstall`: the player asked for it again |
| `update` | The same for the installed game: newer mod files or a game update. Like `install`, it ends by preparing the scripts when they need it |
| `uninstall` | Removes the mod's pak, prepared scripts, installation state and caches; saves, settings, logs and the game stay |
| `play [--now]` | Checks the installation and runs one game session. When something has to be made first it fails with a `kind` (`unprepared`, `game_changed`, `damaged`), which the window answers with one `update` and `play --now` |
| `report-sources`, `report-prepare` | List the logs and build the report that the window shows. Nothing is sent |
| `report-send`, `report-dump` | Send exactly the report shown, and its crash report when the player chose it |
| `report-refresh`, `report-read`, `report-feedback`, `report-seen`, `report-forget` | The list under **My reports** |

### How the mod is loaded

The launcher starts `Nuts\Binaries\Win64\ItTakesTwo.exe` of the chosen game, from that folder, with the mod in one pak:

```
user\AppData\Local\ItTakesTwo\Saved\Paks\ItTakesOne_100_P.pak
```

* The engine also mounts paks from the saved folder, and a `_P` pak wins over the loose scripts. The number in the name
  puts it before the game's own patch paks (`_0_P`), which some versions have. The pak also holds the game's unchanged scripts,
  because the engine reads all of them at each start and thousands of small files are slow on a hard disk. Everything else is
  read from the game's folder, where the tools take each file from the pak the engine would take it from.
* `-UserDir`, `USERPROFILE`, `LOCALAPPDATA` and `APPDATA` point below `user`, so saves, settings, engine logs, crash
  reports and caches stay in the launcher's folder.
* `-as-ignore-precompiled-data` makes the game compile the scripts, as its `PrecompiledScript.Cache` only fits the unmodified
  ones. It is left out when prepared scripts are used.
* `SteamAppId` and `SteamGameId` are set as Steam sets them, so no file is written beside the executable.

The original game is only read. There is no copy, link, hook or patched binary.

### Installation

1. **Find the game.** `game_discovery.py` searches the chosen folder, then the folders around it. A copy is
   `ItTakesTwo.exe`, `Nuts\Script\Binds.Cache` and at least one pak. `steam_library.py` reads Steam's folder from the
   registry and its library files.
2. **Name the version.** The SHA-256 of `Binds.Cache` selects a profile of `config/profiles.json`.
3. **Check the fit.** The patches must apply, and the native functions and original scripts the mod uses must match
   `config/api_surface.json`.
4. **Build and swap.** `overlay.py` writes the new pak and state beside the old ones and swaps them with a journal. The
   next `install`, `update` or `play` undoes whatever was interrupted.

PLAY compares the size and time of the files the installation depends on (the patched originals, `Binds.Cache`,
`PrecompiledScript.Cache`, which changes with any script of the game, and the paks). When nothing changed it starts the game and writes nothing. Otherwise the `preparing` event and the log name the reason:
first installation, game installation changed, mod content changed, game content changed, missing or damaged overlay, or an
explicit reinstall. Mod changes are found by content (`compute_mod_digest`): one hash of what the scripts are made from and one of
the rest of `mod/` and the tools that make the pak. The version number is in neither, so a release that changes only the launcher
makes nothing again, and the pak names the first hash instead of a version. Only scripts whose
original or patch changed are patched again; the others come from the installed pak.

`uninstall` takes the pak with the mod's own name, and one with its earlier name only when the content proves it is the mod's. It
refuses while a program uses them. Files are moved to `user\.install` under the same journal and then deleted one by one, never a folder tree or through a link.
An interrupted removal is finished or undone by the next command.

What stops an installation or a start:

| Check | Why |
|---|---|
| The game's executable, scripts, bindings and a pak exist | There is nothing to install into or start without them |
| The launcher and game folders do not contain each other, and the launcher's folders hold no links | Writes must not reach the game |
| Launcher path of 64 characters at most | The mod's longest save name must fit the Windows path limit |
| Free space | An installation must not stop half way |
| Patches and API fit | A script that does not compile stops the game at start |
| A test process resolves the save folder below `user` | The original saves must not be written |
| The game is not already running (PLAY only) | One session owns the saves and logs |

### Prepared scripts

`fast_start.py` replaces the compilation at every start with one done ahead. The engine has a switch that compiles the scripts and
writes them as a new `PrecompiledScript.Cache` (`-as-generate-precompiled-data`). This is the last step of `install` and `update`;
the player has nothing to turn on. Searching for a game, choosing a folder and opening the launcher never run the engine.

1. A small temporary copy of the game is made in `user\.scripts`: the executable and loose files are copied, but no other program, the folder of the paks
   is a junction, and the installed mod's pak is added. The engine runs there as a commandlet without window, rendering or sound,
   in a process job with a time limit and a profile of its own.
2. `script_cache.py` completes the result. The executable contains native versions of the original scripts and, while it loads any
   cache, looks up every reference those use by the ids of the original cache. The missing ids are added as harmless entries, and
   the function GUIDs are changed so that no original native function replaces a script of the mod.
3. The finished cache is read back to its last byte. It must have every script of the game and the mod, no patched script in its
   original form, every native reference, and the mark of this preparation.
4. It is stored as `Saved\Paks\ItTakesOne_Scripts_100_P.pak`, with its state in `user\cache\angelscript\state.json`.

The state's key covers the executable's header, `Binds.Cache`, the compiled scripts and the format of the preparation. File times,
images, documentation and the launcher itself are not part of it. PLAY compares the key and the pak's size and time, and uses
`-as-ignore-precompiled-data` when they do not fit. The scripts of up to four other versions of the game stay in
`user\cache\angelscript\versions` and are taken back when that version is selected again.

The mod is installed and complete before this step, so none of its results stops the player:

| Result | What follows |
|---|---|
| Ready | Every start uses the scripts |
| The program's references cannot be read | Recorded as unsupported; the game compiles at each start |
| Failed | The reason is logged. The same scripts are not tried again until something they depend on changes or the player reinstalls |
| Not enough room | Tried at the first PLAY with enough room |
| Cancelled | Tried at the next PLAY |
| Cut short, such as by a power cut | Tried once more, then given up like a failure |

The mod reports in its first event which scripts it runs from (`scripts: prepared <id>` or `scripts: source`). The first text exists only inside the prepared scripts, so it proves that the engine loaded them.
A start that crashes or stays stuck before the mod speaks, or that reports other scripts, drops the prepared ones, and the next
start compiles them. A game the player ends while it starts counts only when it happens twice in a row; after a start that worked,
so does any failure.

### Starting the game window

The helper starts the executable with a normal, visible window and no option that skips the opening video. The launcher
(`handover.cpp`) waits for the first stable window of that process. Only while the launcher is still the window in front does it
bring the game forward, once; then it minimizes itself. After that it never touches the game's window or the focus, and nothing
is set to stay on top. The game's window does not answer Windows while the engine compiles the scripts.

### When Windows does not start the game

The launcher creates the process as the current user and never elevates it. The campaign saves are found through the
Windows Local AppData folder of the user's token, which `-UserDir` does not move, and an elevated start would not receive
the launcher's environment. On error 740, `start_diagnosis.py` reads, without changing anything, the executable's manifest
level, the compatibility layers of the current user and of all users, and `__COMPAT_LAYER`. With the compatibility setting
as the cause, the window shows the steps to turn it off. The session log has the method, folder, arguments, manifest level,
setting, Windows error and, for a created process, its id and the first signs of the engine and of the mod.

### Closing the launcher

| Open at that moment | What happens |
|---|---|
| Nothing, or a search or status check | The helper is stopped, because it changes nothing, and the window closes |
| An installation or update | The window asks. Cancelling undoes the work; after 15 seconds the helper finishes that by itself |
| A removal of the mod | The window waits for it, 15 seconds at most; then the helper finishes by itself |
| The game | Game and helper go on, so the saves and the session log are complete, and the window closes |

No program is ended by its name, and nothing the launcher did not start is touched. A step of the shutdown that takes more
than two seconds is named in `launcher_window.log` while it still runs. Neither the window nor the session waits for a program
that keeps a pipe of an ended process open; the session log names it.

### Updates

`launcher/updater` is the updater of the TRG launcher ports, taken from catherine-full-body-pc (banner from dragons-crown-pro-pc,
report of a failed update from odin-sphere-leifthrasir-pc). The window asks GitHub's API for the latest release once per opening, in
the background and without an account. Drafts, prereleases and equal or older versions are not offered.

| Step | What happens |
|---|---|
| Download | HTTPS and GitHub's hosts, also after redirects; the asset `ItTakesOne-v<version>-windows-x64.zip`, its size and its SHA-256 |
| Unpack, in `%TEMP%\ito-update-*` | Unsafe, repeated, linked or oversized entries and the player's paths are refused |
| Prepare | The files the launcher requires must be there; the list of files to install is written beside them |

**RESTART TO UPDATE** is refused while the game runs, the mod is being changed or a report is being sent. A copy of
`trg-updater.exe` outside the folder then does the rest, as the same user:

1. It waits for the launcher to end.
2. It writes the journal `trg-updater.pending`, copies every file it will change to a backup and replaces them. A file named in the
   installed `app\files.txt` that the new release no longer has is deleted, because the mod is compiled from every script in
   `app\mod`. A file in neither list is the player's and stays.
3. It compares what it wrote, removes the journal and starts the new launcher. If that cannot be started, the backup comes back.

A failure in any step puts the backup back and opens the previous version, which tells what happened and copies the helper's log into
`launcher_window.log`. After an interruption the next start hands over to the helper, which undoes the update; a recovery that fails
is marked in the journal and not repeated. A new version that starts and then fails is not rolled back.

### Pages

* **Play**: the installation steps before an installation. After it, the active game installation, the Steam installation and
  the mod installation, each with its own folder and actions.
* **Bug Report** and **About**, with the links to the mod, save and logs folders.
* The interface is drawn by SDL's 2D renderer: Direct3D 11 first, and the software renderer when it cannot be opened or its
  first frame fails. `launcher_window.log` has the requested and the selected renderer, GPU, hardware acceleration, VSync,
  reason for a fallback, window size and display scale. The launcher has no 3D scene.
* A frame is drawn when an event arrives and for half a second after it, 60 a second at most; idle windows draw twice a
  second and minimized ones not at all.
* Shortcuts, links and credits are in `launcher/src/info.h`; third-party license texts without a file in their sources
  are in `launcher/licenses`. TRG Launcher is MIT at the pinned commit and GPL-3.0 in later versions, so moving the pin
  is a license decision.

### Title screen logo

`mod/manifest.json` lists the title screen textures that get the mod's logo. `tools/title_screen.py` reads each one from
the player's paks and replaces only its pixels. A texture with another size or format stops the installation. After a
change to `assets/title_screen/it_takes_one_logo.png`, `python tools\make_title_logo.py` renews the images and manifest.

## Versions and patches

Patches are strict unified diffs. For an original the manifest knows, they apply at the recorded lines and the result
must have the recorded SHA-256. A patch whose original differs between versions has one form per original (`variants`),
chosen by content. Any other original is patched where the complete context of each hunk stands at exactly one place;
missing or repeated lines refuse it. An unknown version is therefore installed whenever everything fits.

For an unknown or incompatible version, `logs\game_version_NNN.log` records the version, patches applied and refused,
the lines each refused patch needs and finds, and the missing or changed functions. It has relative names only. To
support such a version:

1. `.\tools\test.ps1 -Game <folder> -Filter versions` checks patches, API, levels, title screen and installation.
2. `python tools\make_patches.py --game <folder> --work <edited scripts> --variant <name>` records the form of a different original.
3. Optional, to name it: a profile in `config/profiles.json`, then `python tools\make_api_surface.py <folder>...` and
   `python tools\overlay.py --export-catalog <folder>...` with every known version.
4. `-RealCompile -Filter version-compile` compiles that version's scripts with the mod.

The mechanism catalog in `mod/catalogs` lists the pak contents it is valid for. For other content the installation reads
the levels once and keeps the result in `user\mechanisms.json`.

## Saves and configuration

* The mod's saves and settings are in `user`, seeded once from the original ones and never replaced afterwards.
* Before each session the save files are copied to `logs\save_backups\<session log>`; an earlier copy is never
  overwritten, and the game does not start when the copy fails. All game versions share the one save folder.
* `config/profiles.json` has the default settings; `ItoBuildConfig.as` is rendered from them.
* Every path of the launcher comes from the folder of its executable (`Layout` in `launcher_backend.py`), not from the current
  folder. A folder that cannot be written stops the installation with a message; nothing moves to the original profile.
* `config/local.json`, ignored by git, holds `game`, `prepared` and `logs` folders for development.

## Logs and bug report

| File | Holds |
|---|---|
| `launcher_NNN.log` | Search, version, patches, space, stages with their time, result and the reason of every refusal |
| `game_version_NNN.log` | An unknown or incompatible version |
| `it_takes_one_NNN.log` | One session: version, patches, environment, command, start timeline, output, mod events, crash summary, exit code |
| `launcher_window.log` | The window: renderer and GPU, opening, handover to the game, activities with their process ids, who asked it to close, each step of the shutdown and its time |
| `launcher_helper.log` | Only when the Python part could not answer |

Lines are flushed as they are written. Steam IDs, user names in paths, e-mail addresses and tokens are replaced before
writing. A session ends with what it proves: process not created, start failed, engine start not confirmed, engine
started without a confirmed mod load, mod load confirmed, or closed with an error. A game that is restarted by another
program without the mod's options is reported as such.

`start_watch.py` writes the timeline of a start from outside the process: windows and whether they respond, libraries that
every version loads only when it needs them, the opening video, files the engine writes, the mod's pak in use and the first mod event, which
comes with the title screen. While the mod has not spoken, a line at growing intervals says whether the game computes, reads
files or waits. It only reads, and a slow game is never ended. The session closes with the whole timeline and what was never
seen. NVIDIA's library inside the game keeps a log of its own in the profile; its lines of the session are added as `[gfn]`.

`start_times.py` ends the session with the times of the start: first window, opening video, time without response, first mod event and
main menu, also counted from PLAY. It compares them, in seconds and per cent, with earlier logs of the same executable that reached the
menu, those of the same folder first, and says how long ago Windows and the game were last started. The header has the costs paid
once: building the pak and each step of preparing the scripts. The engine reports no time for loading its scripts.

This build writes no engine log file. The mod exports its events by writing empty save slots whose names carry the text
(`ItoLog`); `session.py` reassembles them into the session log. The raw files stay in `logs\ito_events` for the five newest
sessions. AngelScript compile errors are only shown in the engine's own window, so compile problems are found with the compile
check below.

**Bug Report** (`report_flow.py`) lists the newest logs, makes a report about one of them, filters it, shows it and sends exactly
that text to the project's own service in `server/it-takes-one-bug-reports`. See [BUG_REPORTS.md](BUG_REPORTS.md).

## The mod

The game is Unreal Engine 4.26 with Hazelight's AngelScript. `Nuts/Script` holds the script sources that the engine
compiles at startup. Both players are `AHazePlayerCharacter` actors with capabilities added in `PlayerCharacter.as`.

### Solo session

Chapter select adds a second local identity and character select gives it the character the human did not pick
(`ItoLobby`). `ItoSolo::IsSessionActive()` is false in networked or non-local lobbies, so online play runs the original
code. Every adaptation passes `ItoSolo::ShouldAdapt(Object, Name)`. `ItTakesOne.Scope` 1 (default) adapts every level; 0
keeps puzzle-specific adapters to The Shed for comparison.

`ItoSolo::GetHuman()` is the character the controller drives. Switch Character calls the game's own
`Haze.SwapControllers` and every human/companion rule follows it. A character left at a puzzle step stays there as a
held station until it is recalled, taken back or the step ends.

### Players

* The human gets the whole screen (`UItoSoloViewCapability`), above the level's own split requests and below cutscenes.
  `ItoSharedCamera` gives the chase cameras the level sends to only one character to the human.
* The companion (`UItoCompanionCapability`) is invulnerable, walks the human's own grounded path, jumps where the human
  did, and is moved to a validated spot only when stuck or far behind.
* `ItoAuthority` decides each tick who drives the companion: cutscene, scripted transport, a claim of a sequence, a task,
  the game's own states, recovery, and only then following. A claim lapses when its owner stops posting it.
* `ItoControl` reads the solo buttons: switch, recall, assist, D-pad remote control and the Mod Menu. The prepared pak
  adds them through `Nuts/Config/Windows/WindowsInput.ini`; the keyboard is read by the HUD widget while a gamepad
  drives the human.
* Heights and probes use the character's own up direction (`ItoGravity`), never world Z.

### Assist tasks

`ItoAssist` holds one lease: one mechanism drives the companion at a time. `ItoCoopTask` is the goal layer over it: an
adapter posts a station and an expected effect, the companion walks or is placed there, and the task is confirmed from
the mechanism's own state. `ItoCoop` is the gate of the chapter patches:

* `CompanionFor` returns the companion that must take the other part of a mechanism.
* `HumanCountsForBoth` makes one human count for checks that test two flags.
* `Simplifies` changes a mechanism without using the companion.

Adapters confirm their effect from the mechanism, not from a value they set, and use the original interaction, weapon or
event path.

### Cooperative mechanics

| Area | Modules |
|---|---|
| Generic | Double and simultaneous interactions, both-player triggers, button mash, pressure plates, pulls (`ItoCoop`, `ItoCoopBypass`, patches) |
| The Shed | `ItoHoseAssist`, `ItoPistonHold`, `ItoPistonLift`, `ItoWeaponAssist`, `ItoHammerNail`, `ItoToolboxBoss`, `ItoGroundPoundPairs` |
| The Tree | `ItoSapMatch`, `ItoSapWall`, `ItoVehicles`, `ItoBeetleDrive`, `ItoVehicleAssist`, `ItoMelee` |
| Rose's Room | `ItoMoonBaboon`, `ItoHopscotch`, `ItoDrawingToy`, `ItoDinoLand`, `ItoCircus`, `ItoCastle*` |
| Cuckoo Clock | `ItoClockGate`, `ItoMovingWalls`, `ItoSwingAssist`, `ItoClockBoss`, `ItoSecondHand` |
| Snow Globe | `ItoMagnetCoop`, `ItoCrane`, `ItoSaw`, `ItoSnowCannon`, `ItoBigWheel`, `ItoPadRoute`, `ItoPassage`, `ItoWallClimb`, `ItoVortex`, `ItoRailHooks`, `ItoCabin`, `ItoIceMeet`, `ItoIceRun`, `ItoWindWalk`, `ItoSwimFollow` |
| Garden | `ItoGarden`, `ItoGardenPlant`, `ItoGardenForms`, `ItoGardenAim`, `ItoLeafWalk`, `ItoFrogPond`, `ItoFountain`, `ItoFishPads`, `ItoJoy`, `ItoMoleChase` |
| The Attic | `ItoAttic`, `ItoAtticPassage`, `ItoNightclub`, `ItoMicrophoneChase` |
| Every chapter | `ItoRecall`, `ItoStation`, `ItoCutsceneSkip`, `ItoMinigames`, `ItoInteractiveSequence` |

Places are relative to placed actors or the level's own streaming offset (`ItoMechanisms::FrameOf`), never absolute
world coordinates of a single load. The rules of each mechanism are pure functions that the tests run; see
[CAMPAIGN_MATRIX.md](CAMPAIGN_MATRIX.md) for the sections and their tests.

`tools/mechanism_catalog.py` reads the level scripts from the paks and writes `ItoMechanismCatalog.as`: hose targets,
button pairs, button actions and the hammer and nail mechanisms.

### Softlock prevention

* `ItoRespawnGuard`: a human dead with respawn blocked while the companion lives gets the game's own game over.
* `ItoChaseRestart`: the chases need both players dead for a game over, which an invulnerable companion never is, so the
  human's death requests one.
* Platforms and vehicles that reset only when both die take the original reset on the human's death.
* A double interaction cancels both sides when either player dies, and the companion makes room for a human who joins.

### Menu, cheats and reports

`ItoConfig` lists the options with console variable, steps and default; the menu, settings and `build.ps1` use it.
`UItoMenuWidget`, the Mod Menu, is a UMG widget drawn in script. `UItoCheatsCapability` applies the cheats to the human only, through the
game's own jump, movement, health and damage paths; `UItoNoclipCapability` replaces only the human's collision solver.

`ItoMainMenu` collapses the main menu's online row, found by its widget name, when the menu prepares its rows. Without the mod
the menu is the original one.

F5, or **Capture Bug Report** in the Mod Menu, saves a puzzle report (`ITO-XXXXXX`): context, companion task, mechanisms and a
screenshot, under `<logs>\puzzle_reports`. From the menu it waits until the menu is closed and the game goes on. Nothing is sent. The debug HUD shows the same facts; it is on in the development copy and off in the launcher.

## Building

```powershell
.\tools\build.ps1                   # builds the launcher into build\launcher
.\tools\build.ps1 -Run              # builds and opens it
.\tools\build.ps1 -Prepare          # prepares or updates the development copy
.\tools\build.ps1 -CompileOnly      # also compiles the scripts with the game's compiler
.\tools\build.ps1 -RunGame          # also starts the development copy
.\tools\build.ps1 -Linux            # builds the Linux launcher; -LinuxPackage also makes the AppImage
```

`-Run` waits for the launcher's window only and returns its exit code. A game or a folder window opened from it does not keep
the terminal busy. The times, process id, exit code and what stayed open are added to the build log and `launcher_window.log`.

The launcher needs MSYS2 (`pacman -S --needed mingw-w64-clang-x86_64-{toolchain,cmake,ninja,sdl3}`), git and Python 3.10
or later. Dependencies are pinned in `launcher/deps.txt`. `-LauncherOutput <folder>` and `-Jobs N` (4 by default) set the
output and the compiler jobs; a rebuild keeps `user` and `logs`. `package_launcher.py` assembles the program, `app` and
`runtime` and swaps them together, refusing a folder with other files or a running launcher or game.

### Release

```powershell
.\tools\package-release.ps1 -Jobs 4        # builds and checks the Windows zip and the Linux AppImage in dist
.\tools\package-release.ps1 -Platform windows  # or linux, one of them alone
.\tools\test.ps1 -UpdaterUI        # tries an update by hand, from this PC alone
```

1. Raise `MOD_VERSION` in `tools/common.py`, the source of the version, and `mod_version` in `mod/manifest.json`; write
   `docs/RELEASE_NOTES_v<version>.md` and run `release-all`
   and `release-compile` (see Tests).
2. Run `package-release.ps1`. Both packages and their `.sha256` go to `dist`; `build\release` only holds what is still being made.
   It succeeds only when every package asked for matches its checksum. `package_release.py` takes only the files named in `app\files.txt` and checks that the files
   `launcher/src/update_config.cpp` requires are among them. It also looks into every file: game files, long parts of an original
   script, personal folders, credentials and addresses of tests are refused. `-Check <zip>` repeats this for a finished package.
3. Run `.\tools\test.ps1 -Filter linux-appimage-final`. Then put the sizes and SHA-256 of
   both packages in the release notes; `.\tools\test.ps1 -Filter release-metadata` compares them.
4. Create the GitHub release `v<version>` with the zip, the AppImage and the `.sha256` of each, all with their names unchanged. A draft or prerelease
   reaches nobody.

An installed launcher accepts the packages of later versions by the rules it was built with. A renamed program, another name for the
package or a new kind of protected path has to be accepted by one release before a later one uses it.

`-UpdaterUI` builds a launcher that asks a server on this PC and updates a throwaway folder under the temporary folder. It is never
packaged, and the released launcher has no setting for another address.

### Development copy

`tools/prepare_game.py` builds a playable copy for script work: paks and the executable are hard links (same volume, or
`-CopyAll`), everything else is copied and patched, and `PrecompiledScript.Cache` is left out. It never writes through a
link, refuses a link or junction in either folder, and only removes folders that carry its marker.

| Command | Effect |
|---|---|
| `detect` | Identifies the install |
| `prepare`, `update` | Builds the folder, or changes only what differs |
| `verify`, `status` | Checks the folder and that the originals are unchanged |
| `rollback`, `remove` | Restores the previous folder, or deletes a marked one |

Settings are options of these commands and of `build.ps1`: `-Character`, `-Scope`, `-Solo`, `-Follow`, `-CutsceneSkip`,
`-DebugHud` and the cheat values.

### Compile check

`build.ps1 -CompileOnly` and `-RunGame` first reject import cycles (`import_graph.py`), then run `as_compile.py`: the
game's own compiler compiles the prepared scripts headless and every error and warning is printed with its source line.
It reads the result from the process at the end of the first compile, using offsets in `config/compile_probe.json` keyed
by the executable's SHA-256; another executable is refused. `-RunGame` starts the game only on success, and an approval is
reused while every input is unchanged. `overlay_compile.py` does the same for the launcher's pak. Both stop the process after the
compilation and keep only the verdict; the prepared scripts are made by the installation.

## Tests

`tools/test.ps1` runs headless groups. None starts the game except the compile groups, which need `-RealCompile`.
`-List` shows groups and sets; `-Filter` takes group names, wildcards or a set name (`campaign-smoke`,
`campaign-regression`, `companion-core`, `checkpoint-recovery`, `camera-control`, `patch-integrity`, `save-safety`,
`versions`, `launcher-all`, `linux-all`, `bug-report-all`, `updater-all`, `release-all`, `release-compile`).
`-Issue` takes the number of a GitHub issue and runs only the groups that prove its correction. `-Platform windows` or `linux` keeps the
groups of one system; the `linux-*` groups run in WSL and are described in [LINUX.md](LINUX.md#tests).
Game folders given with `-Game` are only read. `-Jobs 1` to `4` runs suites in parallel.

```powershell
.\tools\test.ps1 -Filter campaign-smoke
.\tools\test.ps1 -Issue 2 -Jobs 4
.\tools\test.ps1 -Issue 1 -Jobs 4
.\tools\test.ps1 -BuildLauncherTests -Filter updater-all
.\tools\test.ps1 -Game '<folder A>','<folder B>' -Filter versions,campaign-regression -Jobs 4
.\tools\test.ps1 -Game '<one folder per version>' -Filter release-all -BuildLauncherTests -Jobs 4
.\tools\test.ps1 -Game '<one folder per version>' -Filter release-compile -RealCompile
```

`release-all` is every group but those that use the game's own compiler, and `release-compile` is those: `real-compile`,
`overlay-compile`, `version-compile` and `engine-prepare`. Both need every version of `config/profiles.json` among the folders.
When one is missing they name it, run nothing and end with exit code `3`. A suite about versions runs once for each version;
one about the program or the installation also runs for folders with equal scripts and another program. The summary has the
result of each version and folder, and says of each compilation whether it was compiled, failed, is not supported or was not executed.

Each suite runs in its own process with its own temp folder and time limit. Each run writes `validation.log`,
`summary.txt`, `summary.json` and suite logs under `<logs>\validation\run_NNN`. The terminal shows each failure once,
cut short, with the versions it affects and their logs, and ends with the paths of the summary and the full log;
`-Detail` prints the whole output of every suite. Exit code `0` passed, `1` failed, `2` a
filter or folder that matches nothing, `3` incomplete. A headless pass is not a gameplay result.

`api_check.py` is a static check of every call of the mod against the game's bindings.
