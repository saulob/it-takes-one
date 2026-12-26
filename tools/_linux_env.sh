# Sourced by the Linux scripts after `root` is set: the UbuntuBuild entry, pinned downloads and the shared sources.

# UbuntuBuild is shared: ub-run gives the lock, the worker limit, the work folder and a private TMPDIR.
enter_ubuntu_build() { # config script args...
    [[ -z ${UB_RUN_ID:-} ]] || return 0
    if [[ -x /opt/ubuntu-build/bin/ub-run ]]; then
        local config=$1 registry=/etc/ubuntu-build/projects.tsv
        shift
        grep -qs $'^ito\t' "$registry" || registry=$root/packaging/linux/ubuntu-build.tsv
        exec env UB_REGISTRY="$registry" /opt/ubuntu-build/bin/ub-run --project ito --config "$config" -- bash "$@"
    fi
    [[ ${WSL_DISTRO_NAME:-} != UbuntuBuild ]] || die 'UbuntuBuild has no /opt/ubuntu-build/bin/ub-run, and nothing runs there without it'
}

step() { printf '\n==> %s\n' "$*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

has_sha256() { # file sha256
    [[ -f $1 && $(sha256sum <"$1" | cut -d' ' -f1) == "$2" ]]
}

# TARGET is only ever absent, its previous file or the complete verified copy, also when this is interrupted.
copy_pinned() { # source target sha256
    local part
    part=$(mktemp -- "$2.part.XXXXXX") || return 1
    if cp -- "$1" "$part" && has_sha256 "$part" "$3" && chmod 644 -- "$part" && mv -fT -- "$part" "$2"; then return 0; fi
    rm -f -- "$part"
    return 1
}

# FILE comes from itself, the shared download cache or, unless ITO_NO_FETCH is set, the network. Only bytes with SHA256 are kept.
fetch_pinned() { # url file sha256
    local part shared=${UB_DL_CACHE:+$UB_DL_CACHE/$3}
    has_sha256 "$2" "$3" && return 0
    if [[ -n $shared ]] && has_sha256 "$shared" "$3" && copy_pinned "$shared" "$2" "$3"; then return 0; fi
    [[ -z ${ITO_NO_FETCH:-} ]] || { echo "ERROR: $(basename -- "$2") is in no cache and nothing may be downloaded" >&2; return 1; }
    part=$(mktemp -- "$2.part.XXXXXX") || return 1
    curl -fsSL --retry 3 --connect-timeout 30 --max-time 900 -o "$part" "$1" || { rm -f -- "$part"; echo "ERROR: $1 could not be downloaded" >&2; return 1; }
    has_sha256 "$part" "$3" || { rm -f -- "$part"; echo "ERROR: $1 does not match its pinned SHA-256 $3" >&2; return 1; }
    chmod 644 -- "$part" && mv -fT -- "$part" "$2"
}

mod_version() {
    local version
    version=$(sed -nE 's/^MOD_VERSION = "([^"]+)".*/\1/p' "$root/tools/common.py")
    [[ -n $version ]] || die 'MOD_VERSION was not found in tools/common.py'
    printf '%s' "$version"
}

pin() { # file key
    sed -nE "s/^$2[[:space:]]*=[[:space:]]*([^[:space:]]+)[[:space:]]*\$/\\1/p" "$root/$1" | tr -d '\r'
}

# The stamp tools/_launcher_build.ps1 writes: the commit and, for a patched source, one hash over its patches.
dependency_stamp() { # name commit
    local LC_ALL=C file lines=''
    for file in "$root/launcher/patches/$1"/*.patch; do
        [[ -f $file ]] || continue
        lines+=${lines:+$'\n'}$(basename -- "$file"):$(sha256sum <"$file" | cut -d' ' -f1 | tr a-f A-F)
    done
    printf '%s' "$2"
    [[ -z $lines ]] || printf '\n%s' "$(printf '%s' "$lines" | sha256sum | cut -d' ' -f1 | tr a-f A-F)"
}

# The sources of launcher/deps.txt, shared with the Windows build of this checkout.
sync_dependencies() {
    local name url commit dir expected patch
    while read -r name url commit; do
        [[ -z ${name:-} || $name == \#* ]] && continue
        commit=${commit%$'\r'}
        [[ $name =~ ^[a-z0-9-]+$ && $commit =~ ^[0-9a-f]{40}$ ]] || die "invalid line in launcher/deps.txt: $name"
        dir=$root/build/deps/$name
        expected=$(dependency_stamp "$name" "$commit")
        [[ -f $dir/.ito_commit && $(<"$dir/.ito_commit") == "$expected" ]] && continue
        [[ -z ${ITO_NO_FETCH:-} ]] || die "build/deps/$name is missing or outdated and nothing may be downloaded"
        echo "Fetching $name (${commit:0:7})"
        rm -rf -- "$dir"
        mkdir -p -- "$dir"
        git -C "$dir" init --quiet
        git -C "$dir" fetch --quiet --depth 1 "$url" "$commit"
        git -C "$dir" -c advice.detachedHead=false checkout --quiet FETCH_HEAD
        for patch in "$root/launcher/patches/$name"/*.patch; do
            [[ ! -f $patch ]] || git -C "$dir" apply "$patch"
        done
        printf '%s' "$expected" > "$dir/.ito_commit"
    done < "$root/launcher/deps.txt"
}
