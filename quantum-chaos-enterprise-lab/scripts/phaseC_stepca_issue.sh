#!/usr/bin/env bash
set -euo pipefail

# -----------------------------
# Rotation automation options
# -----------------------------
ROTATE_LOOP=0
ROTATE_EVERY_MINUTES=0
RECREATE_GATEWAY=1
PROJECT_NAME="chaoslab"

usage() {
  cat <<'USAGE'
Usage:
  ./scripts/phaseC_stepca_issue.sh
      One-shot: (re)issue certs into certs/stepca AND restart mtls-stepca-gateway.

  ./scripts/phaseC_stepca_issue.sh --recreate 0
      One-shot but do not restart the gateway.

  ./scripts/phaseC_stepca_issue.sh --loop --every-min 60
      Loop: re-issue certs every N minutes and restart gateway each cycle.

Options:
  --project <name>     Compose project name (default: chaoslab)

Notes:
  - Gateway restart uses:
      docker compose -p <project> --profile pki up -d --force-recreate mtls-stepca-gateway
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --loop) ROTATE_LOOP=1; shift ;;
    --every-min) ROTATE_EVERY_MINUTES="${2:-0}"; shift 2 ;;
    --recreate) RECREATE_GATEWAY="${2:-1}"; shift 2 ;;
    --project) PROJECT_NAME="${2:-chaoslab}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1"; usage; exit 2 ;;
  esac
done

if [[ "${ROTATE_LOOP}" -eq 1 && "${ROTATE_EVERY_MINUTES}" -le 0 ]]; then
  echo "ERROR: --loop requires --every-min <minutes> (e.g., --every-min 60)"
  exit 2
fi

# The nine files of the set, in the order they are moved in. mtls-stepca.key is last:
# gen_lab_certs.sh takes it as the sign that the set is whole.
SET_FILES="root_ca.crt intermediate_ca.crt ca-bundle.crt client1.crt client1.key client1-chain.crt mtls-stepca.crt mtls-stepca-fullchain.crt mtls-stepca.key"

# check_set: every file is non-empty, both leaves chain to root_ca.crt and match their keys,
# and no destination is a directory. Runs before anything in certs/stepca is touched.
check_set() {
  local f name
  for f in ${SET_FILES}; do
    [[ -s "$SET_DIR/$f" ]] || { echo "ERROR: $f was not produced; $OUT_DIR is unchanged" >&2; return 1; }
    [[ ! -d "$OUT_DIR/$f" ]] || { echo "ERROR: $OUT_DIR/$f is a directory; move it away and run again" >&2; return 1; }
  done
  for name in mtls-stepca client1; do
    if ! openssl verify -CAfile "$SET_DIR/root_ca.crt" -untrusted "$SET_DIR/intermediate_ca.crt" \
         "$SET_DIR/$name.crt" >/dev/null; then
      echo "ERROR: $name.crt does not verify against root_ca.crt; $OUT_DIR is unchanged" >&2
      return 1
    fi
    if [[ "$(openssl pkey -in "$SET_DIR/$name.key" -pubout)" != "$(openssl x509 -in "$SET_DIR/$name.crt" -noout -pubkey)" ]]; then
      echo "ERROR: $name.crt does not match $name.key; $OUT_DIR is unchanged" >&2
      return 1
    fi
  done
}

