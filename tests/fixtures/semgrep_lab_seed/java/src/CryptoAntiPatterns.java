
import java.security.MessageDigest;
import java.util.Random;
import javax.crypto.Cipher;
import javax.crypto.spec.SecretKeySpec;

public class CryptoAntiPatterns {

    // ANTI-PATTERN: MD5 for password hashing
    public static String hashMD5(String input) throws Exception {
        MessageDigest md = MessageDigest.getInstance("MD5");
        byte[] hash = md.digest(input.getBytes());
        StringBuilder sb = new StringBuilder();
        for (byte b : hash) sb.append(String.format("%02x", b));
        return sb.toString();
    }

    // ANTI-PATTERN: DES encryption (56-bit key, quantum-vulnerable and classically weak)
    public static byte[] encryptDES(byte[] key, byte[] data) throws Exception {
        SecretKeySpec keySpec = new SecretKeySpec(key, "DES");
        Cipher cipher = Cipher.getInstance("DES/ECB/PKCS5Padding");
        cipher.init(Cipher.ENCRYPT_MODE, keySpec);
        return cipher.doFinal(data);
    }

    // ANTI-PATTERN: java.util.Random for security-sensitive token
    public static int generatePin() {
        Random rng = new Random();
        return rng.nextInt(9000) + 1000;
    }

    // ANTI-PATTERN: hardcoded secret key
    private static final String SECRET_KEY = "mysecretkey12345";
    private static final String API_TOKEN = "Bearer eyJhbGciOiJub25lIn0.eyJzdWIiOiJhZG1pbiJ9.";
}
