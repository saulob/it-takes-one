#!/usr/bin/env bash
# Builds the Linux x86_64 launcher incrementally (Clang, CMake and Ninja): the Linux counterpart of tools/build.ps1.
#
#   tools/build.sh               build it_takes_one
#   tools/build.sh --target T    build only the target T; again for more
#   tools/build.sh --jobs N      at most N workers (default 4)
#   tools/build.sh --no-fetch    stop when a pinned source is missing instead of fetching it
#   tools/build.sh --config C    the UbuntuBuild configuration, with a build folder of its own (default dev)
#
# In UbuntuBuild it goes through ub-run. Each run writes build/logs/build/build_linux_NNN.log.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
. "$root/tools/_linux_env.sh"
all=("$@") targets=() jobs=4 config=dev
while (($#)); do
    case $1 in
        --target) targets+=("${2:?--target needs a name}"); shift ;;
        --jobs) [[ ${2:-} =~ ^[1-4]$ ]] || die '--jobs needs a number from 1 to 4'; jobs=$2; shift ;;
        --no-fetch) export ITO_NO_FETCH=1 ;;
        --config) [[ ${2:-} =~ ^(dev|test|release)$ ]] || die '--config needs dev, test or release'; config=$2; shift ;;
        -h | --help) sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
    shift
done
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || die 'this script builds for Linux x86_64 only (Windows: tools\build.ps1)'
enter_ubuntu_build "$config" "$root/tools/build.sh" "${all[@]}"
((${#targets[@]})) || targets=(it_takes_one)
build=${UB_WORK:-$root/build/cmake/linux-$config}/launcher

logs=$root/build/logs/build
mkdir -p -- "$logs"
number=1
while :; do
    log=$(printf '%s/build_linux_%03d.log' "$logs" "$number")
    if (set -o noclobber; : > "$log") 2>/dev/null; then break; fi
    number=$((number + 1))
    ((number < 100000)) || die "no log number is free in $logs"
done
exec 3>&1
exec > >(tee -a "$log") 2>&1
writer=$!
finish() {
    local code=$?
    trap - EXIT
    printf '\nResult: %s\nExit code: %d\n' "$( ((code == 0)) && echo SUCCESS || echo FAILED)" "$code"
    exec 1>&3 2>&1
    wait "$writer" 2>/dev/null || true
    echo "Build log: $log"
    exit "$code"
}
trap finish EXIT

cc=${CC:-clang} cxx=${CXX:-clang++} missing=()
for tool in "$cc" "$cxx" cmake ninja git; do command -v "$tool" >/dev/null || missing+=("$tool"); done
((!${#missing[@]})) || die "missing: ${missing[*]} (docs/LINUX.md)"
echo "Toolchain: $($cc --version | head -1), glibc $(getconf GNU_LIBC_VERSION | cut -d' ' -f2), $jobs workers"
sync_dependencies
step 'Configuring'
cmake -S "$root/launcher" -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER="$cc" -DCMAKE_CXX_COMPILER="$cxx" \
    "-DITO_MOD_VERSION=$(mod_version)" "-DITO_DEPS_DIR=$root/build/deps"
step "Building ${targets[*]}"
ninja -C "$build" -k 0 -j "$jobs" "${targets[@]}"
echo "Built in: $build/bin"
