import { cpSync, existsSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const staticSource = resolve(projectRoot, ".next/static");
const staticTarget = resolve(projectRoot, ".next/standalone/.next/static");

if (!existsSync(staticSource)) {
  throw new Error(`Next.js static build assets are missing at ${staticSource}`);
}

mkdirSync(dirname(staticTarget), { recursive: true });
cpSync(staticSource, staticTarget, { recursive: true, force: true });

const publicSource = resolve(projectRoot, "public");
const publicTarget = resolve(projectRoot, ".next/standalone/public");
if (existsSync(publicSource)) {
  cpSync(publicSource, publicTarget, { recursive: true, force: true });
}

console.log("Prepared standalone server with Next.js static and public assets.");
