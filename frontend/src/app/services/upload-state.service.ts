import { Injectable } from '@angular/core';

const SESSION_KEY = 'uploadState';
const INTERRUPTED_THRESHOLD_MS = 30 * 60 * 1000;

@Injectable({ providedIn: 'root' })
export class UploadStateService {
  saveUploadState(state: Record<string, any>): void {
    if (typeof window === 'undefined' || !window.sessionStorage) return;
    if (state['isUploading'] || state['uploadPaused']) {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify({ ...state, timestamp: Date.now() }));
    }
  }

  clearUploadSession(): void {
    if (typeof window !== 'undefined' && window.sessionStorage) sessionStorage.removeItem(SESSION_KEY);
  }

  checkInterruptedUpload(): string | null {
    if (typeof window === 'undefined' || !window.sessionStorage) return null;
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    this.clearUploadSession();
    try {
      const s = JSON.parse(raw);
      if (Date.now() - s.timestamp < INTERRUPTED_THRESHOLD_MS && (s.isUploading || s.uploadPaused)) {
        return 'Previous upload was interrupted. Please re-select your files to try again.';
      }
    } catch {}
    return null;
  }
}
