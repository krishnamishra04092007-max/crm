import { spawn } from "node:child_process";
import path from "node:path";

const mode = process.argv[2] === "start" ? "start" : "dev";
const pyHost = process.env.PYTHON_BACKEND_HOST || "127.0.0.1";
const pyPort = process.env.PYTHON_BACKEND_PORT || "8000";
const nextPort = process.env.PORT || "3000";

const nextBin = path.join(process.cwd(), "node_modules", "next", "dist", "bin", "next");

const pyArgs = [
  "-m",
  "uvicorn",
  "backend.main:app",
  "--host",
  pyHost,
  "--port",
  pyPort,
  ...(mode === "dev" ? ["--reload"] : []),
];

const pyProc = spawn("python", pyArgs, {
  stdio: "inherit",
  env: { ...process.env, PYTHONUNBUFFERED: "1" },
});

const nextProc = spawn("node", [nextBin, mode, "-p", nextPort], {
  stdio: "inherit",
  env: {
    ...process.env,
    PYTHON_BACKEND_URL: process.env.PYTHON_BACKEND_URL || `http://${pyHost}:${pyPort}`,
  },
});

function shutdown(signal) {
  if (!pyProc.killed) pyProc.kill(signal);
  if (!nextProc.killed) nextProc.kill(signal);
}

process.on("SIGINT", () => {
  shutdown("SIGINT");
  process.exit(0);
});
process.on("SIGTERM", () => {
  shutdown("SIGTERM");
  process.exit(0);
});

pyProc.on("exit", (code) => {
  if (code && code !== 0) {
    console.error(`[python-api] exited with code ${code}`);
    if (!nextProc.killed) nextProc.kill();
    process.exit(code);
  }
});

nextProc.on("exit", (code) => {
  if (!pyProc.killed) pyProc.kill();
  process.exit(code ?? 0);
});
