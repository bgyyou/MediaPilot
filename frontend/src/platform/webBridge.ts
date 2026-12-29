import type { PlatformBridge } from './bridge';

interface DirectoryPickerWindow extends Window {
  showDirectoryPicker?: () => Promise<{ name: string }>;
}

export const webBridge: PlatformBridge = {
  runtime: 'web',

  async pickDirectory(): Promise<string | null> {
    if (typeof window === 'undefined') {
      return null;
    }
    const picker = (window as DirectoryPickerWindow).showDirectoryPicker;
    if (typeof picker === 'function') {
      try {
        const handle = await picker();
        return handle?.name ?? null;
      } catch {
        return null;
      }
    }
    return 'runtime_data/exports';
  },

  async checkScreenCapturePermission(): Promise<'granted' | 'denied' | 'unsupported'> {
    if (
      typeof navigator !== 'undefined' &&
      navigator.mediaDevices &&
      typeof navigator.mediaDevices.getDisplayMedia === 'function'
    ) {
      return 'granted';
    }
    return 'unsupported';
  },

  async revealInFileManager(relativePath: string): Promise<void> {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('mediapilot:reveal-path', {
          detail: { relativePath },
        }),
      );
    }
  },
};

export function getPlatformBridge(): PlatformBridge {
  return webBridge;
}
