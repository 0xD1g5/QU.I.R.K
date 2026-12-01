import java.security.KeyPairGenerator;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Random;
import javax.crypto.Cipher;
import javax.crypto.spec.SecretKeySpec;
import javax.net.ssl.SSLContext;

public class CryptoFixture {

    // ruleid: quirk.java.hardcoded-key
    private static final String SECRET_KEY = "mysecretkey12345";
    // ruleid: quirk.java.hardcoded-key
    private static final String API_TOKEN = "Bearer eyJhbGciOiJub25lIn0.";
    // ok: quirk.java.hardcoded-key
    private static final String SERVICE_NAME = "inventory";
    // ok: quirk.java.hardcoded-key
    private static final String MONKEY_BREED = "capuchin-monkey";
    // ok: quirk.java.hardcoded-key
    private static final String KEYBOARD_LAYOUT = "dvorak-simplified";
    // ok: quirk.java.hardcoded-key
    private static final String KEY_PREFIX = "user:settings:";

    void hashes() throws Exception {
        // ruleid: quirk.java.weak-hash.md5
        MessageDigest a = MessageDigest.getInstance("MD5");
        // ruleid: quirk.java.weak-hash.sha1
        MessageDigest b = MessageDigest.getInstance("SHA-1");
        // ruleid: quirk.java.weak-hash.sha1
        MessageDigest c = MessageDigest.getInstance("SHA1");
        // ok: quirk.java.weak-hash.md5, quirk.java.weak-hash.sha1
        MessageDigest d = MessageDigest.getInstance("SHA-256");
    }

    void ciphers(byte[] key) throws Exception {
        // ruleid: quirk.java.weak-cipher.des, quirk.java.ecb-mode
        Cipher c1 = Cipher.getInstance("DES");
        // ruleid: quirk.java.weak-cipher.des, quirk.java.ecb-mode
        Cipher c2 = Cipher.getInstance("DES/ECB/PKCS5Padding");
        // ruleid: quirk.java.weak-cipher.des
        SecretKeySpec k1 = new SecretKeySpec(key, "DES");
        // ruleid: quirk.java.weak-cipher.3des
        Cipher c3 = Cipher.getInstance("DESede/CBC/PKCS5Padding");
        // ruleid: quirk.java.weak-cipher.3des
        SecretKeySpec k2 = new SecretKeySpec(key, "DESede");
        // ruleid: quirk.java.weak-cipher.rc4
        Cipher c4 = Cipher.getInstance("RC4");
        // ruleid: quirk.java.weak-cipher.rc4
        Cipher c5 = Cipher.getInstance("ARCFOUR");
        // ruleid: quirk.java.ecb-mode
        Cipher c6 = Cipher.getInstance("AES/ECB/PKCS5Padding");
        // ruleid: quirk.java.ecb-mode
        Cipher c8 = Cipher.getInstance("AES");
        // ruleid: quirk.java.ecb-mode
        Cipher c9 = Cipher.getInstance("Blowfish");
        // ruleid: quirk.java.weak-cipher.3des, quirk.java.ecb-mode
        Cipher c10 = Cipher.getInstance("DESede");
        // ok: quirk.java.weak-cipher.des, quirk.java.weak-cipher.3des, quirk.java.weak-cipher.rc4, quirk.java.ecb-mode
        Cipher c7 = Cipher.getInstance("AES/GCM/NoPadding");
    }

    void rsaKeys() throws Exception {
        KeyPairGenerator kpg = KeyPairGenerator.getInstance("RSA");
        // ruleid: quirk.java.weak-key-size.rsa
        kpg.initialize(1024);
        KeyPairGenerator ok = KeyPairGenerator.getInstance("RSA");
        // ok: quirk.java.weak-key-size.rsa
        ok.initialize(3072);
    }

    int randomness() {
        // ruleid: quirk.java.insecure-random
        Random r1 = new Random();
        // ruleid: quirk.java.insecure-random
        Random r2 = new Random(42L);
        // ok: quirk.java.insecure-random
        SecureRandom r3 = new SecureRandom();
        return r1.nextInt(10);
    }

    void tls() throws Exception {
        // ruleid: quirk.java.legacy-tls
        SSLContext s1 = SSLContext.getInstance("SSL");
        // ruleid: quirk.java.legacy-tls
        SSLContext s2 = SSLContext.getInstance("SSLv3");
        // ruleid: quirk.java.legacy-tls
        SSLContext s3 = SSLContext.getInstance("TLSv1");
        // ruleid: quirk.java.legacy-tls
        SSLContext s4 = SSLContext.getInstance("TLSv1.1");
        // ok: quirk.java.legacy-tls
        SSLContext s5 = SSLContext.getInstance("TLSv1.2");
    }
}
