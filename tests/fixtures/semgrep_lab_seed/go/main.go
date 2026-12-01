
package main

import (
	"crypto/md5"
	"crypto/des"
	"crypto/rc4"
	"crypto/sha1"
	"fmt"
	"math/rand"
)

// ANTI-PATTERN: MD5 hash for security
func hashWithMD5(data []byte) []byte {
	h := md5.New()
	h.Write(data)
	return h.Sum(nil)
}

// ANTI-PATTERN: SHA1 for signing
func hashWithSHA1(data []byte) []byte {
	h := sha1.New()
	h.Write(data)
	return h.Sum(nil)
}

// ANTI-PATTERN: DES cipher
func encryptDES(key, plaintext []byte) ([]byte, error) {
	block, err := des.NewCipher(key)
	if err != nil {
		return nil, err
	}
	ciphertext := make([]byte, len(plaintext))
	block.Encrypt(ciphertext, plaintext)
	return ciphertext, nil
}

// ANTI-PATTERN: RC4 stream cipher
func encryptRC4(key, plaintext []byte) ([]byte, error) {
	cipher, err := rc4.NewCipher(key)
	if err != nil {
		return nil, err
	}
	ciphertext := make([]byte, len(plaintext))
	cipher.XORKeyStream(ciphertext, plaintext)
	return ciphertext, nil
}

// ANTI-PATTERN: math/rand for security (not crypto/rand)
func generateToken() string {
	token := make([]byte, 16)
	for i := range token {
		token[i] = byte(rand.Intn(256))
	}
	return fmt.Sprintf("%x", token)
}

func main() {
	fmt.Println("Crypto anti-pattern demo")
	_ = hashWithMD5([]byte("test"))
	_ = hashWithSHA1([]byte("test"))
	fmt.Println(generateToken())
}
