#!/bin/sh
# generate-zones.sh -- GENERATED ZONES: regenerate with this script, never hand-edit.
#
# Produces the lab's five DNSSEC zones inside the same BIND image the Dockerfile
# builds on, so the zones are signed and checked by the version that serves them.
# Key tags change on every run, so no oracle may quote them. Private keys are
# made in a temporary directory inside the container and vanish with it; only the
# zones/ directory is mounted from the host.
#
#   weak      RSASHA1, NSEC          (DNSSEC-02, DNSSEC-05; SHA-1 DS in the parent)
#   safe      ECDSAP256SHA256, NSEC3 (clean; SHA-256 DS in the parent)
#   broken    ECDSAP256SHA256, NSEC3 (one fault: parent DS tag matches no key)
#   unsigned  no DNSSEC
#   chaos.local  parent zone with NS, glue and the DS records
#
# Signatures expire 2090-01-01 so the committed files never go stale.
#
# Usage (needs Docker; the image is amd64 and runs emulated on Apple silicon):
#   cd quantum-chaos-enterprise-lab/bind9 && sh generate-zones.sh
# Set ZONES_OUT to write somewhere else (used to test regeneration in a scratch copy).

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${ZONES_OUT:-$HERE/zones}"
IMAGE="$(sed -n 's/^FROM[[:space:]]\{1,\}\([^[:space:]]\{1,\}\).*/\1/p' "$HERE/Dockerfile" | head -n 1)"
[ -n "$IMAGE" ] || { echo "no FROM line in Dockerfile" >&2; exit 1; }
mkdir -p "$OUT"

echo "Image:  $IMAGE"
echo "Output: $OUT"

docker run --rm --platform linux/amd64 \
  -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" \
  -v "$OUT:/out" --entrypoint sh "$IMAGE" -eu -c '
W=$(mktemp -d); cd "$W"; EXP=20900101000000
hdr() { printf "\$ORIGIN %s.\n\$TTL 300\n@ IN SOA ns1.%s. admin.%s. ( 2026122701 3600 900 604800 300 )\n@ IN NS ns1.%s.\nns1 IN A 127.0.0.1\nwww IN A 127.0.0.1\n" "$1" "$1" "$1" "$1"; }
sign() { # zone alg ksk_bits zsk_bits [signzone options]
  z=$1; alg=$2; kb=$3; zb=$4; shift 4
  hdr "$z" > "$z.zone"
  K=$(dnssec-keygen -q -a "$alg" ${kb:+-b $kb} -f KSK -n ZONE "$z")
  Z=$(dnssec-keygen -q -a "$alg" ${zb:+-b $zb} -n ZONE "$z")
  cat "$K.key" "$Z.key" >> "$z.zone"
  dnssec-signzone -q -o "$z" -e "$EXP" "$@" -k "$K" -f "/out/$z.zone" "$z.zone" "$Z"
  echo "$K" > "$z.ksk"
  echo "$Z" > "$z.zsk"
}
sign weak.chaos.local   RSASHA1 2048 1024
sign safe.chaos.local   ECDSAP256SHA256 "" "" -3 - -H 0
sign broken.chaos.local ECDSAP256SHA256 "" "" -3 - -H 0
hdr unsigned.chaos.local > /out/unsigned.chaos.local.zone

# broken: DS key tag is the KSK tag plus one, which must match no key of the zone
KT=$(dnssec-dsfromkey -2 "$(cat broken.chaos.local.ksk).key" | awk "{print \$4}")
BT=$(( (KT + 1) % 65536 ))
for k in $(cat broken.chaos.local.ksk broken.chaos.local.zsk); do
  T=$(dnssec-dsfromkey -2 "$k.key" | awk "{print \$4}")
  if [ "$T" -eq "$BT" ]; then echo "FATAL: broken DS tag $BT collides with a zone key" >&2; exit 1; fi
done

{ hdr chaos.local
  for c in weak safe broken unsigned; do
    printf "%s IN NS ns1.%s.chaos.local.\nns1.%s IN A 127.0.0.1\n" $c $c $c; done
  dnssec-dsfromkey -1 "$(cat weak.chaos.local.ksk).key"
  dnssec-dsfromkey -2 "$(cat safe.chaos.local.ksk).key"
  dnssec-dsfromkey -2 "$(cat broken.chaos.local.ksk).key" | awk "{ \$4 = (\$4 + 1) % 65536; print }"
} > /out/chaos.local.zone

n=0
for z in chaos.local weak.chaos.local safe.chaos.local broken.chaos.local unsigned.chaos.local; do
  named-checkzone "$z" "/out/$z.zone" && n=$((n + 1)); done
[ "$n" -eq 5 ] || { echo "named-checkzone passed $n of 5" >&2; exit 1; }
chown "$HOST_UID:$HOST_GID" /out/*.zone
echo "OK: 5 of 5 zones pass named-checkzone"
'
