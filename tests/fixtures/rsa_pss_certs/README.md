# RSA-PSS leaf certificate fixtures (Phase 277, DETECT-18)

Self-signed leaf certificates whose public key is an `id-RSASSA-PSS` key
(OID 1.2.840.113549.1.1.10, RFC 4055) at 1024, 2048, 3072 and 4096 bits, plus one
plain RSA 2048 key (OID 1.2.840.113549.1.1.1) whose certificate carries a PSS
signature. They let the tests tell a key's own algorithm apart from the
algorithm its certificate was signed with. They drive
`tests/test_broker_tls_standin_277.py` and the key-classification tests of
Phase 277.

Only the certificates are committed. Each key was written to a scratch directory
outside the repository and deleted; nothing in this folder can sign anything.
`tests/test_broker_tls_standin_277.py` fails if any file here carries a
private-key PEM block.

| File | Public key | Signature |
|------|------------|-----------|
| `rsa-pss-1024.pem` | id-RSASSA-PSS, 1024 bit | RSASSA-PSS |
| `rsa-pss-2048.pem` | id-RSASSA-PSS, 2048 bit | RSASSA-PSS |
| `rsa-pss-3072.pem` | id-RSASSA-PSS, 3072 bit | RSASSA-PSS |
| `rsa-pss-4096.pem` | id-RSASSA-PSS, 4096 bit | RSASSA-PSS |
| `rsa-key-pss-signature-2048.pem` | rsaEncryption, 2048 bit | RSASSA-PSS |

## Generator

Generated once on 2026-12-27 (macOS) with:

```
$ openssl version
OpenSSL 4.1.1 1 Dec 2026 (Library: OpenSSL 4.1.1 1 Dec 2026)
```

Commands, run from the repository root, with `$SCRATCH` a directory outside the
repository (delete it afterwards):

```
for b in 1024 2048 3072 4096; do
  openssl req -x509 -newkey rsa-pss -pkeyopt rsa_keygen_bits:$b \
    -keyout "$SCRATCH/k$b.key" -nodes \
    -out tests/fixtures/rsa_pss_certs/rsa-pss-$b.pem -days 36500 \
    -subj "/CN=quirk-test-rsa-pss-$b"
done
openssl req -x509 -newkey rsa:2048 -sigopt rsa_padding_mode:pss -sha256 \
  -keyout "$SCRATCH/kp.key" -nodes \
  -out tests/fixtures/rsa_pss_certs/rsa-key-pss-signature-2048.pem -days 36500 \
  -subj "/CN=quirk-test-rsa-key-pss-signature-2048"
```

The certificates are valid for 100 years so no date check can turn them red.
The 1024-bit key is deliberately undersized.
