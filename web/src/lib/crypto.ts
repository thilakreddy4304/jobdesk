import "server-only";
import { createCipheriv, randomBytes } from "node:crypto";

/**
 * Encrypts the source-portal password with AES-256-GCM.
 * Output: base64(iv[12] || ciphertext || tag[16]), which is the layout Python's
 * cryptography AESGCM.decrypt(iv, ciphertext||tag) expects in the worker.
 * CRED_ENCRYPTION_KEY: 32 random bytes, base64 (`openssl rand -base64 32`).
 */
export function encryptSecret(plain: string): string {
  const key = Buffer.from(process.env.CRED_ENCRYPTION_KEY ?? "", "base64");
  if (key.length !== 32) throw new Error("CRED_ENCRYPTION_KEY must be 32 bytes, base64-encoded");
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  const ct = Buffer.concat([cipher.update(plain, "utf8"), cipher.final()]);
  return Buffer.concat([iv, ct, cipher.getAuthTag()]).toString("base64");
}
