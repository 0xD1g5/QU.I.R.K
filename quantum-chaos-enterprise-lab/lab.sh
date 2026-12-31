#!/usr/bin/env bash
set -euo pipefail

# Snapshot shell values BEFORE .env can overwrite them (Phase 52 DEBT-02). The *_SET flags
# record set-ness, so a value the operator set to empty also beats .env.
_PROFILE_ARGS_SET="${PROFILE_ARGS+1}"
_PROFILE_ARGS_OVERRIDE="${PROFILE_ARGS:-}"
_KDC_SET="${KDC_HOST_PORT+1}"
_KDC_SHELL="${KDC_HOST_PORT:-}"
_KDC_LDAP_SET="${KDC_LDAP_HOST_PORT+1}"
_KDC_LDAP_SHELL="${KDC_LDAP_HOST_PORT:-}"
# Opt-in host ports for hwcompat-http and the email profile (Phase 282 ORACLE-05), same rule.
# bash 3.2 has no namerefs, so the snapshot uses one flag and one value variable per name.
_PORT_VARS="HWCOMPAT_HTTP_HOST_PORT EMAIL_SMTP_HOST_PORT EMAIL_SMTPS_HOST_PORT EMAIL_SUBMISSION_HOST_PORT EMAIL_IMAP_HOST_PORT EMAIL_IMAPS_HOST_PORT EMAIL_POP3_HOST_PORT EMAIL_POP3S_HOST_PORT"
for _v in ${_PORT_VARS}; do
  if [[ -n "${!_v+1}" ]]; then
    printf -v "_SET_${_v}" '%s' 1
    printf -v "_SHELL_${_v}" '%s' "${!_v}"
  else
    printf -v "_SET_${_v}" '%s' ""
    printf -v "_SHELL_${_v}" '%s' ""
  fi
done
_PROJECT_NAME_SHELL="${PROJECT_NAME:-}"
_COMPOSE_FILE_SHELL="${COMPOSE_FILE:-}"

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

# ---- Config ----
# A non-empty shell value wins over .env here too: down and reset act on this project.
PROJECT_NAME="${_PROJECT_NAME_SHELL:-${PROJECT_NAME:-chaoslab}}"
COMPOSE_FILE="${_COMPOSE_FILE_SHELL:-${COMPOSE_FILE:-docker-compose.yml}}"
# Shell wins over .env (Phase 52 DEBT-02); `PROFILE_ARGS= ./lab.sh up` is the bare core.
if [[ -n "${_PROFILE_ARGS_SET}" ]]; then
  PROFILE_ARGS="${_PROFILE_ARGS_OVERRIDE:-}"
else
  PROFILE_ARGS="${PROFILE_ARGS:-}"
fi
# Same rule for the KDC ports. An empty value stays exported, so compose's `:-` default applies.
if [[ -n "${_KDC_SET}" ]]; then export KDC_HOST_PORT="${_KDC_SHELL}"; fi
if [[ -n "${_KDC_LDAP_SET}" ]]; then export KDC_LDAP_HOST_PORT="${_KDC_LDAP_SHELL}"; fi

for _v in ${_PORT_VARS}; do
  _flag="_SET_${_v}"; _val="_SHELL_${_v}"
  if [[ -n "${!_flag}" ]]; then export "${_v}=${!_val}"; fi
done

# macOS runs its own KDC on *:88, so the kerberos profile publishes the KDC on 10088 there.
# A non-empty KDC_HOST_PORT from the shell or .env wins. Exported once so compose interpolation sees it.
_KDC_REMAPPED=0
if [[ "$(uname -s)" == "Darwin" && -z "${KDC_HOST_PORT:-}" ]]; then
  export KDC_HOST_PORT=10088
  _KDC_REMAPPED=1
fi

# ---- Helpers ----
_kdc_remap_notice() {
  if [[ "${_KDC_REMAPPED}" == "1" ]]; then
    echo "ℹ️  macOS: kerberos KDC published on host port ${KDC_HOST_PORT} (system KDC holds 88); set KDC_HOST_PORT to override"
  fi
}

