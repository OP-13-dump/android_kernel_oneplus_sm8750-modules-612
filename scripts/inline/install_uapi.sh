#!/bin/sh
# SPDX-License-Identifier: GPL-2.0
#
# Complete the kernel UAPI headers for userspace in the Lineage inline build,
# matching the prebuilt-kernel header tarball:
#   - soc-repo's include/uapi, processed like the kernel's own UAPI headers
#     (Kleaf's kernel-uapi-headers, where they replace common's copies);
#   - the techpack UAPI headers the 6.6 merged kernel carried in include/
#     (audio, display, IPA/rmnet, qseecom, smmu-proxy, NXP NFC);
#   - compat-uapi: headers 6.12 no longer ships that ROM sources still
#     include; never over an installed header.
# Run by common's headers_install, from the kernel output directory:
#   install_uapi.sh <installed include dir> <kernel srctree> <soc-repo dir>
set -e
dst=$1 srctree=$2 soc=$3
root=$(cd "$(dirname "$0")/../.." && pwd)
tp=$root/qcom/opensource

(cd "$soc/include/uapi" && find . -name '*.h') | while read -r f; do
	mkdir -p "$(dirname "$dst/$f")"
	sh "$srctree/scripts/headers_install.sh" "$soc/include/uapi/$f" "$dst/$f"
done

mkdir -p "$dst/audio" "$dst/display" "$dst/linux/nfc"
cp -r "$tp/audio-kernel/include/uapi/audio/." "$dst/audio/"
for d in drm hdcp media; do
	cp -r "$tp/display-drivers/include/uapi/display/$d" "$dst/display/"
done
cp -r "$tp/dataipa/drivers/platform/msm/include/uapi/linux/." "$dst/linux/"
cp -r "$tp/securemsm-kernel/include/uapi/linux/." "$dst/linux/"
cp -r "$tp/securemsm-kernel/smmu-proxy/include/uapi/linux/." "$dst/linux/"
cp -r "$root/nxp/opensource/driver/include/uapi/linux/nfc/." "$dst/linux/nfc/"

(cd "$root/scripts/inline/compat-uapi" && find . -name '*.h') | while read -r f; do
	[ -e "$dst/$f" ] || { mkdir -p "$(dirname "$dst/$f")"; cp "$root/scripts/inline/compat-uapi/$f" "$dst/$f"; }
done
find "$dst" \( -name Kbuild -o -name '.*.cmd' \) -exec rm -f {} +
