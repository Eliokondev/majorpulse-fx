// Zero-compile Electron wrapper for STRAND DESK AI.
// Load order: the backend-served PWA (http://127.0.0.1:8000), then the Vite dev/preview server
// (http://localhost:5173), then the built files (../frontend/dist/index.html) talking to the
// backend directly. Set STRAND_SPAWN_BACKEND=1 to have the window start the backend itself.
const { app, BrowserWindow, shell, Menu } = require("electron");
const { spawn } = require("node:child_process");
const http = require("node:http");
const path = require("node:path");
const fs = require("node:fs");

const ROOT = path.resolve(__dirname, "..");
const BACKEND = "http://127.0.0.1:8000";
const DEV = "http://localhost:5173";
const DIST = path.join(ROOT, "frontend", "dist", "index.html");
let backendProc = null;

function reachable(url, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get(url, (res) => { res.resume(); resolve(res.statusCode && res.statusCode < 500); });
    req.on("error", () => resolve(false));
    req.setTimeout(timeoutMs, () => { req.destroy(); resolve(false); });
  });
}

async function waitFor(url, seconds) {
  for (let i = 0; i < seconds * 2; i++) {
    if (await reachable(url)) return true;
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}

function spawnBackend() {
  const venvPy = process.platform === "win32" ? path.join(ROOT, ".venv", "Scripts", "python.exe") : path.join(ROOT, ".venv", "bin", "python");
  const py = fs.existsSync(venvPy) ? venvPy : process.platform === "win32" ? "python" : "python3";
  backendProc = spawn(py, ["-m", "uvicorn", "backend.api.main:app", "--host", "127.0.0.1", "--port", "8000"], { cwd: ROOT, stdio: "inherit" });
}

async function pickUrl() {
  if (await reachable(`${BACKEND}/api/health`)) {
    if (await reachable(`${BACKEND}/`)) return BACKEND; // backend also serves the built PWA
  }
  if (await reachable(DEV)) return DEV;
  if (process.env.STRAND_SPAWN_BACKEND === "1") {
    spawnBackend();
    if (await waitFor(`${BACKEND}/api/health`, 60)) return (await reachable(`${BACKEND}/`)) ? BACKEND : null;
  }
  return null;
}

async function createWindow() {
  const win = new BrowserWindow({
    width: 1480, height: 940, minWidth: 980, minHeight: 640, backgroundColor: "#090d16", title: "STRAND DESK AI",
    autoHideMenuBar: true, webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
  const url = await pickUrl();
  if (url) await win.loadURL(url);
  else if (fs.existsSync(DIST)) await win.loadFile(DIST);
  else await win.loadURL("data:text/html," + encodeURIComponent(
    "<body style='background:#090d16;color:#e2e8f0;font-family:monospace;padding:40px'><h2>STRAND DESK backend not running</h2>" +
    "<p>Run ./start.sh (or start.bat) in the strand-desk-ai folder, then reopen this window.</p></body>"));
}

app.whenReady().then(() => {
  Menu.setApplicationMenu(null);
  createWindow();
  app.on("activate", () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});
app.on("window-all-closed", () => { if (process.platform !== "darwin") app.quit(); });
app.on("quit", () => { if (backendProc) backendProc.kill(); });
