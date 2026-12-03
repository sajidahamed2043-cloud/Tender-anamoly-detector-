#!/usr/bin/env node
/**
 * Zero-dependency full-stack dev runner for TenderGuard.
 * Starts FastAPI (port 8000, --reload) and React/Vite (port 5173) concurrently
 * with prefixed [API] / [WEB] logs and clean process-tree teardown on Ctrl+C.
 */

import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const isWindows = process.platform === "win32";
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, "..");
const dashboardDir = path.join(repoRoot, "tenderguard-dashboard");
const dataDir = path.join(repoRoot, "data");

function detectPython() {
  const venvPy = isWindows
    ? path.join(repoRoot, ".venv", "Scripts", "python.exe")
    : path.join(repoRoot, ".venv", "bin", "python");
  if (fs.existsSync(venvPy)) {
    return venvPy;
  }
  return isWindows ? "python" : "python3";
}

function pipePrefixed(stream, prefix, target) {
  let buffer = "";
  stream.on("data", (chunk) => {
    buffer += chunk.toString();
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      target.write(`${prefix} ${line}\n`);
    }
  });
  stream.on("end", () => {
    if (buffer.length > 0) {
      target.write(`${prefix} ${buffer}\n`);
      buffer = "";
    }
  });
}

function killTree(child) {
  if (!child || !child.pid || child.killed) return;
  try {
    if (isWindows) {
      spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], {
        stdio: "ignore",
      });
    } else {
      child.kill("SIGTERM");
    }
  } catch {
    // Process already exited
  }
}

const pythonExe = detectPython();

// 1. Ensure default sample dataset exists
const requiredCsvs = ["tenders.csv", "bids.csv", "vendors.csv"];
const missingCsv = requiredCsvs.some(
  (name) => !fs.existsSync(path.join(dataDir, name))
);
if (missingCsv) {
  console.log(
    "[TenderGuard] Sample dataset missing in data/. Generating default dataset..."
  );
  const gen = spawnSync(pythonExe, ["-m", "tenderguard.data_generator"], {
    cwd: repoRoot,
    stdio: "inherit",
  });
  if (gen.status !== 0) {
    console.error("[TenderGuard] Dataset generation failed.");
    process.exit(gen.status ?? 1);
  }
}

// 2. Ensure frontend node_modules exists
if (!fs.existsSync(path.join(dashboardDir, "node_modules"))) {
  console.log(
    "[TenderGuard] tenderguard-dashboard/node_modules missing. Running npm install..."
  );
  const inst = isWindows
    ? spawnSync("npm install --no-audit --no-fund", {
        cwd: dashboardDir,
        stdio: "inherit",
        shell: true,
      })
    : spawnSync("npm", ["install", "--no-audit", "--no-fund"], {
        cwd: dashboardDir,
        stdio: "inherit",
      });
  if (inst.status !== 0) {
    console.error("[TenderGuard] Frontend npm install failed.");
    process.exit(inst.status ?? 1);
  }
}

console.log("============================================================");
console.log("  TenderGuard Full-Stack Dev Server");
console.log(`  Python    : ${pythonExe}`);
console.log("  Dashboard : http://localhost:5173");
console.log("  API Docs  : http://127.0.0.1:8000/docs");
console.log("  Press Ctrl+C to stop both servers cleanly.");
console.log("============================================================");

const children = [];
let shuttingDown = false;

function shutdown(exitCode = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  console.log("\n[TenderGuard] Stopping API and Dashboard servers...");
  for (const child of children) {
    killTree(child);
  }
  console.log("[TenderGuard] All servers stopped cleanly.");
  process.exit(exitCode);
}

// 3. Spawn FastAPI backend (port 8000, --reload)
const apiProc = spawn(
  pythonExe,
  [
    "-m",
    "uvicorn",
    "tenderguard.api.app:app",
    "--host",
    "127.0.0.1",
    "--port",
    "8000",
    "--reload",
  ],
  {
    cwd: repoRoot,
    stdio: ["ignore", "pipe", "pipe"],
  }
);
children.push(apiProc);
pipePrefixed(apiProc.stdout, "[API]", process.stdout);
pipePrefixed(apiProc.stderr, "[API]", process.stderr);

// 4. Spawn React/Vite frontend (port 5173)
const webProc = isWindows
  ? spawn("npm run dev", {
      cwd: dashboardDir,
      stdio: ["ignore", "pipe", "pipe"],
      shell: true,
    })
  : spawn("npm", ["run", "dev"], {
      cwd: dashboardDir,
      stdio: ["ignore", "pipe", "pipe"],
    });
children.push(webProc);
pipePrefixed(webProc.stdout, "[WEB]", process.stdout);
pipePrefixed(webProc.stderr, "[WEB]", process.stderr);

for (const [label, proc] of [
  ["API", apiProc],
  ["WEB", webProc],
]) {
  proc.on("error", (err) => {
    console.error(`[${label}] Failed to start: ${err.message}`);
    shutdown(1);
  });
  proc.on("exit", (code, signal) => {
    if (!shuttingDown) {
      console.error(
        `[${label}] Exited unexpectedly (code=${code}, signal=${signal}).`
      );
      shutdown(code && code !== 0 ? code : 1);
    }
  });
}

process.on("SIGINT", () => shutdown(0));
process.on("SIGTERM", () => shutdown(0));
if (!isWindows) {
  process.on("SIGHUP", () => shutdown(0));
}
