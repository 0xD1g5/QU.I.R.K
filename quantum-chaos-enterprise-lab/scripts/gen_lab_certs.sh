#!/usr/bin/env bash
# Single, path-anchored, idempotent generator for every key and certificate the
# chaos lab bind-mounts (Phase 246 SECH-06; D-02/D-03/D-21).
#
#   $LAB_CERT_ROOT      (default <lab>/certs)               lab CA, leaves, scenarios, stepca
#   $LAB_SAML_CERT_DIR  (default <lab>/simplesamlphp/cert)  simplesamlphp IdP cert
#
# Paths resolve from this script's own location, never the current directory
# (the old CWD-relative scripts created a stray scripts/certs/ tree).
#
# Idempotent: a leaf is kept only if key and crt exist, the key matches the
# crt's public key, AND the crt verifies against its CA; otherwise it is
# reissued, so a regenerated CA never leaves stale leaves and a half-written
# pair never survives. New pairs are written in $TMP and moved into place only
# after signing succeeds. A second run over an intact set changes no file.
#
# Portable across LibreSSL (stock macOS /usr/bin/openssl) and OpenSSL 3/4.
# An openssl failure prints openssl's own error and exits non-zero.
#
# The lab CA is CN=ChaosLab-RootCA (D-21). The step-ca set is a placeholder
# written when mtls-stepca.key is absent. scripts/phaseC_stepca_issue.sh
# replaces it from a live step-ca with 24-hour certs; a valid set (issued or
# placeholder) is kept here, and the whole set is replaced once the served leaf
# has expired, is missing, or does not match its key (Phase 282 D-07), or once a
# CA file is unreadable or a leaf does not verify against root_ca.crt.
set -euo pipefail

LAB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CERT_ROOT="${LAB_CERT_ROOT:-$LAB_DIR/certs}"
SAML_DIR="${LAB_SAML_CERT_DIR:-$LAB_DIR/simplesamlphp/cert}"
SCEN="$CERT_ROOT/scenarios"
STEPCA="$CERT_ROOT/stepca"

mkdir -p "$CERT_ROOT" "$SCEN" "$SAML_DIR"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/quirk-labcerts.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

SUBJ_BASE="/C=US/ST=NY/L=Lab/O=ChaosLab"
CA_SUBJ="$SUBJ_BASE/OU=CA/CN=ChaosLab-RootCA"
CA_RFC2253="CN=ChaosLab-RootCA,OU=CA,O=ChaosLab,L=Lab,ST=NY,C=US"

# Config used for every req/x509 call so behaviour does not depend on the
# host's openssl.cnf (OpenSSL 3 and LibreSSL differ on default CA extensions).
# No `prompt = no`: with it LibreSSL rejects the empty [dn] ("no objects
# specified in config file") even when -subj is given, and a non-empty [dn]
# can override -subj there. Every call passes -subj, so nothing prompts.
cat > "$TMP/req.cnf" <<'EOF'
[req]
distinguished_name = dn
[dn]
[v3_ca]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
EOF

cat > "$TMP/ca_ext" <<'EOF'
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,cRLSign
EOF

say() { echo "🔐 Generating $*"; }

ossl() {
  # ossl <openssl args...>: run openssl; on failure print its stderr and exit.
  # LibreSSL writes key-generation progress to stderr, so it is only shown
  # when the command fails.
  if ! openssl "$@" >"$TMP/ossl.out" 2>"$TMP/ossl.err"; then
    echo "FATAL: openssl $1 failed ($(openssl version 2>/dev/null)):" >&2
    cat "$TMP/ossl.err" >&2
    exit 1
  fi
}

vfy() {
  # verify <args...>; weak scenario certs (SHA-1, RSA-1024) need auth_level 0.
  # LibreSSL has no -auth_level (and accepts them without it), hence the retry.
  # A failed verify is the "reissue" signal, so its output is not shown.
  openssl verify -auth_level 0 "$@" >/dev/null 2>&1 \
    || openssl verify "$@" >/dev/null 2>&1
}

keymatch() { # keymatch <key> <crt>: the key's public key is the crt's
  local a b
  a="$(openssl pkey -in "$1" -pubout 2>/dev/null)" || return 1
  b="$(openssl x509 -in "$2" -noout -pubkey 2>/dev/null)" || return 1
  [[ -n "$a" && "$a" == "$b" ]]
}

genkey() { # genkey <out> <bits>
  ossl genpkey -algorithm RSA -pkeyopt "rsa_keygen_bits:$2" -out "$1"
}

