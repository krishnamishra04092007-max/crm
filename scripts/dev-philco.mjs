import { spawn } from "node:child_process";
import path from "node:path";

const pyHost = process.env.PHILCO_API_HOST || "127.0.0.1";
const pyPort = process.env.PHILCO_API_PORT || "8001";

function pipeWithPrefix(stream, prefix, target) {
  let buf = "";
  stream.on("data", (chunk) => {
    buf += chunk.toString();
    const lines = buf.split(/\r?\n/);
    buf = lines.pop() ?? "";
    for (const line of lines) {
      target.write(`[${prefix}] ${line}\n`);
    }
  });
  stream.on("end", () => {
    if (buf) target.write(`[${prefix}] ${buf}\n`);
  });
}

const pyProc = spawn(
  "python",
  ["-m", "uvicorn", "backend.philco_main:app", "--host", pyHost, "--port", pyPort, "--reload"],
  {
    stdio: ["inherit", "pipe", "pipe"],
    env: { ...process.env, PYTHONUNBUFFERED: "1" },
  }
);
pipeWithPrefix(pyProc.stdout, "philco-api", process.stdout);
pipeWithPrefix(pyProc.stderr, "philco-api", process.stderr);

const npmCmd = process.platform === "win32" ? "npm.cmd" : "npm";
const webProc = spawn(npmCmd, ["--prefix", "philco-frontend", "run", "dev"], {
  stdio: ["inherit", "pipe", "pipe"],
  cwd: process.cwd(),
  shell: process.platform === "win32",
  env: {
    ...process.env,
    VITE_DATA_MODE: process.env.VITE_DATA_MODE || "api",
    VITE_API_BASE_URL: process.env.VITE_API_BASE_URL || `http://localhost:${pyPort}/api/philco`,
  },
});
pipeWithPrefix(webProc.stdout, "philco-web", process.stdout);
pipeWithPrefix(webProc.stderr, "philco-web", process.stderr);

let shuttingDown = false;
function shutdown(signal) {
  if (shuttingDown) return;
  shuttingDown = true;
  if (!pyProc.killed) pyProc.kill(signal);
  if (!webProc.killed) webProc.kill(signal);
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
  if (!shuttingDown) {
    console.error(`[philco-api] exited with code ${code ?? 0}`);
    shutdown("SIGTERM");
    process.exit(code ?? 1);
  }
});

webProc.on("exit", (code) => {
  if (!shuttingDown) {
    console.error(`[philco-web] exited with code ${code ?? 0}`);
    shutdown("SIGTERM");
    process.exit(code ?? 0);
  }
});
