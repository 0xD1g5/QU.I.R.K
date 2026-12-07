# Post-quantum leaf certificate fixtures (Phase 255, CLASS-03)

Self-signed leaf certificates whose public key and signature use the FIPS 204
(ML-DSA) and FIPS 205 (SLH-DSA) algorithm identifiers from the NIST sigAlgs arc
`2.16.840.1.101.3.4.3` (RFC 9881, RFC 9909). They drive
`tests/test_tls_leaf_cert_record_255.py`, which pins how
`quirk.scanner.tls_scanner._record_leaf_cert` records a PQC leaf on both
dependency lines (cryptography 46, where `public_key()` raises, and
cryptography 50, where it returns a key class QU.I.R.K. does not recognise).

Only the certificates are committed. Each key was written to a scratch key file
outside the repository and discarded; nothing in this folder can sign anything.

## Generator

Generated once on 2026-12-06 (macOS) with:

```
$ openssl version
OpenSSL 4.1.1 1 Dec 2026 (Library: OpenSSL 4.1.1 1 Dec 2026)
```

Any OpenSSL >= 3.5 can generate these. Commands, run from the repository root,
with `$SCRATCH` a directory outside the repository:

```
openssl req -x509 -newkey ML-DSA-44 -keyout "$SCRATCH/ml-dsa-44.key" -nodes \
  -out tests/fixtures/pqc_certs/ml-dsa-44.pem -days 36500 -subj "/CN=quirk-test-ml-dsa-44"
openssl req -x509 -newkey ML-DSA-65 -keyout "$SCRATCH/ml-dsa-65.key" -nodes \
  -out tests/fixtures/pqc_certs/ml-dsa-65.pem -days 36500 -subj "/CN=quirk-test-ml-dsa-65"
openssl req -x509 -newkey ML-DSA-87 -keyout "$SCRATCH/ml-dsa-87.key" -nodes \
  -out tests/fixtures/pqc_certs/ml-dsa-87.pem -days 36500 -subj "/CN=quirk-test-ml-dsa-87"
openssl req -x509 -newkey SLH-DSA-SHA2-128s -keyout "$SCRATCH/slh-dsa-sha2-128s.key" -nodes \
  -out tests/fixtures/pqc_certs/slh-dsa-sha2-128s.pem -days 36500 -subj "/CN=quirk-test-slh-dsa-sha2-128s"
```

The 100-year validity (to 2126-11-13) keeps the fixtures from expiring under the
tests. If you regenerate them, regenerate `expected.json` too.

## expected.json

`expected.json` holds, per file, the key OID, the signature OID (tbs and outer),
the validity dates (naive UTC ISO strings) and the SPKI SHA-256. Every value was
computed with the OpenSSL CLI, independently of QU.I.R.K. and of the Python
`cryptography` package, so the tests compare the scanner against an outside
measurement:

```
# SPKI SHA-256 (RFC 7469 pin-sha256 input)
openssl x509 -in <pem> -pubkey -noout | openssl pkey -pubin -outform DER | shasum -a 256
# validity
openssl x509 -in <pem> -noout -startdate -enddate -dateopt iso_8601
# OIDs: offsets of every OBJECT in the certificate DER ...
openssl asn1parse -in <pem> | grep 'prim: OBJECT'
# ... then the content octets at each offset are decoded to dotted form
# (base-128 arcs, first octet = 40*X + Y). OpenSSL 4.1.1 prints the names
# (ML-DSA-65 etc.); the dotted values match the NIST CSOR registry.
```