usage() {
  cat <<EOF
Usage: ./lab.sh <command> [options]

Commands:
  up [flags]      Start the lab (docker compose up -d). Plain "up" starts the
                  10-service core. Positional words are compose SERVICE names;
                  profiles go in PROFILE_ARGS, and "up <profile>" is refused.
                  Extra flags are passed
                  straight to compose — notably --build, which rebuilds every
                  locally built service of the chosen profiles (mh-prober,
                  dnssec-prober, fuzz-target and the other services with a
                  build: key). Without it, up reuses an existing image no
                  matter how far quirk/ has moved; a warning fires when the
                  mh-prober or dnssec-prober image predates the newest commit
                  touching quirk/ (segnet-prober is not checked yet).
  all             Start ALL profiles at once — every service, every vulnerability
  profiles        Print all known docker-compose profiles (one per line)
  certs           Generate every lab key/cert (CA, leaves, scenarios, SAML,
                  step-ca placeholder), labs/email and labs/grpc-tls certs
                  and the broker, postgres-tls, redis-tls and kafka-tls certs
                  without starting containers
  down            Stop the lab (docker compose down)
  reset           Down + remove volumes + start fresh (down -v + up -d)
  status          Show running containers/ports for this lab project
  logs [service]  Tail logs (all services or one service)
  clean           Remove stopped containers with this project name + prune dangling items
  distributed     Manage the distributed multi-segment topology (separate compose file)
                  Subcommands: up, down, status, logs [service], e2e
                  Examples:
                    ./lab.sh distributed up
                    ./lab.sh distributed e2e
                    ./lab.sh distributed down

Options (via env vars):
  PROJECT_NAME    Compose project name (default: chaoslab)
  COMPOSE_FILE    Compose file path (default: docker-compose.yml)
  PROFILE_ARGS    Profile flags (default: empty). A value in the shell beats
                  .env, even an empty one: PROFILE_ARGS= ./lab.sh up starts
                  the bare core.
                  Examples:
                    PROFILE_ARGS="--profile identity"
                    PROFILE_ARGS="--profile identity --profile pki"
  TLS_MODERN_HOST_BIND
                  Host address tls-modern publishes port 443 on
                  (default: 0.0.0.0, every address). Set 127.0.0.1 to
                  publish on loopback only, e.g. on a host where another
                  process already holds 443 on some other address.
  KDC_HOST_PORT   Host port the kerberos profile's KDC (container port 88)
                  publishes on (default: 88; macOS default: 10088, because
                  the system KDC holds 88).
  KDC_LDAP_HOST_PORT
                  Host port the kerberos profile's LDAP (container port 389)
                  publishes on (default: 389; not remapped on macOS).
  HWCOMPAT_HTTP_HOST_PORT
                  Host port (or ADDRESS:PORT) hwcompat-http publishes its
                  port 80 on (default: 20222). QUIRK probes HTTP management
                  on 80, so 127.0.0.1:80 is the value for the documented
                  HPE iLO5 scan.
  EMAIL_SMTP_HOST_PORT, EMAIL_SMTPS_HOST_PORT, EMAIL_SUBMISSION_HOST_PORT,
  EMAIL_IMAP_HOST_PORT, EMAIL_IMAPS_HOST_PORT, EMAIL_POP3_HOST_PORT,
  EMAIL_POP3S_HOST_PORT
                  Host ports for the email profile's container ports
                  25, 465, 587, 143, 993, 110 and 995 (defaults: 30025,
                  30465, 30587, 30143, 30993, 30110, 30995). QUIRK probes
                  only the standard ports, so set each to 127.0.0.1:<standard
                  port> for the documented scan.
                  Bind loopback: a bare port such as 80 publishes a weak
                  HTTP page or mail server on every interface. A value in the
                  shell beats .env, even an empty one.
                  Example: HWCOMPAT_HTTP_HOST_PORT=127.0.0.1:80

Examples:
  ./lab.sh up
  PROFILE_ARGS= ./lab.sh up                                # bare core, ignoring .env
  PROFILE_ARGS="--profile identity" ./lab.sh up
  PROFILE_ARGS="--profile multihost" ./lab.sh up --build   # rebuild every locally built service of the profile
  ./lab.sh certs
  ./lab.sh profiles
  ./lab.sh status
  ./lab.sh logs tls-modern
  ./lab.sh reset
  ./lab.sh distributed up
  ./lab.sh distributed e2e
EOF
}

compose() {
  # Use a fixed project name to prevent name collisions across lab variants
  docker compose -p "${PROJECT_NAME}" -f "${COMPOSE_FILE}" ${PROFILE_ARGS} "$@"
}

# Docker turns a missing bind-mount source into an empty directory, so a raw `docker
# compose up` before the certs exist leaves directories at file paths. Remove an empty one;
# never delete a non-empty one. On native Linux the leftovers can be root-owned, and lab.sh
# does not use sudo, so a denied rmdir ends the run with the command to type.
_clear_stub_dir() {
  [[ -d "$1" ]] || return 0
  if [[ -n "$(ls -A "$1" 2>/dev/null)" ]]; then
    echo "❌ $1 must be a file, but it is a directory and it is not empty." >&2
    echo "   lab.sh will not delete it. Move it away, then run the command again." >&2
    exit 1
  fi
  if ! rmdir "$1"; then
    echo "❌ Could not remove $1, an empty directory Docker left where a key or cert belongs." >&2
    echo "   Docker probably created it as root. Take the directory back, then run the command again:" >&2
    echo "     sudo chown -R \"$(id -un)\" \"$(cd "$(dirname "$1")" && pwd)\"" >&2
    exit 1
  fi
  echo "ℹ️  Removed $1, an empty directory Docker left where a key or cert belongs."
  echo "   If its container already exists, it cannot start with the new file: run ./lab.sh down, then up again."
}

