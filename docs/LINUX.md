# Linux and Steam Deck

How the Linux launcher is built, packaged and checked, and how it starts the game. For players, see the
[README](../README.md#linux).

The launcher and its tools are native x86_64 Linux programs in one AppImage. The game is the same Windows program as everywhere and runs
through Steam's Proton. The native AppImage has passed automated tests and community testing on Steam Deck in Desktop Mode and Gaming Mode. Full campaign validation on Linux and Steam Deck is still pending.

## Requirements

| Part | Needs |
|---|---|
| AppImage | x86_64, glibc 2.31 or newer, X11 or Wayland. `libstdc++` and `libgcc_s` come along and are used only when the system's are older |
| Game | Steam (system or Flatpak), It Takes Two, Proton and the Steam Linux Runtime it asks for |
| Files | A folder that can be written, on a drive with symbolic links for the Proton prefix |

Python, SDL3 and the DejaVu fonts are in the package. Nothing is installed in the system.

## Where the files are

The mount of an AppImage is read-only and temporary, so nothing is kept there. The first folder that can be used is taken:

1. `ITO_DATA_DIR`, when it is set. If it cannot be used the launcher stops and says so.
2. `ItTakesOne` beside the AppImage.
3. `$XDG_DATA_HOME/ItTakesOne`, or `~/.local/share/ItTakesOne`.

It holds `user` and `logs`, as the launcher's folder does on Windows, and `user/proton`, the Proton prefix of the mod. On a drive without
symbolic links the prefix goes to the third place. `launcher_window.log` names which of them was taken.

## Finding the game

`steam_library.py` reads Steam's own text files and changes none of them. It looks at the native client, the Flatpak client, `libraryfolders.vdf`
with every library on other drives and cards, and the manifest of application 1426210. Paths a Flatpak Steam gives from inside its
sandbox are translated. Any other folder can be chosen; the launcher then uses its own folder window, which also works in Gaming Mode.

## Starting the game

`proton.py` makes the command Steam itself would make: the Steam Linux Runtime, the Proton version and `ItTakesTwo.exe`, with the options
the Windows launcher uses.

The Proton version is, in this order:

1. The one chosen in Steam for the game.
2. The one Steam ran the game with last.
3. The one chosen in Steam for all games.
4. The newest official one, when Steam names none.

A chosen version that is missing or damaged is an error with a message. Another version never takes its place.

### Saves

On Windows the saves are kept apart through the environment of the game's process. Wine ignores that and takes Local AppData from the
registry of the prefix, so in Steam's prefix the mod would write over the original campaign. For that reason:

* The mod has a prefix of its own. Proton creates and updates it. Steam's prefix is only read, once, to copy the original saves.
* `AppData/Local/ItTakesTwo` in the own prefix is a link to the launcher's `user` folder.
* Before every start the launcher reads the prefix's registry and links again. When Local AppData does not lead to the mod's saves, the game
  is not started.

### Environment

What belongs to the launcher, its Python and its AppImage (`PYTHONHOME`, `APPDIR`, entries of `LD_LIBRARY_PATH` inside the mount and
others) and to other Wine prefixes is removed. The variables of Steam, Gamescope and Steam Input stay. Options typed in Steam's launch
options are not read.

### Following the game

The process that is started is Steam's container, not the game. `start_watch.py` finds the game among the processes of the own prefix and
tells apart a container that is still preparing, a game that runs and a game that ended. The session log says how far a start came: container, Proton,
Steam, game process, mod. When the launcher ends processes, it ends only those of its own prefix.

Any program that runs from the game's folder counts as the game, so a first process that starts another one and ends is followed to the
end of the second. Proton passes on the exit code of the first process only, and only its lowest 8 bits: an access violation (`0xC0000005`)
arrives as `5`. The log says so, and calls the code unknown when another process went on.

### When the game closes early

The session log has the distribution, kernel, C library, graphics driver, session type, Steam Deck model, Proton and runtime versions, each step
with its time, the exit code, and any crash report of the engine. **Bug Report** adds the same facts without names and folders.

An exit about 20 seconds after the start, before the title screen, was reported with the Windows launcher running inside Proton. Its cause
is not known. These logs are meant to show it.

## Updates

The updater takes `ItTakesOne-v<version>-x86_64.AppImage` of the latest release, over HTTPS and only from GitHub's hosts, and checks its size,
its SHA-256 and that it is an AppImage for x86_64. The new file is written beside the installed one, made executable, checked and moved over it
in one step, so an interruption leaves the old version in place. The file keeps the name it had. The launcher then
starts the file at that path, not the old mount.

## Building

On Windows, with a WSL2 distribution named `UbuntuBuild`:

```powershell
.\tools\build.ps1 -Linux             # builds the launcher
.\tools\build.ps1 -LinuxPackage      # builds, packages and checks the AppImage
```

On Linux x86_64:

```sh
tools/build.sh                       # --jobs N, --target T
tools/package-linux.sh               # --jobs N, --skip-build, --no-fetch
```

The build is incremental and needs Clang with C++20, CMake, Ninja, git and SDL3. Packaging also needs `patchelf`, `squashfs-tools`, `file`,
`desktop-file-utils` and the DejaVu fonts. Build logs are numbered in `build/logs/build`.

The package is written to `dist` as `ItTakesOne-v<version>-x86_64.AppImage` with its `.sha256`. The version is `MOD_VERSION` in
`tools/common.py`. The oldest system a package runs on is decided by the C library of the system that builds it, so releases are
built on Ubuntu 20.04.

| Pinned in | What |
|---|---|
| `launcher/deps.txt` | TRG Launcher and Dear ImGui, as on Windows |
| `launcher/python-runtime-linux.txt` | The Python in the package |
| `packaging/linux/appimage.txt` | appimagetool and the AppImage runtime |

`linux_package.py` puts the AppDir together and refuses it when a library is missing, a program needs a newer glibc or libstdc++
than allowed, a search path leads outside the package, a personal folder is written in a file, a license is missing or a file does not belong there.

## Tests

```powershell
.\tools\test.ps1 -Issue 1 -Jobs 4                    # builds the test programs and runs the Windows and Linux groups
.\tools\test.ps1 -Issue 1 -Platform linux -Jobs 4    # only one of them: windows or linux
.\tools\test.ps1 -Filter linux-proton                # one group
.\tools\test.ps1 -Filter linux-appimage-final        # the AppImage in dist, after it was packaged
.\tools\test.ps1 -Filter linux-proton-setup -Jobs 4  # prepares the real Proton of the tests
.\tools\test.ps1 -Filter linux-proton-real -Jobs 4   # the start through a real Proton, without the game
```

`-List` shows every `linux-*` group. The Linux groups run in the WSL2 distribution and open no window. Without it they are reported as blocked, not
as passed. `linux-mutations` and `linux-mutations-native` break copies of the code on purpose and pass only
when the tests notice each defect.
`linux-appimage-final` and the groups of the real Proton depend on something outside the source and run only when they are named.

### With a real Proton

`linux-proton-real` puts `ito-proton-probe.exe`, a small Windows program without a window, in the place of the game in a made-up Steam
library. The launcher starts it as it starts the game, directly on Windows and through a real GE-Proton in the real Steam Linux Runtime. The
program writes down the arguments, folders and variables it receives, writes saves, gives a sign of life every second and ends as the test asks.
It is compiled by the runner when it changed.

| Group | What runs |
|---|---|
| `linux-proton-setup` | Prepares and checks the environment; downloads what is missing |
| `proton-probe-windows` | The same program on Windows: 60 seconds, errors after 20 seconds, a process that starts another one |
| `linux-proton-runtime-60s` | 60 seconds through Proton |
| `linux-proton-startup-20s-crash` | An error and an exception after 20 seconds, before and after the mod answered, and the start after each |
| `linux-proton-processes` | First processes, helpers, a start that never becomes the game, a silent game |
| `linux-proton-isolation` | Paths, saves and the environment of an AppImage |
| `linux-proton-counterproofs-*` | 22 defects made on purpose, which the checks above have to notice |

The versions, addresses, sizes and SHA-256 are pinned in `tests/proton_components.json`: about 0.8 GB to download and 3 GB on the disk. They
are kept in the project's own cache of `UbuntuBuild`, never installed in the system, and used again without the network. Nothing of
them is in the packages, and the launcher never uses or downloads them. The tests need `Xvfb` and `curl` there; Proton gets a screen that exists in memory only.

A pass shows that the launcher's start works with that Proton. It says nothing about the game itself, the Steam client, the official
Proton, which Valve distributes through Steam only, or a Steam Deck.
