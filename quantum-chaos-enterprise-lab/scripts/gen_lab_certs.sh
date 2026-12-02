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
# Idempotent: a leaf is kept only if key and crt exist AND the crt verifies
# against its CA; otherwise it is reissued, so a regenerated CA never leaves
# stale leaves. A second run over an intact set changes no file.
#
# The lab CA is CN=ChaosLab-RootCA (D-21). The step-ca set is a placeholder
# written only when mtls-stepca.key is absent; scripts/phaseC_stepca_issue.sh
# replaces it from a live step-ca and is never overwritten here.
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
cat > "$TMP/req.cnf" <<'EOF'
[req]
distinguished_name = dn
prompt = no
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

vfy() {
  # verify <args...>; weak scenario certs (SHA-1, RSA-1024) need auth_level 0.
  openssl verify -auth_level 0 "$@" >/dev/null 2>&1 \
    || openssl verify "$@" >/dev/null 2>&1
}

genkey() { # genkey <out> <bits>
  openssl genpkey -algorithm RSA -pkeyopt "rsa_keygen_bits:$2" -out "$1" >/dev/null 2>&1
}

mkca() { # mkca <dir> <subj> <days>  -> <dir>/ca.{key,crt}; reissue if not self-valid
  local dir=$1 subj=$2 days=$3
  mkdir -p "$dir"
  if [[ -f "$dir/ca.key" && -f "$dir/ca.crt" ]] && vfy -CAfile "$dir/ca.crt" "$dir/ca.crt"; then
    return 0
  fi
  say "CA $subj"
  genkey "$dir/ca.key" 2048
  openssl req -x509 -new -key "$dir/ca.key" -sha256 -days "$days" -subj "$subj" \
    -config "$TMP/req.cnf" -extensions v3_ca -out "$dir/ca.crt" >/dev/null 2>&1
  chmod 600 "$dir/ca.key"
  chmod 644 "$dir/ca.crt"
}

leaf_ok() { # leaf_ok <key> <crt> <cafile> [untrusted]
  [[ -f "$1" && -f "$2" ]] || return 1
  if [[ -n "${4:-}" ]]; then
    vfy -CAfile "$3" -untrusted "$4" "$2"
  else
    vfy -CAfile "$3" "$2"
  fi
}

