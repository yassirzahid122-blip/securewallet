// Small helpers for the end-to-end tests: talking to the API directly, TOTP codes, and
// photos of "checks" made on the spot.

import { createHmac, randomInt } from "node:crypto";
import { deflateSync } from "node:zlib";

const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};
export const API = env.API_URL ?? "http://localhost:8000";
export const PASSWORD = "demo-password-123"; // the demo seed's public password, never a real one
export const ALI = "demo-ali@example.com";
export const SARA = "demo-sara@example.com";
export const ADMIN = "e2e-admin@example.com";
export const ADMIN_PASSWORD = "e2e-admin-password-123";

export async function login(email: string, password = PASSWORD): Promise<string> {
  const response = await fetch(`${API}/auth/login`, {
    method: "POST",
    body: new URLSearchParams({ username: email, password }),
  });
  const body = (await response.json()) as { access_token?: string };
  if (!body.access_token) throw new Error(`login failed for ${email}: ${response.status}`);
  return body.access_token;
}

export async function api<T>(token: string, method: string, path: string, json?: unknown): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: json === undefined ? undefined : JSON.stringify(json),
  });
  if (!response.ok) throw new Error(`${method} ${path}: ${response.status} ${await response.text()}`);
  const text = await response.text(); // 204 has no body
  return (text ? JSON.parse(text) : undefined) as T;
}

/** RFC 6238 TOTP, as an authenticator app computes it: HMAC-SHA1 of the 30-second step. */
export function totp(secret: string, at = Date.now()): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const char of secret.replace(/=+$/, "").toUpperCase()) {
    bits += alphabet.indexOf(char).toString(2).padStart(5, "0");
  }
  const key = Buffer.from(bits.match(/.{8}/g)!.map((byte) => parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 1000 / 30)));
  const hmac = createHmac("sha1", key).update(counter).digest();
  const offset = hmac[hmac.length - 1]! & 0x0f;
  const number = (hmac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000;
  return String(number).padStart(6, "0");
}

/** A plain PNG of one random colour: a new "check" each run, never a duplicate. */
export function checkPhoto(width = 400, height = 180): Buffer {
  const [r, g, b] = [randomInt(256), randomInt(256), randomInt(256)];
  const row = Buffer.alloc(1 + width * 3);
  for (let x = 0; x < width; x++) row.set([r, g, b], 1 + x * 3);
  const pixels = Buffer.concat(Array.from({ length: height }, () => row));
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header.set([8, 2, 0, 0, 0], 8); // 8-bit RGB
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", header),
    chunk("IDAT", deflateSync(pixels)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

function chunk(type: string, data: Buffer): Buffer {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}

function crc32(data: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of data) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = crc & 1 ? (crc >>> 1) ^ 0xedb88320 : crc >>> 1;
  }
  return (crc ^ 0xffffffff) >>> 0;
}
