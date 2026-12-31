#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
dest=${1:-dist}
mkdir -p "$dest"
VERSION=$(cat VERSION)
export VERSION
base=veyera-$VERSION-1-x86_64
for target in archlinux:pkg.tar.zst deb:deb rpm:rpm; do
    nfpm package -f packaging/nfpm.yaml -p "${target%:*}" -t "$dest/$base.${target#*:}"
done
(cd "$dest" && sha256sum "$base".* >SHA256SUMS)
