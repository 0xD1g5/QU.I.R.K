
import hashlib
from Crypto.Cipher import DES, ARC4
from Crypto.Cipher import AES

# ANTI-PATTERN: MD5 for integrity check
def verify_password(password, stored_hash):
    return hashlib.md5(password.encode()).hexdigest() == stored_hash

# ANTI-PATTERN: SHA1 for signing
def sign_data(data):
    return hashlib.sha1(data).hexdigest()

# ANTI-PATTERN: DES encryption
def encrypt_des(key, data):
    cipher = DES.new(key, DES.MODE_ECB)
    return cipher.encrypt(data)

# ANTI-PATTERN: RC4 stream cipher
def encrypt_rc4(key, data):
    cipher = ARC4.new(key)
    return cipher.encrypt(data)

# ANTI-PATTERN: AES in ECB mode (no IV)
def encrypt_aes_ecb(key, data):
    cipher = AES.new(key, AES.MODE_ECB)
    return cipher.encrypt(data)
