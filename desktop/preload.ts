import { contextBridge, ipcRenderer } from 'electron';

type ScreenPermission = 'granted' | 'denied' | 'unsupported';

const electronAPI = {
  pickDirectory: (): Promise<string | null> => ipcRenderer.invoke('mp:pick-directory'),
  checkScreenCapturePermission: (): Promise<ScreenPermission> =>
    ipcRenderer.invoke('mp:check-screen-permission'),
  revealInFileManager: (relativePath: string): Promise<void> =>
    ipcRenderer.invoke('mp:reveal-in-file-manager', relativePath),
};

contextBridge.exposeInMainWorld('electronAPI', electronAPI);
