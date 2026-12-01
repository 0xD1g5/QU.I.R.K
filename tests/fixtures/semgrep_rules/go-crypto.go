package main

import (
	"crypto/aes"
	"crypto/des"
	"crypto/md5"
	"crypto/rand"
	"crypto/rc4"
	"crypto/rsa"
	"crypto/sha1"
	"crypto/sha256"
	"crypto/tls"
	mrand "math/rand"
)

// ruleid: quirk.go.hardcoded-key
const apiSecret = "sk-1234567890abcdef1234567890abcdef"

// ruleid: quirk.go.hardcoded-key
var aesKey = []byte("mysecretkey12345")

// ok: quirk.go.hardcoded-key
const serviceName = "inventory"

// ok: quirk.go.hardcoded-key
const monkeyBreed = "capuchin-monkey"

// ok: quirk.go.hardcoded-key
const keyboardLayout = "dvorak-simplified"

// ok: quirk.go.hardcoded-key
const passwordField = "password_hash"

func hashes(data []byte) {
	// ruleid: quirk.go.weak-hash.md5
	h1 := md5.New()
	// ruleid: quirk.go.weak-hash.md5
	h2 := md5.Sum(data)
	// ruleid: quirk.go.weak-hash.sha1
	h3 := sha1.New()
	// ruleid: quirk.go.weak-hash.sha1
	h4 := sha1.Sum(data)
	// ok: quirk.go.weak-hash.md5, quirk.go.weak-hash.sha1
	h5 := sha256.Sum256(data)
	_, _, _, _, _ = h1, h2, h3, h4, h5
}

func ciphers(key []byte) {
	// ruleid: quirk.go.weak-cipher.des
	c1, _ := des.NewCipher(key)
	// ruleid: quirk.go.weak-cipher.3des
	c2, _ := des.NewTripleDESCipher(key)
	// ruleid: quirk.go.weak-cipher.rc4
	c3, _ := rc4.NewCipher(key)
	// ok: quirk.go.weak-cipher.des, quirk.go.weak-cipher.3des, quirk.go.weak-cipher.rc4
	c4, _ := aes.NewCipher(key)
	_, _, _, _ = c1, c2, c3, c4
}

func ecb(key, dst, src []byte) {
	block, _ := aes.NewCipher(key)
	// ruleid: quirk.go.ecb-mode
	block.Encrypt(dst, src)
}

func rsaKeys() {
	// ruleid: quirk.go.weak-key-size.rsa
	k1, _ := rsa.GenerateKey(rand.Reader, 1024)
	// ok: quirk.go.weak-key-size.rsa
	k2, _ := rsa.GenerateKey(rand.Reader, 3072)
	_, _ = k1, k2
}

func randomness() {
	// ruleid: quirk.go.insecure-random
	a := mrand.Intn(256)
	// ruleid: quirk.go.insecure-random
	mrand.Seed(1)
	// ok: quirk.go.insecure-random
	buf := make([]byte, 16)
	// ok: quirk.go.insecure-random
	_, _ = rand.Read(buf)
	_ = a
}

func tlsConfigs() {
	// ruleid: quirk.go.legacy-tls
	c1 := &tls.Config{MinVersion: tls.VersionTLS10}
	// ruleid: quirk.go.legacy-tls
	c2 := &tls.Config{MinVersion: tls.VersionSSL30}
	// ok: quirk.go.legacy-tls
	c3 := &tls.Config{MinVersion: tls.VersionTLS12}
	_, _, _ = c1, c2, c3
}