refuse_dirs() { # refuse_dirs <dst>...: `mv` onto a directory puts the file inside it, exit 0
  local d
  for d in "$@"; do
    [[ -d "$d" ]] || continue
    echo "FATAL: $d is a directory, but a key or certificate belongs there." >&2
    echo "       Docker creates one when a container starts before the file exists." >&2
    echo "       ./lab.sh certs removes it when it is empty; otherwise move it away. Then run again." >&2
    exit 1
  done
}

place() { # place <mode> <src> <dst> [<src> <dst> ...]: chmod, then mv into place
  local mode=$1 i; shift
  for (( i = 2; i <= $#; i += 2 )); do refuse_dirs "${!i}"; done  # before any file moves
  while (( $# )); do
    chmod "$mode" "$1"
    mv -f "$1" "$2"
    shift 2
  done
}

mkca() { # mkca <dir> <subj> <days>  -> <dir>/ca.{key,crt}; reissue if not self-valid
  local dir=$1 subj=$2 days=$3
  mkdir -p "$dir"
  if [[ -f "$dir/ca.key" && -f "$dir/ca.crt" ]] && keymatch "$dir/ca.key" "$dir/ca.crt" \
     && vfy -CAfile "$dir/ca.crt" "$dir/ca.crt"; then
    return 0
  fi
  # A CA whose key no longer matches its cert is reissued (key and cert);
  # leaves verified against the old ca.crt then fail leaf_ok and are reissued.
  say "CA $subj"
  genkey "$TMP/ca.key" 2048
  ossl req -x509 -new -key "$TMP/ca.key" -sha256 -days "$days" -subj "$subj" \
    -config "$TMP/req.cnf" -extensions v3_ca -out "$TMP/ca.crt"
  place 600 "$TMP/ca.key" "$dir/ca.key"
  place 644 "$TMP/ca.crt" "$dir/ca.crt"
}

leaf_ok() { # leaf_ok <key> <crt> <cafile> [untrusted]
  [[ -f "$1" && -f "$2" ]] || return 1
  keymatch "$1" "$2" || return 1
  if [[ -n "${4:-}" ]]; then
    vfy -CAfile "$3" -untrusted "$4" "$2"
  else
    vfy -CAfile "$3" "$2"
  fi
}

# issue <key> <crt> <subj> <ext-body> <cacrt> <cakey> <days> <bits> <hash>
issue() {
  local key=$1 crt=$2 subj=$3 ext=$4 cacrt=$5 cakey=$6 days=$7 bits=$8 hash=$9
  genkey "$TMP/leaf.key" "$bits"
  ossl req -new -key "$TMP/leaf.key" -subj "$subj" -config "$TMP/req.cnf" \
    -out "$TMP/leaf.csr"
  printf '%s\n' "$ext" > "$TMP/leaf.ext"
  rm -f "$TMP/leaf.srl"
  ossl x509 -req -in "$TMP/leaf.csr" -CA "$cacrt" -CAkey "$cakey" \
    -CAserial "$TMP/leaf.srl" -CAcreateserial -days "$days" "-$hash" \
    -extfile "$TMP/leaf.ext" -out "$TMP/leaf.crt"
  # throwaway lab fixtures; mounted into non-root containers
  place 644 "$TMP/leaf.key" "$key" "$TMP/leaf.crt" "$crt"
}

server_ext() { # server_ext <cn>
  printf 'basicConstraints=CA:FALSE\nsubjectAltName=DNS:%s,DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\nkeyUsage=digitalSignature,keyEncipherment' "$1"
}

CLIENT_EXT=$'basicConstraints=CA:FALSE\nextendedKeyUsage=clientAuth\nkeyUsage=digitalSignature,keyEncipherment'

# --- (1) lab root CA ------------------------------------------------------
if [[ -f "$CERT_ROOT/ca.crt" ]] \
   && [[ "$(openssl x509 -in "$CERT_ROOT/ca.crt" -noout -subject -nameopt RFC2253 2>/dev/null | sed 's/^subject=[ ]*//')" != "$CA_RFC2253" ]]; then
  rm -f "$CERT_ROOT/ca.crt" "$CERT_ROOT/ca.key"
fi
mkca "$CERT_ROOT" "$CA_SUBJ" 3650
CA_CRT="$CERT_ROOT/ca.crt"; CA_KEY="$CERT_ROOT/ca.key"

# --- (2) leaves signed by the lab CA --------------------------------------
for spec in modern:modern.chaos.local legacy:legacy.chaos.local \
            keycloak:keycloak.chaos.local mtls:mtls.chaos.local; do
  name="${spec%%:*}"; cn="${spec#*:}"
  if ! leaf_ok "$CERT_ROOT/$name.key" "$CERT_ROOT/$name.crt" "$CA_CRT"; then
    say "$name.{key,crt} (CN=$cn)"
    issue "$CERT_ROOT/$name.key" "$CERT_ROOT/$name.crt" "$SUBJ_BASE/OU=Server/CN=$cn" \
      "$(server_ext "$cn")" "$CA_CRT" "$CA_KEY" 825 2048 sha256
  fi
done

# fuzz-target-tls leaf (Phase 282 D-10). Python's strict X.509 checks (the default in
# 3.13 and later) reject a leaf without an Authority Key Identifier, and the fuzzer's
# requests session fails the handshake with it. The shared leaves above do not
# ask for one (some OpenSSL builds add it anyway), so this one has its own extension text.
if ! leaf_ok "$CERT_ROOT/fuzz-target.key" "$CERT_ROOT/fuzz-target.crt" "$CA_CRT"; then
  say "fuzz-target.{key,crt} (CN=fuzz-target.chaos.local, with Authority Key Identifier)"
  issue "$CERT_ROOT/fuzz-target.key" "$CERT_ROOT/fuzz-target.crt" \
    "$SUBJ_BASE/OU=Server/CN=fuzz-target.chaos.local" \
    "$(server_ext fuzz-target.chaos.local)"$'\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid' \
    "$CA_CRT" "$CA_KEY" 825 2048 sha256
fi

# --- (3) mTLS client ------------------------------------------------------
if ! leaf_ok "$CERT_ROOT/client.key" "$CERT_ROOT/client.crt" "$CA_CRT"; then
  say "client.{key,crt} (CN=quirk-lab-client)"
  issue "$CERT_ROOT/client.key" "$CERT_ROOT/client.crt" "$SUBJ_BASE/OU=Client/CN=quirk-lab-client" \
    "$CLIENT_EXT" "$CA_CRT" "$CA_KEY" 825 2048 sha256
fi

# --- (4) expired scenario cert: expired by construction -------------------
signed_by() { # signed_by <crt> <cacrt>: crt's SHA-256 signature verifies with cacrt's key
  # Time-independent. `verify -no_check_time` is OpenSSL-only, and
  # `verify -attime` cannot work here: the lab CA's notBefore is its creation
  # time, after the expired leaf's notAfter, so no single instant has both
  # valid. So check the signature directly: TBSCertificate (offset 4 of the
  # DER) against the trailing signature BIT STRING (minus its unused-bits
  # byte), with dgst. Portable across LibreSSL and OpenSSL 3/4.
  local last off hl
  openssl x509 -in "$1" -outform DER -out "$TMP/sb.der" 2>/dev/null || return 1
  openssl asn1parse -inform DER -in "$TMP/sb.der" -strparse 4 -noout \
    -out "$TMP/sb.tbs" >/dev/null 2>&1 || return 1
  last="$(openssl asn1parse -inform DER -in "$TMP/sb.der" 2>/dev/null | tail -n 1)"
  [[ "$last" == *"BIT STRING"* ]] || return 1
  off="$(sed -E 's/^ *([0-9]+):.*/\1/' <<<"$last")"
  hl="$(sed -E 's/.*hl= *([0-9]+).*/\1/' <<<"$last")"
  tail -c +$((off + hl + 2)) "$TMP/sb.der" > "$TMP/sb.sig"
  openssl x509 -in "$2" -noout -pubkey > "$TMP/sb.pub" 2>/dev/null || return 1
  openssl dgst -sha256 -verify "$TMP/sb.pub" -signature "$TMP/sb.sig" \
    "$TMP/sb.tbs" >/dev/null 2>&1
}
expired_ok() {
  [[ -f "$CERT_ROOT/expired.key" && -f "$CERT_ROOT/expired.crt" ]] \
    && keymatch "$CERT_ROOT/expired.key" "$CERT_ROOT/expired.crt" \
    && signed_by "$CERT_ROOT/expired.crt" "$CA_CRT" \
    && ! openssl x509 -in "$CERT_ROOT/expired.crt" -noout -checkend 0 >/dev/null 2>&1
}
if ! expired_ok; then
  say "expired.{key,crt} (CN=expired.chaos.local, notAfter in the past)"
  mkdir -p "$TMP/cadb"; : > "$TMP/cadb/index.txt"; echo 01 > "$TMP/cadb/serial"
  cat > "$TMP/ca.cnf" <<EOF
[ca]
default_ca = CA_default
[CA_default]
dir = $TMP/cadb
database = $TMP/cadb/index.txt
new_certs_dir = $TMP/cadb
serial = $TMP/cadb/serial
default_md = sha256
policy = pol
unique_subject = no
[pol]
countryName = optional
stateOrProvinceName = optional
localityName = optional
organizationName = optional
organizationalUnitName = optional
commonName = supplied
EOF
  { echo "[ext]"; server_ext expired.chaos.local; echo; } > "$TMP/exp.ext"
  genkey "$TMP/expired.key" 2048
  ossl req -new -key "$TMP/expired.key" -subj "$SUBJ_BASE/OU=Server/CN=expired.chaos.local" \
    -config "$TMP/req.cnf" -out "$TMP/exp.csr"
  ossl ca -batch -config "$TMP/ca.cnf" -cert "$CA_CRT" -keyfile "$CA_KEY" \
    -in "$TMP/exp.csr" -out "$TMP/expired.crt" -notext \
    -startdate 20250101000000Z -enddate 20250102000000Z \
    -extfile "$TMP/exp.ext" -extensions ext
  place 644 "$TMP/expired.key" "$CERT_ROOT/expired.key" \
    "$TMP/expired.crt" "$CERT_ROOT/expired.crt"
fi
if openssl x509 -in "$CERT_ROOT/expired.crt" -noout -checkend 0 >/dev/null 2>&1; then
  echo "FATAL: expired.crt is not expired (checkend 0 passed)" >&2
  exit 1
fi

# --- (5) self-signed ------------------------------------------------------
if ! { [[ -f "$CERT_ROOT/selfsigned.key" && -f "$CERT_ROOT/selfsigned.crt" ]] \
       && keymatch "$CERT_ROOT/selfsigned.key" "$CERT_ROOT/selfsigned.crt"; }; then
  say "selfsigned.{key,crt}"
  ossl req -x509 -newkey rsa:2048 -sha256 -days 825 -nodes -config "$TMP/req.cnf" \
    -subj "$SUBJ_BASE/OU=SelfSigned/CN=selfsigned.chaos.local" \
    -keyout "$TMP/selfsigned.key" -out "$TMP/selfsigned.crt"
  place 644 "$TMP/selfsigned.key" "$CERT_ROOT/selfsigned.key" \
    "$TMP/selfsigned.crt" "$CERT_ROOT/selfsigned.crt"
fi

# --- (6) scenarios --------------------------------------------------------
mkca "$SCEN/scenario-root" "$SUBJ_BASE/OU=CA/CN=scenario-root-CA" 3650
SR_CRT="$SCEN/scenario-root/ca.crt"; SR_KEY="$SCEN/scenario-root/ca.key"

# missing-intermediate: root -> ICA -> leaf (only the leaf is served)
MI="$SCEN/missing-intermediate"; mkdir -p "$MI"
if ! { [[ -f "$MI/intermediate.key" && -f "$MI/intermediate.crt" ]] \
       && keymatch "$MI/intermediate.key" "$MI/intermediate.crt" \
       && vfy -CAfile "$SR_CRT" "$MI/intermediate.crt"; }; then
  say "scenarios/missing-intermediate/intermediate.{key,crt}"
  issue "$MI/intermediate.key" "$MI/intermediate.crt" "$SUBJ_BASE/OU=CA/CN=MissingIntermediate-ICA" \
    "$(cat "$TMP/ca_ext")" "$SR_CRT" "$SR_KEY" 3650 2048 sha256
  chmod 600 "$MI/intermediate.key"
  rm -f "$MI/leaf.key" "$MI/leaf.crt"
fi
if ! leaf_ok "$MI/leaf.key" "$MI/leaf.crt" "$SR_CRT" "$MI/intermediate.crt"; then
  say "scenarios/missing-intermediate/leaf.{key,crt}"
  issue "$MI/leaf.key" "$MI/leaf.crt" "$SUBJ_BASE/OU=Server/CN=missing-intermediate.chaos.local" \
    "$(server_ext missing-intermediate.chaos.local)" "$MI/intermediate.crt" "$MI/intermediate.key" 365 2048 sha256
fi

scen_leaf() { # scen_leaf <dir> <cn> <bits> <hash>
  local d="$SCEN/$1"; mkdir -p "$d"
  if ! leaf_ok "$d/leaf.key" "$d/leaf.crt" "$SR_CRT"; then
    say "scenarios/$1/leaf.{key,crt}"
    issue "$d/leaf.key" "$d/leaf.crt" "$SUBJ_BASE/OU=Server/CN=$2" \
      "$(server_ext "$2")" "$SR_CRT" "$SR_KEY" 365 "$3" "$4"
  fi
}
scen_leaf rsa1024 rsa1024.chaos.local 1024 sha256
scen_leaf sha1 sha1.chaos.local 2048 sha1
scen_leaf untrusted-ca untrusted-ca.chaos.local 2048 sha256

# --- (7) simplesamlphp IdP cert (RSA-1024 on purpose) ---------------------
if ! { [[ -f "$SAML_DIR/server.key" && -f "$SAML_DIR/server.crt" ]] \
       && keymatch "$SAML_DIR/server.key" "$SAML_DIR/server.crt"; }; then
  say "simplesamlphp server.{key,crt} (RSA-1024, CN=idp.chaos.local)"
  ossl req -x509 -newkey rsa:1024 -sha256 -days 3650 -nodes -config "$TMP/req.cnf" \
    -subj "/CN=idp.chaos.local/O=ChaosLab/C=US" \
    -keyout "$TMP/saml.key" -out "$TMP/saml.crt"
  place 644 "$TMP/saml.key" "$SAML_DIR/server.key" "$TMP/saml.crt" "$SAML_DIR/server.crt"
fi

# --- (8) step-ca placeholder set (absent, expired or mismatched) ----------
STEPCA_WHY=""
STEPCA_HAD_SET=0  # a gateway may be serving these files right now
for f in mtls-stepca.key mtls-stepca.crt mtls-stepca-fullchain.crt; do
  if [[ -f "$STEPCA/$f" ]]; then STEPCA_HAD_SET=1; fi
done
if [[ ! -f "$STEPCA/mtls-stepca.key" ]]; then
  STEPCA_WHY="absent"
elif [[ ! -f "$STEPCA/mtls-stepca.crt" ]]; then
  STEPCA_WHY="leaf certificate missing"
elif ! openssl x509 -in "$STEPCA/mtls-stepca.crt" -noout -checkend 0 >/dev/null 2>&1; then
  STEPCA_WHY="leaf certificate expired or unreadable"
elif ! keymatch "$STEPCA/mtls-stepca.key" "$STEPCA/mtls-stepca.crt"; then
  STEPCA_WHY="leaf certificate does not match mtls-stepca.key"
elif ! keymatch "$STEPCA/mtls-stepca.key" "$STEPCA/mtls-stepca-fullchain.crt"; then
  STEPCA_WHY="mtls-stepca-fullchain.crt missing or does not match mtls-stepca.key"
else
  # The gateway also loads root_ca.crt, and clients use the rest: one damaged or foreign file
  # breaks the set even when the served leaf is fine.
  for f in root_ca.crt intermediate_ca.crt ca-bundle.crt client1.crt client1-chain.crt; do
    if ! openssl x509 -in "$STEPCA/$f" -noout >/dev/null 2>&1; then
      STEPCA_WHY="$f missing or unreadable"; break
    fi
  done
  if [[ -n "$STEPCA_WHY" ]]; then
    :
  elif ! vfy -CAfile "$STEPCA/root_ca.crt" -untrusted "$STEPCA/intermediate_ca.crt" "$STEPCA/mtls-stepca.crt"; then
    STEPCA_WHY="mtls-stepca.crt does not verify against root_ca.crt"
  elif ! vfy -CAfile "$STEPCA/root_ca.crt" -untrusted "$STEPCA/intermediate_ca.crt" "$STEPCA/client1.crt"; then
    STEPCA_WHY="client1.crt does not verify against root_ca.crt"
  elif ! keymatch "$STEPCA/client1.key" "$STEPCA/client1.crt"; then
    STEPCA_WHY="client1.crt does not match client1.key"
  else
    # The checks above use this host's openssl. LibreSSL accepts explicit curve parameters,
    # which the gateway's OpenSSL rejects.
    for f in root_ca intermediate_ca mtls-stepca client1; do
      if openssl x509 -in "$STEPCA/$f.crt" -noout -text 2>/dev/null | grep 'Field Type:' >/dev/null; then
        STEPCA_WHY="$f.crt uses explicit curve parameters"; break
      fi
    done
    # `openssl x509` reads only the first certificate of a file, so compare each chain whole.
    while read -r f first second; do
      if ! cat "$STEPCA/$first" "$STEPCA/$second" | cmp -s - "$STEPCA/$f"; then
        STEPCA_WHY="$f is not $first followed by $second"
      fi
    done <<'CHAINS'
mtls-stepca-fullchain.crt mtls-stepca.crt intermediate_ca.crt
client1-chain.crt client1.crt intermediate_ca.crt
ca-bundle.crt root_ca.crt intermediate_ca.crt
CHAINS
  fi
fi
if [[ -n "$STEPCA_WHY" ]]; then
  echo "🔐 Replacing the step-ca set: $STEPCA_WHY"
  say "step-ca placeholder set (replace with scripts/phaseC_stepca_issue.sh)"
  # Built whole in $TMP/stepca, then moved in with mtls-stepca.key last: that
  # file is the "set exists" marker, so an interrupted run regenerates.
  SS="$TMP/stepca"; mkdir -p "$SS" "$STEPCA"
  # LibreSSL writes explicit curve parameters by default, and OpenSSL 3 and later reject them.
  ecgen() { ossl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -pkeyopt ec_param_enc:named_curve -out "$1"; }
  ecgen "$TMP/sroot.key"
  ossl req -x509 -new -key "$TMP/sroot.key" -sha256 -days 3650 \
    -subj "/O=ChaosLab Placeholder/CN=ChaosLab Step CA Root (placeholder)" \
    -config "$TMP/req.cnf" -extensions v3_ca -out "$SS/root_ca.crt"
  ecgen "$TMP/sint.key"
  ossl req -new -key "$TMP/sint.key" -subj "/O=ChaosLab Placeholder/CN=ChaosLab Step CA Intermediate (placeholder)" \
    -config "$TMP/req.cnf" -out "$TMP/sint.csr"
  ossl x509 -req -in "$TMP/sint.csr" -CA "$SS/root_ca.crt" -CAkey "$TMP/sroot.key" \
    -CAserial "$TMP/s.srl" -CAcreateserial -days 3650 -sha256 \
    -extfile "$TMP/ca_ext" -out "$SS/intermediate_ca.crt"
  stepleaf() { # stepleaf <name> <cn> <ext>
    ecgen "$SS/$1.key"
    ossl req -new -key "$SS/$1.key" -subj "/O=ChaosLab Placeholder/CN=$2" \
      -config "$TMP/req.cnf" -out "$TMP/s.csr"
    printf '%s\n' "$3" > "$TMP/s.ext"
    ossl x509 -req -in "$TMP/s.csr" -CA "$SS/intermediate_ca.crt" -CAkey "$TMP/sint.key" \
      -CAserial "$TMP/s.srl" -CAcreateserial -days 825 -sha256 -extfile "$TMP/s.ext" \
      -out "$SS/$1.crt"
  }
  stepleaf mtls-stepca mtls-stepca.chaos.local "$(server_ext mtls-stepca.chaos.local)"
  stepleaf client1 client1.chaos.local "$CLIENT_EXT"
  cat "$SS/mtls-stepca.crt" "$SS/intermediate_ca.crt" > "$SS/mtls-stepca-fullchain.crt"
  cat "$SS/client1.crt" "$SS/intermediate_ca.crt" > "$SS/client1-chain.crt"
  cat "$SS/root_ca.crt" "$SS/intermediate_ca.crt" > "$SS/ca-bundle.crt"
  chmod 644 "$SS"/*.key "$SS"/*.crt
  for f in "$SS"/*; do refuse_dirs "$STEPCA/$(basename "$f")"; done
  # The key is the "set exists" marker. Remove the old one just before the new
  # set lands, so an interrupted replacement cannot leave an old key that hides it.
  rm -f "$STEPCA/mtls-stepca.key"
  for f in "$SS"/*; do
    [[ "$(basename "$f")" == mtls-stepca.key ]] || mv -f "$f" "$STEPCA/"
  done
  mv -f "$SS/mtls-stepca.key" "$STEPCA/mtls-stepca.key"
  if [[ "$STEPCA_HAD_SET" == "1" ]]; then
    # nginx reads its certificates once, at start. Printed only: this script never calls Docker.
    echo "ℹ️  If mtls-stepca-gateway is already running, it still serves the old certificate. Recreate it with:"
    echo "     cd \"$LAB_DIR\" && docker compose -p \"${PROJECT_NAME:-chaoslab}\" -f \"${COMPOSE_FILE:-docker-compose.yml}\" --profile pki up -d --force-recreate mtls-stepca-gateway"
  fi
fi
