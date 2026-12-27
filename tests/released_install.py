"""Installs the mod with the tools of another release, in a process of its own: python -I released_install.py RELEASE ROOT GAME.
Faster Start and the player's saves are left out, so no game is started and nothing of the player is read."""
import json
import sys
from pathlib import Path


def main(release: str, root: str, game: str) -> int:
    sys.path.insert(0, str(Path(release) / "tools"))
    import launcher_backend as backend

    backend.optimize_start = lambda *_args, **_kwargs: None
    backend.original_saves = lambda _game: None
    backend.emit = lambda *_args, **_kwargs: None
    backend.MAX_ROOT = 1000  # temporary folders are deeper than a player's
    layout = backend.Layout(Path(root))
    log = backend.Log(backend.reserve_log(layout.logs, "launcher"))
    log.write(f"It Takes One launcher, mod {backend.MOD_VERSION}, folder {layout.root}")
    result = {"version": backend.MOD_VERSION, "log": str(log.path), "message": ""}
    try:
        backend.install(layout, Path(game), log)
    except backend.LauncherError as error:
        result["message"] = error.message
        log.write(f"error: {error.message}")
        for line in error.details:
            log.write(f"  {line}")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
