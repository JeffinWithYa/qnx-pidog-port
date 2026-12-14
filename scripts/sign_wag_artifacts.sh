#!/usr/bin/env bash
# Sign both PiDog releases and create a wrong-signer control for the same five-wag payload.
set -euo pipefail
umask 077

artifacts=build/ota
tool=${MENDER_ARTIFACT:-mender-artifact}
for count in 3 5; do
    test -r "$artifacts/pidog-wag-$count.mender" || {
        echo "Build the unsigned $count-wag Artifact first." >&2
        exit 1
    }
done

# Keep the private key on the Linux home filesystem, including under WSL.
keys="$HOME/.local/share/pidog-mender"
mkdir -p -m 700 "$keys"
private="$keys/release-v1.pem"
scratch=$(mktemp -d "$keys/.sign-XXXXXXXX")
trap 'rm -f -- "$scratch/new.pem" "$scratch/other.pem" "$scratch/other.pub" "$scratch/release.pub"; rmdir -- "$scratch"' EXIT
if [[ ! -e "$private" ]]; then
    openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$scratch/new.pem"
    # A concurrent signer must never replace an established release identity.
    ln "$scratch/new.pem" "$private" || test -f "$private"
fi
openssl pkey -in "$private" -pubout -out "$scratch/release.pub"
cp "$scratch/release.pub" "$artifacts/pidog-release-public.pem"

for count in 3 5; do
    base="$artifacts/pidog-wag-$count"
    "$tool" sign -k "$private" -o "$base-signed.mender" "$base.mender"
    "$tool" validate -k "$scratch/release.pub" "$base-signed.mender"
done

# Verify the negative control with its own public key to distinguish it from a corrupt file.
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$scratch/other.pem"
openssl pkey -in "$scratch/other.pem" -pubout -out "$scratch/other.pub"
other="$artifacts/pidog-wag-5-other-signer.mender"
"$tool" sign -k "$scratch/other.pem" -o "$other" "$artifacts/pidog-wag-5.mender"
"$tool" validate -k "$scratch/other.pub" "$other"
sha256sum "$artifacts/pidog-release-public.pem"
