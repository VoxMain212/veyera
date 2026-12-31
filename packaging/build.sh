#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
dest=${1:-dist}
mkdir -p "$dest"
VERSION=$(cat BUILD_VERSION)
export VERSION
base=veyera-$VERSION-1-x86_64
for target in archlinux:pkg.tar.zst deb:deb rpm:rpm; do
    SCHEMA=semver
    VERSION=$(cat BUILD_VERSION)
    case "$target-$VERSION" in
        archlinux:*-rc.*)
            SCHEMA=none
            VERSION="${VERSION%-rc.*}rc${VERSION##*.}" ;;
    esac
    export SCHEMA VERSION
    nfpm package -f packaging/nfpm.yaml -p "${target%:*}" -t "$dest/$base.${target#*:}"
done
(cd "$dest" && sha256sum "$base.pkg.tar.zst" "$base.deb" "$base.rpm" >SHA256SUMS)
