#!/usr/bin/env bash
# The Linux half of tools/test.ps1, in the WSL distribution UbuntuBuild. One host holds the only ub-run of this project; the suites ask it for what
# they need, so that several run at once in the same place. Nothing here opens a window, plays a sound or starts the game.
#
#   tools/test-linux.sh host build|current JOBS       builds or checks the test programs, prepares the tests and serves until its input closes
#   tools/test-linux.sh run DIR NAME SECONDS WORD...  asks the host of DIR for one command, shows its output and ends with its exit code
#
# A command is `python MODULE...`, `program NAME ARGUMENT...`, `facts`, `image FILE`, `games MODULE COUNT FOLDER...` with the
# folders of COUNT different versions first, `bundle MODULE... FILE` with packed replicas of game folders, `proton-setup MODULE...`, which may download the pinned Proton
# of the tests into this project's own cache of UbuntuBuild, or `proton MODULE...`, which ends as blocked without it.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
. "$root/tools/_linux_env.sh"
programs=(ito-launcher-tests ito-linux-tests ito-launcher-stand-in)

held() { ! flock -n "$1/alive" true; }

ask() { # dir name seconds words...
    local dir=$1 name=$2 seconds=$3 file=$1/$2 waiter
    shift 3
    [[ -d $dir ]] && held "$dir" || { echo 'ERROR: the Linux host of this run has ended'; return 1; }
    : > "$file.out"
    printf '%s\0' "$seconds" "$@" > "$file.part"
    mv -- "$file.part" "$file.want"
    (until [[ -e $file.code ]] || ! held "$dir"; do sleep 0.2; done) &
    waiter=$!
    tail -n +1 -s 0.2 -f --pid="$waiter" -- "$file.out" 2>/dev/null
    [[ -e $file.code ]] || { echo 'ERROR: the Linux host of this run ended during the test'; return 1; }
    return "$(<"$file.code")"
}

if [[ ${1:-} == run ]]; then
    shift
    code=0
    ask "$@" || code=$?
    exit "$code"
fi
[[ ${1:-} == host && ${2:-} =~ ^(build|current)$ && ${3:-} =~ ^[1-4]$ ]] || { sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2; }
enter_ubuntu_build test "$root/tools/test-linux.sh" "$@"
[[ -n ${UB_WORK:-} ]] || die 'the Linux tests run in UbuntuBuild only'
mode=$2 jobs=$3
source=$UB_WORK/pysrc bin=$UB_WORK/launcher/bin appdir=$UB_WORK/appdir
export ITO_NO_FETCH=1 PYTHONDONTWRITEBYTECODE=1
export ITO_PROTON_TEST=${UB_PROJECT_CACHE:?}/proton-test ITO_PROTON_PROBE=$root/build/cmake/launcher/bin/ito-proton-probe.exe

targets=()
for program in "${programs[@]}"; do targets+=(--target "$program"); done
if [[ $mode == build ]]; then
    bash "$root/tools/build.sh" --config test --no-fetch --jobs "$jobs" "${targets[@]}" ||
        { echo '@@ito-linux blocked the Linux test programs do not compile'; exit 1; }
elif ! ninja -C "$UB_WORK/launcher" -n "${programs[@]}" 2>/dev/null | grep -q 'no work to do'; then
    echo '@@ito-linux blocked the Linux test programs are older than their sources: tools\test.ps1 -BuildLauncherTests'
    exit 1
fi

# On the distribution's own file system, which has the permissions and the case of names that the player's has.
step 'Preparing the Linux tests'
mkdir -p -- "$source/build" "$source/.git"
rsync -a --delete --exclude __pycache__ --exclude node_modules "$root"/{tools,tests,mod,config,launcher,packaging,docs,server,assets} "$root"/{README.md,LICENSE,.gitattributes} "$source/"
ln -sfn -- "$root/build/deps" "$source/build/deps"
rm -rf -- "$appdir"
bash "$source/tools/package-linux.sh" --no-fetch --stage "$appdir" --launcher "$bin/ito-launcher-stand-in" ||
    { echo '@@ito-linux blocked the AppDir of the tests could not be put together'; exit 1; }
python=$(echo "$UB_WORK"/python-"$(pin launcher/python-runtime-linux.txt sha256 | cut -c1-16)"/python/bin/python3)