issue_once() {
  local STEPCA_CONTAINER="${PROJECT_NAME}-step-ca-1"
  OUT_DIR="certs/stepca"  # not local: the EXIT trap reads TMP_DIR
  TMP_DIR="${OUT_DIR}/_tmp"
  SET_DIR="${TMP_DIR}/set"  # the new set, built whole here and moved in at the end

  # Remove the named temp files, then the directory itself (no recursive delete).
  # Runs on every exit so a failed run does not leave the decrypted CA key behind.
  cleanup_tmp() {
    local f
    for f in ${SET_FILES}; do rm -f "$SET_DIR/$f" || true; done
    rmdir "$SET_DIR" 2>/dev/null || true
    rm -f "$TMP_DIR/intermediate_ca.crt" "$TMP_DIR/intermediate_ca_key" "$TMP_DIR/password" \
      "$TMP_DIR/intermediate_ca_key_plain" "$TMP_DIR/server.key" "$TMP_DIR/server.csr" \
      "$TMP_DIR/server.ext" "$TMP_DIR/intermediate_ca.srl" "$TMP_DIR/client1.key" \
      "$TMP_DIR/client1.csr" "$TMP_DIR/client1.ext" || true
    rmdir "$TMP_DIR" 2>/dev/null || true
  }
  trap cleanup_tmp EXIT

  mkdir -p "$OUT_DIR" "$TMP_DIR" "$SET_DIR"
  echo "==> Output directory: $OUT_DIR"

  echo "==> Checking step-ca container..."
  docker ps --format '{{.Names}}' | grep -q "^${STEPCA_CONTAINER}$" || {
    echo "step-ca container not running: $STEPCA_CONTAINER"
    echo "Start identity profile first:"
    echo "  docker compose -p ${PROJECT_NAME} --profile identity up -d"
    exit 1
  }

  echo "==> Verifying host openssl..."
  command -v openssl >/dev/null
  openssl version

  echo "==> Copying CA material from step-ca container to temp dir..."
  docker exec "$STEPCA_CONTAINER" sh -lc 'cat /home/step/certs/root_ca.crt' > "$SET_DIR/root_ca.crt"
  docker exec "$STEPCA_CONTAINER" sh -lc 'cat /home/step/certs/intermediate_ca.crt' > "$TMP_DIR/intermediate_ca.crt"
  docker exec "$STEPCA_CONTAINER" sh -lc 'cat /home/step/secrets/intermediate_ca_key' > "$TMP_DIR/intermediate_ca_key"
  docker exec "$STEPCA_CONTAINER" sh -lc 'cat /home/step/secrets/password' > "$TMP_DIR/password"

  echo "==> Decrypting intermediate CA key (host-side, temp plaintext key)..."
  openssl pkey -in "$TMP_DIR/intermediate_ca_key" -passin "file:$TMP_DIR/password" -out "$TMP_DIR/intermediate_ca_key_plain"

  # ---- Server cert (mtls-stepca.chaos.local), 24h ----
  echo "==> Issuing server certificate for mtls-stepca.chaos.local (24h)..."
  openssl genrsa -out "$TMP_DIR/server.key" 2048
  openssl req -new -key "$TMP_DIR/server.key" \
    -subj "/C=US/ST=NY/L=Lab/O=ChaosLab/OU=Server/CN=mtls-stepca.chaos.local" \
    -out "$TMP_DIR/server.csr"

  cat > "$TMP_DIR/server.ext" <<'EOT'
subjectAltName=DNS:mtls-stepca.chaos.local,DNS:localhost,IP:127.0.0.1
extendedKeyUsage=serverAuth
keyUsage=digitalSignature,keyEncipherment
EOT

  openssl x509 -req -in "$TMP_DIR/server.csr" \
    -CA "$TMP_DIR/intermediate_ca.crt" -CAkey "$TMP_DIR/intermediate_ca_key_plain" -CAcreateserial \
    -out "$SET_DIR/mtls-stepca.crt" -days 1 -sha256 -extfile "$TMP_DIR/server.ext"

  # Server fullchain (leaf + intermediate) for clients
  cat "$SET_DIR/mtls-stepca.crt" "$TMP_DIR/intermediate_ca.crt" > "$SET_DIR/mtls-stepca-fullchain.crt"
  cp "$TMP_DIR/server.key" "$SET_DIR/mtls-stepca.key"

  # ---- Client cert (client1), 24h ----
  echo "==> Issuing client certificate client1 (24h)..."
  openssl genrsa -out "$TMP_DIR/client1.key" 2048
  openssl req -new -key "$TMP_DIR/client1.key" \
    -subj "/C=US/ST=NY/L=Lab/O=ChaosLab/OU=Client/CN=client1" \
    -out "$TMP_DIR/client1.csr"

  cat > "$TMP_DIR/client1.ext" <<'EOT'
extendedKeyUsage=clientAuth
keyUsage=digitalSignature,keyEncipherment
EOT

  openssl x509 -req -in "$TMP_DIR/client1.csr" \
    -CA "$TMP_DIR/intermediate_ca.crt" -CAkey "$TMP_DIR/intermediate_ca_key_plain" -CAcreateserial \
    -out "$SET_DIR/client1.crt" -days 1 -sha256 -extfile "$TMP_DIR/client1.ext"

  cp "$TMP_DIR/client1.key" "$SET_DIR/client1.key"

  # Intermediate + client chain + CA bundle
  echo "==> Writing intermediate CA, client chain, and CA bundle..."
  cp "$TMP_DIR/intermediate_ca.crt" "$SET_DIR/intermediate_ca.crt"
  cat "$SET_DIR/client1.crt" "$SET_DIR/intermediate_ca.crt" > "$SET_DIR/client1-chain.crt"
  cat "$SET_DIR/root_ca.crt" "$SET_DIR/intermediate_ca.crt" > "$SET_DIR/ca-bundle.crt"

  echo "==> Checking the new set, then moving it into $OUT_DIR..."
  check_set
  local f
  for f in ${SET_FILES}; do chmod 644 "$SET_DIR/$f"; done  # throwaway fixtures, as gen_lab_certs.sh
  # Drop the old key first, so an interrupted move leaves no key and ./lab.sh certs repairs the set.
  rm -f "$OUT_DIR/mtls-stepca.key"
  for f in ${SET_FILES}; do mv -f "$SET_DIR/$f" "$OUT_DIR/$f"; done

  echo "✅ Phase C artifacts ready:"
  ls -la "$OUT_DIR/root_ca.crt" "$OUT_DIR/intermediate_ca.crt" \
    "$OUT_DIR/mtls-stepca.crt" "$OUT_DIR/mtls-stepca-fullchain.crt" "$OUT_DIR/mtls-stepca.key" \
    "$OUT_DIR/client1.crt" "$OUT_DIR/client1.key" "$OUT_DIR/client1-chain.crt" "$OUT_DIR/ca-bundle.crt"

  echo "==> Cleaning temp secrets..."
  cleanup_tmp
}

restart_gateway_and_verify() {
  if [[ "${RECREATE_GATEWAY}" -eq 1 ]]; then
    echo "==> Restarting Phase C gateway (mtls-stepca-gateway) to pick up new certs..."
    docker compose -p "${PROJECT_NAME}" --profile pki up -d --force-recreate mtls-stepca-gateway

    echo "==> Served cert dates/serial:"
    openssl s_client -connect 127.0.0.1:17443 -servername mtls-stepca.chaos.local </dev/null 2>/dev/null \
      | openssl x509 -noout -dates -serial || true
  else
    echo "==> Skipping gateway restart (--recreate 0)"
  fi
}

# -----------------------------
# Execute
# -----------------------------
if [[ "${ROTATE_LOOP}" -eq 1 ]]; then
  echo "🔁 Rotation loop enabled: every ${ROTATE_EVERY_MINUTES} minute(s) (Ctrl+C to stop)"
  while true; do
    issue_once
    restart_gateway_and_verify
    echo "==> Sleeping for ${ROTATE_EVERY_MINUTES} minute(s)..."
    sleep $((ROTATE_EVERY_MINUTES * 60))
  done
else
  issue_once
  restart_gateway_and_verify
fi