# Idempotently materialize EVERY key and certificate the compose services
# bind-mount from certs/ and simplesamlphp/cert/: the lab root CA
# (CN=ChaosLab-RootCA), the modern/legacy/keycloak/mtls leaves, the mTLS client,
# the deliberately defective scenario certs (expired, self-signed, RSA-1024,
# SHA-1, untrusted CA, missing intermediate), the SAML IdP cert and a step-ca
# placeholder set. No lab key is tracked in git (Phase 246 SECH-06): all of it is
# generated at bring-up by scripts/gen_lab_certs.sh. The step-ca set is a
# placeholder until ./scripts/phaseC_stepca_issue.sh runs against a live
# identity profile.
#
# Idempotent: a second run over an intact set changes no file.
# Re-entrant: callable from `up`, `all`, `certs` and `reset` without side effects.
ensure_lab_certs() {
  local _lab
  _lab="$(cd "$(dirname "$0")" && pwd)"
  # The files compose mounts one by one; the other services mount the whole directory.
  _clear_stub_dir "${_lab}/simplesamlphp/cert/server.key"
  _clear_stub_dir "${_lab}/simplesamlphp/cert/server.crt"
  _clear_stub_dir "${_lab}/certs/fuzz-target.key"
  _clear_stub_dir "${_lab}/certs/fuzz-target.crt"
  # The generator names the project and file in the gateway-recreate hint it prints.
  PROJECT_NAME="${PROJECT_NAME}" COMPOSE_FILE="${COMPOSE_FILE}" bash "${_lab}/scripts/gen_lab_certs.sh"
}

