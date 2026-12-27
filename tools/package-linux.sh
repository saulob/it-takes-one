#!/usr/bin/env bash
# Packages the Linux launcher as dist/ItTakesOne-v<version>-x86_64.AppImage with its .sha256. Local only: nothing is published or started.
#
#   tools/package-linux.sh               build the launcher with tools/build.sh, then package and check it
#   tools/package-linux.sh --skip-build  package the launcher of the last such build
#   tools/package-linux.sh --jobs N      at most N workers (default 4)
#   tools/package-linux.sh --no-fetch    stop when something pinned is missing instead of fetching it
#   tools/package-linux.sh --date DAY    the day of the release, YYYY-MM-DD (default today)
#   tools/package-linux.sh --stage DIR --launcher FILE   only put an AppDir with FILE together, for the tests
#
# In UbuntuBuild it goes through ub-run. Ubuntu 20.04 decides the oldest system the AppImage runs on (docs/LINUX.md).
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
. "$root/tools/_linux_env.sh"
all=("$@") build=1 jobs=4 date='' stage='' launcher='' fetch=()
while (($#)); do
    case $1 in
        --skip-build) build=0 ;;
        --jobs) [[ ${2:-} =~ ^[1-4]$ ]] || die '--jobs needs a number from 1 to 4'; jobs=$2; shift ;;
        --no-fetch) export ITO_NO_FETCH=1; fetch=(--no-fetch) ;;
        --date) [[ ${2:-} =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || die '--date needs YYYY-MM-DD'; date=$2; shift ;;
        --stage) stage=${2:?--stage needs a folder}; shift ;;
        --launcher) launcher=${2:?--launcher needs a file}; shift ;;
        -h | --help) sed -n '2,11p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
    shift
done
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || die 'this script packages on Linux x86_64 only (Windows: tools\build.ps1 -LinuxPackage)'
[[ ${stage:+set} == "${launcher:+set}" ]] || die '--stage and --launcher go together'
enter_ubuntu_build release "$root/tools/package-linux.sh" "${all[@]}"
work=${UB_WORK:-$root/build/cmake/linux-release}

missing=()
for tool in patchelf strip ldd unsquashfs sha256sum tar; do command -v "$tool" >/dev/null || missing+=("$tool"); done
((!${#missing[@]})) || die "missing: ${missing[*]} (docs/LINUX.md)"

downloads=$work/downloads
mkdir -p -- "$downloads"
fetch_file() { # pin-file url-key sha-key target
    fetch_pinned "$(pin "$1" "$2")" "$4" "$(pin "$1" "$3")" || die "$(basename -- "$4") is not available"
}
python_package=$downloads/python.tar.gz
fetch_file launcher/python-runtime-linux.txt url sha256 "$python_package"

# The launcher's own Python also runs the packaging, so no other one is needed.
builder=$work/python-$(pin launcher/python-runtime-linux.txt sha256 | cut -c1-16)
if [[ ! -x $builder/python/bin/python3 ]]; then
    part=$(mktemp -d -- "$work/python.part.XXXXXX")
    tar -xzf "$python_package" -C "$part"
    mv -T -- "$part" "$builder"
fi
package() { "$builder/python/bin/python3" -I -B "$root/tools/linux_package.py" "$@"; }

licenses=()
license() { # name file...
    local name=$1 file
    shift
    for file in "$@"; do
        [[ -s $file ]] || continue
        licenses+=(--license "$name=$file")
        return 0
    done
    die "no license text for $name (docs/LINUX.md)"
}
texts() { printf '/usr/share/doc/%s/copyright\n' "$@"; }
license sources "$root/launcher/deps.txt"
license GPL-2.0 "$root/LICENSE"
license 'Dear ImGui' "$root/build/deps/imgui/LICENSE.txt"
license SDL3 /usr/local/share/licenses/SDL3/LICENSE.txt
license OpenSSL /usr/local/share/licenses/openssl/LICENSE.txt
license zlib "$(texts zlib1g)"
license bzip2 "$(texts libbz2-1.0)"
license 'XZ Utils' "$(texts liblzma5)"
license libffi "$(texts libffi7)" "$(texts libffi8)"
license Expat "$(texts libexpat1)"
license libuuid "$(texts libuuid1)"
license libmpdec "$(texts libmpdec2)" "$(texts libmpdec3)"
license 'GCC runtime' "$(texts libgcc-s1)"
for file in "$root"/launcher/licenses/*.txt; do license "$(basename -- "$file" .txt)" "$file"; done
stage_into() { # folder launcher
    package stage --appdir "$1" --launcher "$2" --python "$python_package" --fonts /usr/share/fonts/truetype/dejavu --date "$date" "${licenses[@]}"
}
if [[ -n $stage ]]; then
    stage_into "$stage" "$launcher"
    exit 0
fi

if ((build)); then bash "$root/tools/build.sh" --config release --jobs "$jobs" "${fetch[@]}"; fi
launcher=$work/launcher/bin/it_takes_one
[[ -x $launcher ]] || die 'the launcher was not built (run without --skip-build)'

step 'Putting the AppDir together'
own=$(mktemp -d -- "$work/appimage.XXXXXX")
trap 'rm -rf -- "$own"' EXIT
stage_into "$own/AppDir" "$launcher"
package check "$own/AppDir"
desktop-file-validate "$own/AppDir"/*.desktop
if command -v appstreamcli >/dev/null; then appstreamcli validate --no-net "$own/AppDir"/usr/share/metainfo/*.appdata.xml; fi

step 'Writing the AppImage'
pins=packaging/linux/appimage.txt
tool=$downloads/appimagetool
fetch_file "$pins" tool_url tool_sha256 "$tool"
chmod 755 -- "$tool"
runtime_sha256=$(pin "$pins" runtime_sha256)
runtime=$downloads/runtime-x86_64
has_sha256 "$runtime" "$runtime_sha256" || copy_pinned "${UB_RUNTIME_STORE:-$root/build/deps}/$runtime_sha256/runtime-x86_64" "$runtime" "$runtime_sha256" ||
    die "the AppImage runtime $runtime_sha256 is in neither the UbuntuBuild runtime store nor build/deps (docs/LINUX.md)"
name=$(package name)
ARCH=x86_64 "$tool" --appimage-extract-and-run --runtime-file "$runtime" "$own/AppDir" "$own/$name" >"$own/tool.log" 2>&1 || { cat "$own/tool.log" >&2; die 'appimagetool failed'; }
chmod 755 -- "$own/$name"
(cd "$own" && sha256sum "$name" >"$name.sha256")
package check-image "$own/$name" --runtime "$runtime" --staged "$own/AppDir"

mkdir -p -- "$root/dist"
for file in "$name" "$name.sha256"; do
    cp -- "$own/$file" "$root/dist/$file.new"
    mv -f -- "$root/dist/$file.new" "$root/dist/$file"
done
printf '\nAPPIMAGE READY (nothing was published or started)\n  %s\n  SHA-256 %s\n' "$root/dist/$name" "$(cut -d' ' -f1 "$own/$name.sha256")"
