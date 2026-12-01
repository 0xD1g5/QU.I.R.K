import hashlib
import hmac
import random
import secrets
import ssl

from Crypto.Cipher import AES, ARC4, DES, DES3
from Crypto.PublicKey import RSA
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers import algorithms, modes


def hashes(data, key):
    # ruleid: quirk.python.weak-hash.md5
    a = hashlib.md5(data)
    # ruleid: quirk.python.weak-hash.md5
    b = hashlib.new("md5", data)
    # ruleid: quirk.python.weak-hash.md5
    c = hmac.new(key, data, hashlib.md5)
    # ruleid: quirk.python.weak-hash.sha1
    d = hashlib.sha1(data)
    # ruleid: quirk.python.weak-hash.sha1
    e = hashlib.new("sha1", data)
    # ruleid: quirk.python.weak-hash.sha1
    f = hmac.new(key, data, digestmod=hashlib.sha1)
    # ok: quirk.python.weak-hash.md5, quirk.python.weak-hash.sha1
    g = hashlib.sha256(data)
    return a, b, c, d, e, f, g


def ciphers(key, data):
    # ruleid: quirk.python.weak-cipher.des
    c1 = DES.new(key, DES.MODE_CBC)
    # ruleid: quirk.python.weak-cipher.3des
    c2 = DES3.new(key, DES3.MODE_CBC)
    # ruleid: quirk.python.weak-cipher.3des
    c3 = algorithms.TripleDES(key)
    # ruleid: quirk.python.weak-cipher.rc4
    c4 = ARC4.new(key)
    # ruleid: quirk.python.weak-cipher.rc4
    c5 = algorithms.ARC4(key)
    # ok: quirk.python.weak-cipher.des, quirk.python.weak-cipher.3des, quirk.python.weak-cipher.rc4
    c6 = AES.new(key, AES.MODE_GCM)
    return c1, c2, c3, c4, c3, c4, c5, c6


def modes_of_operation(key):
    # ruleid: quirk.python.ecb-mode
    m1 = AES.new(key, AES.MODE_ECB)
    # ruleid: quirk.python.weak-cipher.des, quirk.python.ecb-mode
    m2 = DES.new(key, DES.MODE_ECB)
    # ruleid: quirk.python.ecb-mode
    m3 = modes.ECB()
    # ok: quirk.python.ecb-mode
    m4 = modes.GCM(b"123456789012")
    return m1, m2, m3, m4


def rsa_keys():
    # ruleid: quirk.python.weak-key-size.rsa
    k1 = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    # ruleid: quirk.python.weak-key-size.rsa
    k2 = RSA.generate(1024)
    # ok: quirk.python.weak-key-size.rsa
    k3 = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    # ok: quirk.python.weak-key-size.rsa
    k4 = RSA.generate(4096)
    return k1, k2, k3, k4


# ruleid: quirk.python.hardcoded-key
AES_KEY = b"mysecretkey12345"
# ruleid: quirk.python.hardcoded-key
API_SECRET = "sk-1234567890abcdef1234567890abcdef"
# ruleid: quirk.python.hardcoded-key.pem
HARDCODED_RSA_KEY = """-----BEGIN RSA PRIVATE KEY-----
MIIEowIBAAKCAQEA2a2rwplBQLF29amygykEMmYz0+Kcj3bKBp29T2rFOvkGpC4H
-----END RSA PRIVATE KEY-----"""
# ok: quirk.python.hardcoded-key
SERVICE_NAME = "inventory"
# ok: quirk.python.hardcoded-key
KEY_FILE_HINT = ""
# ok: quirk.python.hardcoded-key
MONKEY_BREED = "capuchin-monkey"
# ok: quirk.python.hardcoded-key
KEYBOARD_LAYOUT = "dvorak-simplified"
# ok: quirk.python.hardcoded-key
KEY_PREFIX = "user:settings:"
# ok: quirk.python.hardcoded-key
PASSWORD_FIELD = "password_hash"


def randomness():
    # ruleid: quirk.python.insecure-random
    t1 = random.choice("abcdef")
    # ruleid: quirk.python.insecure-random
    t2 = random.randint(0, 9)
    # ruleid: quirk.python.insecure-random
    t3 = random.random()
    # ruleid: quirk.python.insecure-random
    t4 = random.getrandbits(32)
    # ruleid: quirk.python.insecure-random
    random.seed(1)
    # ok: quirk.python.insecure-random
    t5 = secrets.token_hex(16)
    return t1, t2, t3, t4, t5


def tls_contexts():
    # ok: quirk.python.legacy-tls
    c1 = ssl.SSLContext(ssl.PROTOCOL_SSLv23)
    # ruleid: quirk.python.legacy-tls
    c3 = ssl.SSLContext(ssl.PROTOCOL_SSLv2)
    # ruleid: quirk.python.legacy-tls
    c4 = ssl.SSLContext(ssl.PROTOCOL_SSLv3)
    # ruleid: quirk.python.legacy-tls
    c4.minimum_version = ssl.TLSVersion.SSLv3
    # ruleid: quirk.python.legacy-tls
    c1.minimum_version = ssl.TLSVersion.TLSv1
    # ruleid: quirk.python.legacy-tls
    c1.minimum_version = ssl.TLSVersion.TLSv1_1
    # ruleid: quirk.python.legacy-tls
    c2 = ssl.SSLContext(ssl.PROTOCOL_TLSv1)
    # ok: quirk.python.legacy-tls
    c1.minimum_version = ssl.TLSVersion.TLSv1_2
    return c1, c2, c3, c4