# Idempotently materialize the per-profile self-signed certs consumed by the
# `email` and `grpc-tls` chaos-lab profiles: labs/email/certs/{postfix,
# dovecot}.{key,crt} and labs/grpc-tls/certs/grpc-tls.{key,crt}. Both
# labs/*/.gitignore exclude certs/*.key and certs/*.crt, and the
# `postfix-email`, `dovecot-email` and `grpc-tls` docker-compose services
# bind-mount these paths read-only. On a fresh clone with no generator,
# Docker turns a missing bind-mount source into an empty directory and then
# fails to mount that directory onto the container's file destination — the
# "not a directory" runc error this function exists to prevent (D-12/D-13).
#
# Idempotent: each pair is guarded by an existence check and left untouched
# if both files already exist. Re-entrant: callable from `up`, `all`,
# `reset` and the standalone `certs` command without side effects on
# subsequent runs. Docker-free: only shells out to `mkdir`/`openssl`/`chmod`.
ensure_profile_certs() {
  local LABS_ROOT
  LABS_ROOT="$(dirname "$0")/../labs"

  # labs/email/certs/postfix.{key,crt}
  local EMAIL_CERT_DIR="${LABS_ROOT}/email/certs"
  if [[ ! -f "${EMAIL_CERT_DIR}/postfix.key" || ! -f "${EMAIL_CERT_DIR}/postfix.crt" ]]; then
    echo "🔐 Generating labs/email/certs/postfix.{key,crt} — first-run regen"
    # A previous failed `up` leaves Docker-created empty directories here.
    _clear_stub_dir "${EMAIL_CERT_DIR}/postfix.key"
    _clear_stub_dir "${EMAIL_CERT_DIR}/postfix.crt"
    mkdir -p "${EMAIL_CERT_DIR}"
    openssl req -x509 -newkey rsa:2048 -keyout "${EMAIL_CERT_DIR}/postfix.key" \
      -out "${EMAIL_CERT_DIR}/postfix.crt" -days 3650 -nodes \
      -subj "/CN=postfix.chaos.local" >/dev/null 2>&1
    chmod 644 "${EMAIL_CERT_DIR}/postfix.crt"
    chmod 600 "${EMAIL_CERT_DIR}/postfix.key"
  fi

  # labs/email/certs/dovecot.{key,crt}
  if [[ ! -f "${EMAIL_CERT_DIR}/dovecot.key" || ! -f "${EMAIL_CERT_DIR}/dovecot.crt" ]]; then
    echo "🔐 Generating labs/email/certs/dovecot.{key,crt} — first-run regen"
    # A previous failed `up` leaves Docker-created empty directories here.
    _clear_stub_dir "${EMAIL_CERT_DIR}/dovecot.key"
    _clear_stub_dir "${EMAIL_CERT_DIR}/dovecot.crt"
    mkdir -p "${EMAIL_CERT_DIR}"
    openssl req -x509 -newkey rsa:2048 -keyout "${EMAIL_CERT_DIR}/dovecot.key" \
      -out "${EMAIL_CERT_DIR}/dovecot.crt" -days 3650 -nodes \
      -subj "/CN=dovecot.chaos.local" >/dev/null 2>&1
    chmod 644 "${EMAIL_CERT_DIR}/dovecot.crt"
    chmod 600 "${EMAIL_CERT_DIR}/dovecot.key"
  fi

  # labs/grpc-tls/certs/grpc-tls.{key,crt}
  local GRPC_TLS_CERT_DIR="${LABS_ROOT}/grpc-tls/certs"
  if [[ ! -f "${GRPC_TLS_CERT_DIR}/grpc-tls.key" || ! -f "${GRPC_TLS_CERT_DIR}/grpc-tls.crt" ]]; then
    echo "🔐 Generating labs/grpc-tls/certs/grpc-tls.{key,crt} — first-run regen"
    # A previous failed `up` leaves Docker-created empty directories here.
    _clear_stub_dir "${GRPC_TLS_CERT_DIR}/grpc-tls.key"
    _clear_stub_dir "${GRPC_TLS_CERT_DIR}/grpc-tls.crt"
    mkdir -p "${GRPC_TLS_CERT_DIR}"
    openssl req -x509 -newkey rsa:2048 -keyout "${GRPC_TLS_CERT_DIR}/grpc-tls.key" \
      -out "${GRPC_TLS_CERT_DIR}/grpc-tls.crt" -days 3650 -nodes \
      -subj "/CN=grpc-tls.chaos.local" >/dev/null 2>&1
    chmod 644 "${GRPC_TLS_CERT_DIR}/grpc-tls.crt"
    chmod 640 "${GRPC_TLS_CERT_DIR}/grpc-tls.key"
  fi

  # postgres-tls, redis-tls, kafka-tls and the broker profile's kafka/rabbitmq/redis
  # certs. Docker turns a missing bind-mount source into a directory, so a fresh
  # clone without these crashed postgres-tls/redis-tls/redis-broker (246-09).
  local _spec _dir _name _file
  for _spec in postgres-tls:postgres-tls redis-tls:redis-tls kafka-tls:kafka-tls \
               broker:kafka broker:rabbitmq broker:redis; do
    _dir="${LABS_ROOT}/${_spec%%:*}/certs"
    _name="${_spec##*:}"
    if [[ ! -f "${_dir}/${_name}.key" || ! -f "${_dir}/${_name}.crt" ]]; then
      echo "🔐 Generating labs/${_spec%%:*}/certs/${_name}.{key,crt} — first-run regen"
      # A previous failed `up` leaves Docker-created empty directories here.
      for _file in "${_dir}/${_name}.key" "${_dir}/${_name}.crt"; do
        _clear_stub_dir "${_file}"
      done
      mkdir -p "${_dir}"
      openssl req -x509 -newkey rsa:2048 -keyout "${_dir}/${_name}.key" \
        -out "${_dir}/${_name}.crt" -days 3650 -nodes \
        -subj "/CN=${_name}.chaos.local" >/dev/null 2>&1
      chmod 644 "${_dir}/${_name}.crt"
      # redis-tls and redis-broker install their own redis-owned copy, so the host uid
      # does not matter. The kafka and rabbitmq keys get their mode below.
      # The postgres-tls container installs its own copy as postgres 0600; the host
      # key stays 0600 so it is never group-readable (PostgreSQL refuses a key with
      # group access when the mount appears owned by its own user, Docker Desktop).
      if [[ "${_name}" == "postgres-tls" ]]; then
        chmod 600 "${_dir}/${_name}.key"
      else
        chmod 640 "${_dir}/${_name}.key"
      fi
    fi
    # Kafka (uid 1000) and RabbitMQ (uid 999) read the mounted host file directly, so on
    # native Linux it must be world-readable, like the certs/ keys (throwaway, gitignored).
    # Checked on every run, because older checkouts hold 0640 or 0600 keys.
    case "${_name}" in
      kafka|rabbitmq|kafka-tls)
        if [[ -z "$(find "${_dir}/${_name}.key" -perm 644)" ]]; then
          # A key owned by another user must not stop profiles that never read it.
          chmod 644 "${_dir}/${_name}.key" \
            || echo "⚠️  Could not make ${_dir}/${_name}.key readable by its container; run: sudo chown \"\$(id -u)\" \"${_dir}/${_name}.key\" and retry" >&2
        fi ;;
    esac
  done
}

