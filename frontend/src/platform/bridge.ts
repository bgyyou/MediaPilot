import { electronBridge, isElectronRuntime } from './electronBridge';
import { webBridge } from './webBridge';

export interface PlatformBridge {
  readonly runtime: 'web' | 'electron';
  pickDirectory(): Promise<string | null>;
  checkScreenCapturePermission(): Promise<'granted' | 'denied' | 'unsupported'>;
  revealInFileManager(relativePath: string): Promise<void>;
}

export function getPlatformBridge(): PlatformBridge {
  return isElectronRuntime() ? electronBridge : webBridge;
}

export { webBridge, electronBridge, isElectronRuntime };
