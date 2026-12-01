
import ssl
import socket

# ANTI-PATTERN: Explicit TLS 1.0 version pinning
def create_legacy_ssl_context():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1  # TLS 1.0 deprecated
    return ctx

# ANTI-PATTERN: SSLv2/SSLv3 method reference
def create_insecure_context():
    ctx = ssl.SSLContext(ssl.PROTOCOL_SSLv23)
    ctx.verify_mode = ssl.CERT_NONE
    ctx.check_hostname = False
    return ctx

# ANTI-PATTERN: Explicit MD5 HMAC for message authentication
import hmac
import hashlib
def sign_message(key: bytes, message: bytes) -> bytes:
    return hmac.new(key, message, hashlib.md5).digest()