# Derive ALL profiles from docker-compose.yml. Output: alphabetized, deduped, one per line.
# Always returns 0; prints nothing when no profile can be derived, so every caller must
# check for empty output. yq is used only when it works: the Python yq (Debian/Ubuntu's
# `yq` package) and mikefarah v3 have no usable `yq eval`, so a failing or silent yq
# falls back to the grep parser.
_derive_all_profiles() {
  local out=""
  if command -v yq >/dev/null 2>&1; then
    out="$(yq eval '.. | select(has("profiles")) | .profiles[]' "${COMPOSE_FILE}" 2>/dev/null)" || out=""
  fi
  if [[ -z "${out}" ]]; then
    # Fallback: handles inline-array form (the only form in docker-compose.yml today).
    # Restricted character class [a-zA-Z0-9_-] mitigates shell-injection risk on parsed names.
    out="$(grep -E '^[[:space:]]*profiles:[[:space:]]*\[' "${COMPOSE_FILE}" \
      | grep -oE '"[a-zA-Z0-9_-]+"' \
      | tr -d '"')" || out=""
  fi
  if [[ -n "${out}" ]]; then printf '%s\n' "${out}" | sort -u; fi
}

# Derive every service name from docker-compose.yml (top-level services: keys).
# Pure awk, bash 3.2-safe. Used to tell a profile-only word from a service name.
_derive_all_services() {
  awk '/^services:/{s=1;next} /^[^ #]/{s=0} s && /^  [A-Za-z0-9_.-]+:[[:space:]]*(#.*)?$/{sub(/^  /,"");sub(/:.*/,"");print}' "${COMPOSE_FILE}"
}

# CHAOS-05 image-pin policy gate. Parses the compose file (pure parse, no
# daemon required) and fails if any service.image uses `:latest` or a bare
# untagged reference. Build-only services (no `image:` key) are skipped —
# pinning for them is enforced via the FROM directive in their Dockerfile.
# Returns 0 on clean compose file, 1 on policy violation.
_validate_pinned_tags() {
  if ! command -v python3 >/dev/null 2>&1; then
    echo "⚠️  python3 not found; skipping pin-policy gate (CHAOS-05)" >&2
    return 0
  fi
  local violations
  violations="$(python3 - "${COMPOSE_FILE}" <<'PY'
import sys
try:
    import yaml
except ImportError:
    # PyYAML unavailable — defer to pytest gate (tests/test_chaos_lab_image_pinning.py).
    sys.exit(0)
data = yaml.safe_load(open(sys.argv[1]).read()) or {}
bad = []
for name, svc in (data.get("services") or {}).items():
    if not isinstance(svc, dict):
        continue
    img = svc.get("image")
    if img is None:
        continue
    if img.endswith(":latest") or ":" not in img:
        bad.append(f"{name}: {img}")
print("\n".join(bad))
PY
)"
  if [[ -n "${violations}" ]]; then
    echo "❌ CHAOS-05 violation — chaos-lab images must be pinned (no :latest, no bare names):" >&2
    echo "${violations}" | sed 's/^/    /' >&2
    return 1
  fi
  return 0
}

# --- Stale locally-built image detection -------------------------------------
#
# `up` runs `compose up -d`, which reuses any existing image regardless of how
# far the repo has moved. Every service with a `build:` key in docker-compose.yml
# is built locally from this checkout; the rest are pinned public images. Only
# the images built from the repo root with sensor.Dockerfile (`COPY . /quirk/`)
# carry QU.I.R.K.'s own scanner code: `segnet-prober`, `mh-prober` and
# `dnssec-prober`. A stale fixture image only serves an old fixture; a stale
# prober silently scans with old scanner code. This check covers `mh-prober`
# (multihost profile) and `dnssec-prober` (dnssec profile). It does not cover
# `segnet-prober` yet (Phase 283, DIST-02): rebuild that one by hand after
# scanner changes. tests/test_lab_prober_stale_282.py derives the sensor-built
# services from compose and fails when one is neither listed here nor named in
# that test with a reason.
#
# That is not hypothetical: on 2026-09-14 a multihost scan reported a confident
# 91/100 from a prober built before the v3 scoring change. The same evidence
# scores 15/100 under v3. Exit 0, eleven artifacts, no warning of any kind.
#
# This warns; it does not rebuild. A blanket rebuild would cost a 1.4 GB build
# context on every `up` even on a cache hit. Pass `--build` (forwarded to
# compose, and it rebuilds every locally built service of the chosen profiles)
# when the warning fires, or rebuild just the prober:
#   docker compose -p chaoslab --profile multihost build mh-prober
#   docker compose -p chaoslab --profile dnssec build dnssec-prober
# Each entry is profile:service.
_PROBER_STALE_CHECKS=("multihost:mh-prober" "dnssec:dnssec-prober")

