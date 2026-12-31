import type { PlatformBridge } from './bridge';

type ScreenPermission = 'granted' | 'denied' | 'unsupported';

interface PreloadElectronAPI {
  pickDirectory(): Promise<string | null>;
  checkScreenCapturePermission(): Promise<ScreenPermission>;
  revealInFileManager(relativePath: string): Promise<void>;
}

interface ElectronWindow extends Window {
  electronAPI?: PreloadElectronAPI;
}

function getElectronApi(): PreloadElectronAPI | undefined {
  if (typeof window === 'undefined') {
    return undefined;
  }
  return (window as ElectronWindow).electronAPI;
}

export function isElectronRuntime(): boolean {
  return typeof getElectronApi() === 'object';
}

export const electronBridge: PlatformBridge = {
  runtime: 'electron',

  async pickDirectory(): Promise<string | null> {
    const bridge = getElectronApi();
    if (!bridge) {
      return null;
    }
    return bridge.pickDirectory();
  },

  async checkScreenCapturePermission(): Promise<ScreenPermission> {
    const bridge = getElectronApi();
    if (!bridge) {
      return 'unsupported';
    }
    return bridge.checkScreenCapturePermission();
  },

  async revealInFileManager(relativePath: string): Promise<void> {
    const bridge = getElectronApi();
    if (!bridge) {
      return;
    }
    await bridge.revealInFileManager(relativePath);
  },
};
