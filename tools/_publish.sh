# Moves a finished package and its checksum from where it was made into dist, by way of the staging folder.

publish() { # root folder name
    local root=$1 staging=$1/build/release file
    mkdir -p -- "$staging" "$root/dist"
    for file in "$3" "$3.sha256"; do cp -- "$2/$file" "$staging/$file.new"; done
    rm -f -- "$root/dist/$3" "$root/dist/$3.sha256"
    for file in "$3" "$3.sha256"; do mv -f -- "$staging/$file.new" "$root/dist/$file"; done
}
