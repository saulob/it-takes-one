#!/usr/bin/env bash
# Checks the finished AppImage: its runtime, checksum and contents, and its start through FUSE and extracted. No window is opened.
#   check_appimage.sh FILE PYTHON RUNTIME STAGED_APPDIR
set -euo pipefail
image=$1 python=$2 runtime=$3 staged=$4 failed=0
own=$TMPDIR/'My games é'
copy=$own/$(basename -- "$image")
mkdir -p -- "$own"
trap 'rm -rf -- "$own"' EXIT

run() { # name command...
    local name=$1
    shift
    echo "$name"
    if "$@"; then echo "$name ... ok (0 ms)"; else echo "$name ... FAIL (0 ms)"; failed=1; fi
}

contents() { "$python" -I -B tools/linux_package.py check-image "$image" --runtime "$runtime" --staged "$staged" --other-build; }

starts() { # options...
    local said
    said=$(cd / && HOME=$own/home XDG_DATA_HOME= "$copy" "$@" --version 2>&1) || { echo "  FAILED check_appimage.sh:0: exit code $? [$said]"; return 1; }
    [[ $said == *"$("$python" -I -B -c 'import sys; sys.path.insert(0, "tools"); import common; print(common.MOD_VERSION)')"* ]] || { echo "  FAILED check_appimage.sh:0: version [$said]"; return 1; }
}

keeps_files_outside() {
    (cd / && HOME=$own/home XDG_DATA_HOME= "$copy" "$@" --check) || { echo "  FAILED check_appimage.sh:0: --check"; return 1; }
    [[ -d $own/ItTakesOne ]] || { echo "  FAILED check_appimage.sh:0: no folder beside the AppImage [$(ls "$own")]"; return 1; }
}

run 'runtime, checksum and contents' contents
cp -- "$image" "$copy"
chmod 755 -- "$copy"
run 'start without FUSE' starts --appimage-extract-and-run
run 'the files of the player go beside it' keeps_files_outside --appimage-extract-and-run
count=3
if [[ -c /dev/fuse ]] && command -v fusermount3 fusermount >/dev/null; then
    run 'start through FUSE' starts
    count=4
else
    echo "start through FUSE ... skipped 'no FUSE here'"
fi
echo "Ran $count tests"
((failed)) && { echo FAILED; exit 1; }
echo OK
