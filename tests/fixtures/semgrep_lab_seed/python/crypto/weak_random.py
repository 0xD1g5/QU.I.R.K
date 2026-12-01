
import random
import string

# ANTI-PATTERN: random.random() for security token generation
def generate_session_token():
    return "".join(random.choice(string.ascii_letters) for _ in range(32))

# ANTI-PATTERN: custom XOR-based encryption
def xor_encrypt(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))

# ANTI-PATTERN: home-rolled PRNG using time seed
import time
def weak_prng_seed():
    random.seed(int(time.time()))
    return random.randint(0, 2**32)

# ANTI-PATTERN: MD5 PRNG
def md5_prng(seed: str) -> str:
    import hashlib
    return hashlib.md5(seed.encode()).hexdigest()
