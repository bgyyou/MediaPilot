import { spawn, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { get as httpGet } from 'node:http';
import { createServer } from 'node:net';
import path from 'node:path';
import {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  shell,
  systemPreferences,
} from 'electron';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const HOST = '127.0.0.1';
const WINDOW_BACKGROUND = '#0A0A09';
const SESSION_TOKEN = randomBytes(24).toString('hex');
const SESSION_HEADER = 'X-MediaPilot-Session';
const HEALTH_TIMEOUT_MS = 45_000;
const KILL_GRACE_MS = 2_000;

let backendProcess: ChildProcess | null = null;
let backendPort = 0;
let mainWindow: BrowserWindow | null = null;
let killTimer: NodeJS.Timeout | null = null;
let quitting = false;

function findFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.once('error', reject);
    server.listen(0, HOST, () => {
      const address = server.address();
      const port = typeof address === 'object' && address ? address.port : 0;
      server.close(() => {
        if (port > 0) {
          resolve(port);
        } else {
          reject(new Error('Unable to allocate a local port for the MediaPilot backend.'));
        }
      });
    });
  });
}

function resolvePythonExecutable(): string {
  const configured = process.env.MEDIAPILOT_PYTHON?.trim();
  if (configured) {
    return configured;
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

function startBackend(port: number): ChildProcess {
  const python = resolvePythonExecutable();
  const args = [
    '-m',
    'uvicorn',
    'app.main:app',
    '--app-dir',
    path.join(REPO_ROOT, 'backend'),
    '--host',
    HOST,
    '--port',
    String(port),
  ];
  const child = spawn(python, args, {
    cwd: REPO_ROOT,
    env: {
      ...process.env,
      MEDIAPILOT_SESSION_TOKEN: SESSION_TOKEN,
      MEDIAPILOT_STUDIO_PORT: String(port),
    },
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  });
  child.once('exit', () => {
    backendProcess = null;
    if (!quitting && mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.close();
    }
  });
  return child;
}

function probeHealth(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const req = httpGet(
      { host: HOST, port, path: '/healthz', timeout: 2_000 },
      (res) => {
        res.resume();
        resolve(res.statusCode === 200);
      },
    );
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForBackend(port: number, timeoutMs: number): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await probeHealth(port)) {
      return true;
    }
    await new Promise((resolve) => setTimeout(resolve, 350));
  }
  return false;
}

function attachSessionHeader(urls: string[]): void {
  const { session } = mainWindow!.webContents;
  session.webRequest.onBeforeSendHeaders(
    { urls },
    (details, callback) => {
      details.requestHeaders[SESSION_HEADER] = SESSION_TOKEN;
      callback({ requestHeaders: details.requestHeaders });
    },
  );
}

function createWindow(): BrowserWindow {
  const win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 720,
    backgroundColor: WINDOW_BACKGROUND,
    title: 'MediaPilot',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  win.once('ready-to-show', () => win.show());
  win.on('closed', () => {
    mainWindow = null;
  });
  return win;
}

function resolveInsideRepo(relativePath: string): string | null {
  if (!relativePath || typeof relativePath !== 'string') {
    return null;
  }
  const resolved = path.resolve(REPO_ROOT, relativePath);
  const rootWithSep = REPO_ROOT.endsWith(path.sep) ? REPO_ROOT : `${REPO_ROOT}${path.sep}`;
  if (resolved !== REPO_ROOT && !resolved.startsWith(rootWithSep)) {
    return null;
  }
  return resolved;
}

function registerIpcHandlers(): void {
  ipcMain.handle('mp:pick-directory', async (): Promise<string | null> => {
    const options: Electron.OpenDialogOptions = {
      title: '选择导出目录',
      properties: ['openDirectory', 'createDirectory'],
    };
    const result = mainWindow
      ? await dialog.showOpenDialog(mainWindow, options)
      : await dialog.showOpenDialog(options);
    if (result.canceled || result.filePaths.length === 0) {
      return null;
    }
    return result.filePaths[0];
  });

  ipcMain.handle(
    'mp:check-screen-permission',
    async (): Promise<'granted' | 'denied' | 'unsupported'> => {
      if (process.platform === 'darwin') {
        const status = systemPreferences.getMediaAccessStatus('screen');
        return status === 'granted' ? 'granted' : 'denied';
      }
      return process.platform === 'win32' ? 'granted' : 'unsupported';
    },
  );

  ipcMain.handle('mp:reveal-in-file-manager', async (_event, relativePath: string): Promise<void> => {
    const target = resolveInsideRepo(relativePath);
    if (!target) {
      return;
    }
    shell.showItemInFolder(target);
  });
}

function terminateBackend(): void {
  const child = backendProcess;
  if (!child || child.killed || child.exitCode !== null) {
    return;
  }
  try {
    child.kill('SIGTERM');
  } catch {
    // Ignore already-exited child processes.
  }
  if (killTimer) {
    clearTimeout(killTimer);
  }
  killTimer = setTimeout(() => {
    try {
      if (child.exitCode === null) {
        child.kill('SIGKILL');
      }
    } catch {
      // Process already gone.
    }
    killTimer = null;
  }, KILL_GRACE_MS);
}

async function boot(): Promise<void> {
  backendPort = await findFreePort();
  backendProcess = startBackend(backendPort);

  mainWindow = createWindow();
  registerIpcHandlers();

  const healthy = await waitForBackend(backendPort, HEALTH_TIMEOUT_MS);
  const backendBaseUrl = `http://${HOST}:${backendPort}`;
  const devServerUrl = process.env.MEDIAPILOT_DEV_SERVER_URL?.trim();
  const targetUrl = devServerUrl && healthy ? devServerUrl : backendBaseUrl;
  const filterUrls = [`${backendBaseUrl}/*`];
  if (devServerUrl) {
    filterUrls.push(`${devServerUrl.replace(/\/$/, '')}/*`);
  }
  attachSessionHeader(filterUrls);
  await mainWindow.loadURL(targetUrl);
}

app.on('before-quit', () => {
  quitting = true;
  terminateBackend();
});

app.on('quit', () => {
  if (killTimer) {
    clearTimeout(killTimer);
    killTimer = null;
  }
});

app.on('window-all-closed', () => {
  quitting = true;
  terminateBackend();
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

process.on('exit', terminateBackend);
process.on('SIGINT', () => {
  quitting = true;
  terminateBackend();
  app.quit();
});

app.whenReady().then(boot).catch((error: unknown) => {
  const message = error instanceof Error ? error.message : String(error);
  dialog.showErrorBox('MediaPilot 启动失败', message);
  quitting = true;
  terminateBackend();
  app.quit();
});