dir=$UB_WORK/runs/$UB_RUN_ID
mkdir -p -- "$dir"
exec {alive}> "$dir/alive"
flock "$alive"

# Ends what the commands of one mark left running; `timeout` gives each its own process group, which ub-run does not end.
end_marked() { # mark
    local signal found file ended=1
    for signal in TERM KILL KILL; do
        found=$(grep -lsz -e "^ITO_TEST_OWNER=$1" /proc/[0-9]*/environ) || break
        ended=0
        for file in $found; do file=${file#/proc/}; kill -"$signal" "${file%/environ}" 2>/dev/null || true; done
        sleep 0.5
    done
    return "$ended"
}
trap 'end_marked "$UB_RUN_ID/" || true; rm -rf -- "$dir" "$appdir"' EXIT

command_of() {
    case $1 in
        python) shift; exec "$python" -I -B -u tests/run.py "$@" ;;
        program) shift; exec "$bin/$1" "${@:2}" ;;
        proton-setup) shift; ITO_PROTON_DOWNLOAD=1 exec "$python" -I -B -u tests/run.py "$@" ;;
        proton) shift; "$python" -I -B tests/proton_ready.py || exit $?; exec "$python" -I -B -u tests/run.py "$@" ;;
        games)
            shift
            local module=$1 distinct=$2
            shift 2
            (($#)) || exec "$python" -I -B -u tests/run.py "$module"
            ITO_GAME=$1 ITO_GAMES=$(IFS=:; echo "${*:1:distinct}") ITO_FOLDERS=$(IFS=:; echo "$*") exec "$python" -I -B -u tests/run.py "$module" ;;
        bundle) shift; ITO_ITB_BUNDLE=${!#} exec "$python" -I -B -u tests/run.py "${@:1:$#-1}" ;;
        facts) exec "$python" -I -B tests/parity_facts.py ;;
        image) exec bash tests/check_appimage.sh "$2" "$python" "$(echo "$UB_RUNTIME_STORE/$(pin packaging/linux/appimage.txt runtime_sha256)/runtime-x86_64")" "$ITO_TEST_APPDIR" ;;
        *) echo "unknown command: $1"; exit 2 ;;
    esac
}
export -f command_of pin
export python bin root="$source"

serve() { # name
    local file=$dir/$1 words temp=$TMPDIR/$1 code=0
    exec {alive}>&-
    mapfile -d '' -t words < "$file.taken"
    mkdir -m 700 -- "$temp"
    (cd "$source" && env -u DISPLAY -u WAYLAND_DISPLAY -u PULSE_SERVER -u XDG_RUNTIME_DIR SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy TMPDIR="$temp" ITO_TEST_STEPS=1 \
        ITO_TEST_OWNER="$UB_RUN_ID/$1/" ITO_TEST_BIN="$bin" ITO_TEST_BUILD="$UB_WORK/launcher" ITO_TEST_APPDIR="$appdir" ITO_TEST_RUNTIMES="$UB_RUNTIME_STORE" \
        timeout -k 5 "${words[0]}" bash -c 'command_of "$@"' command "${words[@]:1}") < /dev/null >> "$file.out" 2>&1 || code=$?
    ((code != 124 && code != 137)) || echo "TIMEOUT: no result within ${words[0]} s; the suite and its processes were stopped" >> "$file.out"
    if end_marked "$UB_RUN_ID/$1/"; then
        echo 'test residue left: programs of this suite were still running' >> "$file.out"
        ((code)) || code=1
    fi
    if [[ -n $(ls -A -- "$temp") ]]; then
        echo "test residue left in the temporary folder: $(ls -A -- "$temp" | head -5 | tr '\n' ' ')" >> "$file.out"
        ((code)) || code=1
    fi
    echo "$code" > "$file.part"
    mv -- "$file.part" "$file.code"
}

echo "@@ito-linux ready $dir"
while :; do
    status=0
    read -r -t 0.2 _line || status=$?
    ((status == 0 || status > 128)) || break
    for want in "$dir"/*.want; do
        [[ -e $want ]] || continue
        mv -- "$want" "${want%.want}.taken"
        name=$(basename -- "$want" .want)
        serve "$name" &
    done
done
