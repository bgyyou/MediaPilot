export interface PlatformBridge {
  readonly runtime: 'web' | 'electron';
  pickDirectory(): Promise<string | null>;
  checkScreenCapturePermission(): Promise<'granted' | 'denied' | 'unsupported'>;
  revealInFileManager(relativePath: string): Promise<void>;
}

export { webBridge, getPlatformBridge } from './webBridge';