# _warn_if_prober_stale [the words after `up`]: a prober counts as chosen when its profile is
# in PROFILE_ARGS or when it is named, because compose enables a named service's own profile.
# Naming only other services starts no prober, so there is nothing to warn about then.
_warn_if_prober_stale() {
  command -v docker >/dev/null 2>&1 || return 0
  command -v git >/dev/null 2>&1 || return 0
  command -v python3 >/dev/null 2>&1 || return 0

  local entry profile service image created commit_ts repo_root word named=""
  # Derived from BASH_SOURCE, not from `..` of the CWD: the rest of this script
  # assumes it is run from the lab directory, but a warning that silently stops
  # working when it is not would be worse than no warning.
  repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 0
  # Newest commit touching scanner code. If the working tree is dirty this is
  # still a lower bound -- uncommitted changes are strictly newer.
  commit_ts="$(git -C "${repo_root}" log -1 --format=%ct -- quirk/ 2>/dev/null)" || return 0
  [ -n "${commit_ts}" ] || return 0

  # _up_services is the service list the `up` branch derived; `all` takes no service names.
  for word in "$@"; do
    if grep -Fxq -- "${word}" <<<"${_up_services:-}"; then named=1; fi
  done

  for entry in "${_PROBER_STALE_CHECKS[@]}"; do
    profile="${entry%%:*}"
    service="${entry#*:}"
    case " $* " in
      *" ${service} "*) ;;
      *)
        [ -z "${named}" ] || continue
        case "${PROFILE_ARGS}" in *"${profile}"*) ;; *) continue ;; esac ;;
    esac
    image="${PROJECT_NAME}-${service}"
    created="$(docker image inspect -f '{{.Created}}' "${image}" 2>/dev/null)" || continue
    [ -n "${created}" ] || continue
    _warn_one_prober "${image}" "${created}" "${commit_ts}" "$*"
  done
}

_warn_one_prober() {
  local image="$1" created="$2" commit_ts="$3" words="$4"

  # Date math in python3 rather than `date`: the -j/-f vs -d split between
  # macOS and GNU makes portable epoch conversion in shell genuinely awkward,
  # and docker reports nanosecond-precision RFC3339 that BSD date rejects.
  if python3 -c "
import sys, datetime
raw = sys.argv[1].strip().replace('Z', '+00:00')
head, sep, rest = raw.partition('.')
if sep:  # trim sub-second precision to 6 digits for fromisoformat
    frac = rest[:6].ljust(6, '0')
    tz = rest.lstrip('0123456789')
    raw = f'{head}.{frac}{tz}'
built = datetime.datetime.fromisoformat(raw).timestamp()
sys.exit(0 if built < float(sys.argv[2]) else 1)
" "${created}" "${commit_ts}" 2>/dev/null; then
    echo "⚠️  Image '${image}' was built BEFORE the newest commit touching quirk/." >&2
    echo "    It will scan with stale scanner code and report a score from whatever" >&2
    echo "    model was current when it was built -- silently, exit 0, no warning in" >&2
    echo "    the scan itself. Check the 'Scoring model' / 'Scanner build' rows in the" >&2
    echo "    scan summary, and rebuild with:" >&2
    echo "      PROFILE_ARGS=\"${PROFILE_ARGS}\" ./lab.sh up --build${words:+ ${words}}" >&2
  fi
}

cmd="${1:-}"
shift || true

