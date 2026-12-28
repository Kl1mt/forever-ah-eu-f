// Compresses the built frontend once, for `file_server { precompressed }` in the Caddyfile:
// node precompress.mjs DIR. Caddy then sends them as they are (spec 10 section 8).
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { brotliCompressSync, gzipSync } from "node:zlib";

const dir = process.argv[2];
for (const name of readdirSync(dir, { recursive: true })) {
  if (!/\.(js|css|html|svg|json|txt|webmanifest)$/.test(name)) continue;
  const path = join(dir, name);
  const plain = readFileSync(path);
  if (plain.length < 512) continue;
  writeFileSync(`${path}.br`, brotliCompressSync(plain));
  writeFileSync(`${path}.gz`, gzipSync(plain, { level: 9 }));
}