# issue <key> <crt> <subj> <ext-body> <cacrt> <cakey> <days> <bits> <hash>
issue() {
  local key=$1 crt=$2 subj=$3 ext=$4 cacrt=$5 cakey=$6 days=$7 bits=$8 hash=$9
  genkey "$key" "$bits"
  openssl req -new -key "$key" -subj "$subj" -config "$TMP/req.cnf" \
    -out "$TMP/leaf.csr" >/dev/null 2>&1
  printf '%s\n' "$ext" > "$TMP/leaf.ext"
  rm -f "$TMP/leaf.srl"
  openssl x509 -req -in "$TMP/leaf.csr" -CA "$cacrt" -CAkey "$cakey" \
    -CAserial "$TMP/leaf.srl" -CAcreateserial -days "$days" "-$hash" \
    -extfile "$TMP/leaf.ext" -out "$crt" >/dev/null 2>&1
  chmod 644 "$key" "$crt"   # throwaway lab fixtures; mounted into non-root containers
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

# --- (3) mTLS client ------------------------------------------------------
if ! leaf_ok "$CERT_ROOT/client.key" "$CERT_ROOT/client.crt" "$CA_CRT"; then
  say "client.{key,crt} (CN=quirk-lab-client)"
  issue "$CERT_ROOT/client.key" "$CERT_ROOT/client.crt" "$SUBJ_BASE/OU=Client/CN=quirk-lab-client" \
    "$CLIENT_EXT" "$CA_CRT" "$CA_KEY" 825 2048 sha256
fi

# --- (4) expired scenario cert: expired by construction -------------------
expired_ok() {
  [[ -f "$CERT_ROOT/expired.key" && -f "$CERT_ROOT/expired.crt" ]] \
    && vfy -no_check_time -CAfile "$CA_CRT" "$CERT_ROOT/expired.crt" \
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
  genkey "$CERT_ROOT/expired.key" 2048
  openssl req -new -key "$CERT_ROOT/expired.key" -subj "$SUBJ_BASE/OU=Server/CN=expired.chaos.local" \
    -config "$TMP/req.cnf" -out "$TMP/exp.csr" >/dev/null 2>&1
  openssl ca -batch -config "$TMP/ca.cnf" -cert "$CA_CRT" -keyfile "$CA_KEY" \
    -in "$TMP/exp.csr" -out "$CERT_ROOT/expired.crt" -notext \
    -startdate 20250101000000Z -enddate 20250102000000Z \
    -extfile "$TMP/exp.ext" -extensions ext >/dev/null 2>&1
  chmod 644 "$CERT_ROOT/expired.key" "$CERT_ROOT/expired.crt"
fi
if openssl x509 -in "$CERT_ROOT/expired.crt" -noout -checkend 0 >/dev/null 2>&1; then
  echo "FATAL: expired.crt is not expired (checkend 0 passed)" >&2
  exit 1
fi

# --- (5) self-signed ------------------------------------------------------
if [[ ! -f "$CERT_ROOT/selfsigned.key" || ! -f "$CERT_ROOT/selfsigned.crt" ]]; then
  say "selfsigned.{key,crt}"
  openssl req -x509 -newkey rsa:2048 -sha256 -days 825 -nodes -config "$TMP/req.cnf" \
    -subj "$SUBJ_BASE/OU=SelfSigned/CN=selfsigned.chaos.local" \
    -keyout "$CERT_ROOT/selfsigned.key" -out "$CERT_ROOT/selfsigned.crt" >/dev/null 2>&1
  chmod 644 "$CERT_ROOT/selfsigned.key" "$CERT_ROOT/selfsigned.crt"
fi

# --- (6) scenarios --------------------------------------------------------
mkca "$SCEN/scenario-root" "$SUBJ_BASE/OU=CA/CN=scenario-root-CA" 3650
SR_CRT="$SCEN/scenario-root/ca.crt"; SR_KEY="$SCEN/scenario-root/ca.key"

# missing-intermediate: root -> ICA -> leaf (only the leaf is served)
MI="$SCEN/missing-intermediate"; mkdir -p "$MI"
if ! { [[ -f "$MI/intermediate.key" && -f "$MI/intermediate.crt" ]] \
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
if [[ ! -f "$SAML_DIR/server.key" || ! -f "$SAML_DIR/server.crt" ]]; then
  say "simplesamlphp server.{key,crt} (RSA-1024, CN=idp.chaos.local)"
  openssl req -x509 -newkey rsa:1024 -sha256 -days 3650 -nodes -config "$TMP/req.cnf" \
    -subj "/CN=idp.chaos.local/O=ChaosLab/C=US" \
    -keyout "$SAML_DIR/server.key" -out "$SAML_DIR/server.crt" >/dev/null 2>&1
  chmod 644 "$SAML_DIR/server.key" "$SAML_DIR/server.crt"
fi

# --- (8) step-ca placeholder set (only when absent) -----------------------
if [[ ! -f "$STEPCA/mtls-stepca.key" ]]; then
  say "step-ca placeholder set (replace with scripts/phaseC_stepca_issue.sh)"
  mkdir -p "$STEPCA"
  ecgen() { openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$1" >/dev/null 2>&1; }
  ecgen "$TMP/sroot.key"
  openssl req -x509 -new -key "$TMP/sroot.key" -sha256 -days 3650 \
    -subj "/O=ChaosLab Placeholder/CN=ChaosLab Step CA Root (placeholder)" \
    -config "$TMP/req.cnf" -extensions v3_ca -out "$STEPCA/root_ca.crt" >/dev/null 2>&1
  ecgen "$TMP/sint.key"
  openssl req -new -key "$TMP/sint.key" -subj "/O=ChaosLab Placeholder/CN=ChaosLab Step CA Intermediate (placeholder)" \
    -config "$TMP/req.cnf" -out "$TMP/sint.csr" >/dev/null 2>&1
  openssl x509 -req -in "$TMP/sint.csr" -CA "$STEPCA/root_ca.crt" -CAkey "$TMP/sroot.key" \
    -CAserial "$TMP/s.srl" -CAcreateserial -days 3650 -sha256 \
    -extfile "$TMP/ca_ext" -out "$STEPCA/intermediate_ca.crt" >/dev/null 2>&1
  stepleaf() { # stepleaf <name> <cn> <ext>
    ecgen "$STEPCA/$1.key"
    openssl req -new -key "$STEPCA/$1.key" -subj "/O=ChaosLab Placeholder/CN=$2" \
      -config "$TMP/req.cnf" -out "$TMP/s.csr" >/dev/null 2>&1
    printf '%s\n' "$3" > "$TMP/s.ext"
    openssl x509 -req -in "$TMP/s.csr" -CA "$STEPCA/intermediate_ca.crt" -CAkey "$TMP/sint.key" \
      -CAserial "$TMP/s.srl" -CAcreateserial -days 825 -sha256 -extfile "$TMP/s.ext" \
      -out "$STEPCA/$1.crt" >/dev/null 2>&1
  }
  stepleaf mtls-stepca mtls-stepca.chaos.local "$(server_ext mtls-stepca.chaos.local)"
  stepleaf client1 client1.chaos.local "$CLIENT_EXT"
  cat "$STEPCA/mtls-stepca.crt" "$STEPCA/intermediate_ca.crt" > "$STEPCA/mtls-stepca-fullchain.crt"
  cat "$STEPCA/client1.crt" "$STEPCA/intermediate_ca.crt" > "$STEPCA/client1-chain.crt"
  cat "$STEPCA/root_ca.crt" "$STEPCA/intermediate_ca.crt" > "$STEPCA/ca-bundle.crt"
  chmod 644 "$STEPCA"/*.key "$STEPCA"/*.crt
fi