case "${cmd}" in
  up)
    # D-10: a positional word is a compose SERVICE name. Refuse profile-only
    # words (and "core") before any side effect. Words are compared by exact
    # string equality against compose-derived lists, never eval'd or globbed.
    _up_profiles="$(_derive_all_profiles)"
    _up_services="$(_derive_all_services)" || _up_services=""
    if [[ -z "${_up_profiles}" || -z "${_up_services}" ]]; then
      # The guard is a convenience: without both lists, warn and let compose decide.
      echo "⚠️  Could not derive profiles or services from ${COMPOSE_FILE}; not checking for profile names after \"up\"" >&2
      _up_profiles=""
    fi
    _up_refused=""
    _up_core=0
    for _up_word in "$@"; do
      case "${_up_word}" in -*) continue ;; esac
      if [[ "${_up_word}" == "core" ]]; then
        _up_core=1
      elif grep -Fxq -- "${_up_word}" <<<"${_up_profiles}"; then
        if grep -Fxq -- "${_up_word}" <<<"${_up_services}"; then
          case "${_up_word}" in
            ldaps|registry)
              echo "ℹ️  ${_up_word}: starts the service only; use PROFILE_ARGS=\"--profile ${_up_word}\" for its seed" ;;
          esac
        else
          _up_refused="${_up_refused} --profile ${_up_word}"
        fi
      fi
    done
    if [[ "${_up_core}" == "1" ]]; then
      echo "❌ core is not a profile: the core services are the default. Run: ./lab.sh up" >&2
      exit 2
    fi
    if [[ -n "${_up_refused}" ]]; then
      echo "❌ Refusing to start: a positional word is passed to docker compose as a SERVICE name, and these are profiles, not services." >&2
      echo "   Use: PROFILE_ARGS=\"${_up_refused# }\" ./lab.sh up" >&2
      exit 2
    fi
    if ! _validate_pinned_tags; then
      echo "❌ Refusing to start: pin policy violation (CHAOS-05)." >&2
      exit 1
    fi
    ensure_lab_certs
    ensure_profile_certs
    # Warn BEFORE starting, so the operator can re-run with --build rather than
    # discover it after a scan has already produced a plausible wrong number.
    # Skipped when --build was passed, since that rebuild resolves it.
    case " $* " in *" --build "*) ;; *) _warn_if_prober_stale "$@" ;; esac
    echo "🚀 Starting lab: project=${PROJECT_NAME} file=${COMPOSE_FILE} profiles='${PROFILE_ARGS}'"
    # samba-dc is the kerberos profile's KDC service, started by name.
    case " ${PROFILE_ARGS} $* " in *kerberos*|*" samba-dc "*) _kdc_remap_notice ;; esac
    # "$@" forwards compose flags -- notably `--build`, which `up` previously
    # had no way to reach, making a stale locally-built prober unavoidable
    # without dropping to raw `docker compose`.
    compose up -d "$@"
    echo "✅ Lab started."
    compose ps
    ;;
  all)
    if ! _validate_pinned_tags; then
      echo "❌ Refusing to start: pin policy violation (CHAOS-05)." >&2
      exit 1
    fi
    ensure_lab_certs
    ensure_profile_certs
    # Portable across bash 3.2 (macOS default) — `mapfile` is bash 4+.
    _profiles=()
    while IFS= read -r _p; do
      [[ -n "${_p}" ]] && _profiles+=("${_p}")
    done < <(_derive_all_profiles)
    if [[ ${#_profiles[@]} -eq 0 ]]; then
      echo "❌ Could not derive profiles from ${COMPOSE_FILE}" >&2
      exit 1
    fi
    # macOS ships its own KDC bound to *:88, so the `kerberos` profile publishes its KDC
    # on host port 10088 there. `all` still skips it on Darwin unless the user explicitly
    # opts in (KDC_HOST_PORT remap, ledger
    # 261023-chaos-lab-kerberos-profile-healthcheck-and-port-88). The skip is kept so a
    # default `all` does not start a KDC the operator did not ask for.
    #
    # NOTE (2026-09-17): this skip applies to the standalone `kerberos` profile only,
    # because that profile publishes a KDC host port (88, or 10088 on macOS). The
    # `multihost` profile's mh-kdc runs the same image with no published ports, so it is
    # NOT filtered here — multihost Kerberos works on macOS. Three provisioning bugs
    # were fixed in samba/ to make either profile start at all (packaged smb.conf role
    # mismatch, missing samba-ad-provision, and overlayfs NT-ACL xattr); before that
    # the kerberos profile could not provision on any platform.
    _skipped=""
    if [[ "$(uname -s)" == "Darwin" && "${LAB_INCLUDE_KERBEROS:-0}" != "1" ]]; then
      _filtered=()
      for p in "${_profiles[@]}"; do
        if [[ "$p" == "kerberos" ]]; then
          _skipped="kerberos"
        else
          _filtered+=("$p")
        fi
      done
      _profiles=("${_filtered[@]}")
    fi
    ALL_PROFILES=""
    for p in "${_profiles[@]}"; do ALL_PROFILES+=" --profile $p"; done
    # Assign explicitly so the .env-sourced PROFILE_ARGS can't shadow this.
    PROFILE_ARGS="${ALL_PROFILES}"
    echo "🔥 Starting ALL profiles: project=${PROJECT_NAME} file=${COMPOSE_FILE}"
    echo "   Profiles: ${_profiles[*]}"
    if [[ -n "${_skipped}" ]]; then
      echo "   ⏭  Skipped on macOS: ${_skipped} (set LAB_INCLUDE_KERBEROS=1 to include it on host port 10088; ledger 261023-chaos-lab-kerberos-profile-healthcheck-and-port-88)"
    else
      case " ${PROFILE_ARGS} " in *kerberos*) _kdc_remap_notice ;; esac
    fi
    # `all` includes the multihost profile, so it starts the locally-built
    # prober and carries the same stale-image hazard as `up`. Same treatment.
    case " $* " in *" --build "*) ;; *) _warn_if_prober_stale ;; esac
    compose up -d "$@"
    echo "✅ Full chaos lab started."
    compose ps
    ;;
  profiles)
    _all_profiles="$(_derive_all_profiles)"
    if [[ -z "${_all_profiles}" ]]; then
      echo "❌ Could not derive profiles from ${COMPOSE_FILE}" >&2
      exit 1
    fi
    printf '%s\n' "${_all_profiles}"
    ;;
  certs)
    ensure_lab_certs
    ensure_profile_certs
    echo "✅ Chaos-lab certs materialized (mTLS CA/client + email + grpc-tls)."
    ;;
  down)
    echo "🧯 Stopping lab: project=${PROJECT_NAME}"
    compose --profile "*" down --remove-orphans
    echo "✅ Lab stopped."
    ;;
  reset)
    echo "♻️ Resetting lab (down -v + up -d): project=${PROJECT_NAME}"
    compose --profile "*" down -v --remove-orphans
    ensure_lab_certs
    ensure_profile_certs
    case " ${PROFILE_ARGS} " in *kerberos*) _kdc_remap_notice ;; esac
    compose up -d
    echo "✅ Lab reset complete."
    compose ps
    ;;
  status)
    echo "📦 Lab status: project=${PROJECT_NAME}"
    compose ps
    echo ""
    echo "🔌 Published ports:"
    docker ps --filter "label=com.docker.compose.project=${PROJECT_NAME}" \
      --format "table {{.Names}}\t{{.Ports}}\t{{.Status}}"
    ;;
  logs)
    svc="${1:-}"
    if [[ -n "${svc}" ]]; then
      echo "📜 Tailing logs for service: ${svc} (project=${PROJECT_NAME})"
      compose logs -f --tail=200 "${svc}"
    else
      echo "📜 Tailing logs for all services (project=${PROJECT_NAME})"
      compose logs -f --tail=200
    fi
    ;;
  clean)
    echo "🧹 Cleaning up stopped containers for project=${PROJECT_NAME}"
    # Remove stopped containers belonging to this compose project
    docker ps -a --filter "label=com.docker.compose.project=${PROJECT_NAME}" --filter "status=exited" -q | xargs -r docker rm
    echo "🧽 Pruning dangling images/networks (safe):"
    docker system prune -f
    echo "✅ Clean complete."
    ;;
  distributed)
    # Distributed multi-segment topology — separate compose file + project name.
    # COMPOSE_FILE and PROJECT_NAME are reassigned here so the compose() helper
    # and _validate_pinned_tags both pick up the distributed file.
    # These reassignments are scoped to this arm only; they do NOT affect
    # the main up/all/ALL_PROFILES paths (LAB-03 no-drift guarantee).
    COMPOSE_FILE="$(dirname "$0")/docker-compose.distributed.yml"
    PROJECT_NAME="quirk-dist"
    PROFILE_ARGS=""  # no --profile flags for distributed topology
    subcmd="${1:-up}"
    shift || true
    case "${subcmd}" in
      up)
        if ! _validate_pinned_tags; then
          echo "❌ Refusing to start: pin policy violation (CHAOS-05)." >&2
          exit 1
        fi
        echo "🚀 Starting distributed lab: project=${PROJECT_NAME} file=${COMPOSE_FILE}"
        compose up -d "$@"
        echo "✅ Distributed lab started."
        compose ps
        ;;
      down)
        echo "🧯 Stopping distributed lab: project=${PROJECT_NAME}"
        compose down --remove-orphans "$@"
        echo "✅ Distributed lab stopped."
        ;;
      status)
        echo "📦 Distributed lab status: project=${PROJECT_NAME}"
        compose ps
        ;;
      logs)
        svc="${1:-}"
        if [[ -n "${svc}" ]]; then
          echo "📜 Tailing logs for service: ${svc} (project=${PROJECT_NAME})"
          compose logs -f --tail=200 "${svc}"
        else
          echo "📜 Tailing logs for all services (project=${PROJECT_NAME})"
          compose logs -f --tail=200
        fi
        ;;
      e2e)
        echo "🧪 Running distributed E2E: enroll → push → merge"
        bash "$(dirname "$0")/scripts/distributed-e2e.sh" "$@"
        ;;
      *)
        echo "❌ Unknown distributed subcommand: ${subcmd}"
        echo "  Valid subcommands: up, down, status, logs [service], e2e"
        exit 1
        ;;
    esac
    ;;
  ""|-h|--help|help)
    usage
    ;;
  *)
    echo "❌ Unknown command: ${cmd}"
    usage
    exit 1
    ;;
esac