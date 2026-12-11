import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, of } from 'rxjs';
import { finalize, map, shareReplay, tap } from 'rxjs/operators';
import { FormValidation } from '../models/form.model';
import { getRuntimeConfig } from '../runtime-config';

export interface FormData { id: string; title: string; language: string; version: string; created_at: string; }
export interface QuestionData { id: string; form_id: string; order: number; title: string; view_sequence: number; input_type: number; created_at: string; }
export interface OptionData { id: string; form_id: string; order: number; option_id: number; label: string; created_at: string; }
export interface FormDetails { form: FormData; questions: QuestionData[]; options: OptionData[]; questions_count: number; options_count: number; offset?: number; limit?: number; }
export interface FormsResponse { forms: FormData[]; count: number; }
export interface ParsedSchema { id: string | null; title: { default: string }; version: string; language: string; groups: any[]; settings: any; metadata: any; raw_data?: any; }

export const PREVIEW_PAGE_SIZE = 100;

@Injectable({ providedIn: 'root' })
export class FormService {
  private readonly apiUrl = (getRuntimeConfig().API_URL as string) || 'http://localhost:8000/api';
  private previewCache = new Map<string, FormDetails>();
  private inFlightPreview = new Map<string, Observable<FormDetails>>();

  constructor(private http: HttpClient) {}

  private fileBody(field: string, files: File[]): globalThis.FormData {
    const fd = new globalThis.FormData();
    files.forEach(f => fd.append(field, f));
    return fd;
  }

  private previewKey(formId: string, offset: number, limit: number): string { return `${formId}:${offset}:${limit}`; }

  getCachedPreview(formId: string, offset = 0, limit = PREVIEW_PAGE_SIZE): FormDetails | null {
    return this.previewCache.get(this.previewKey(formId, offset, limit)) ?? null;
  }

  getFormPreview(formId: string, offset = 0, limit = PREVIEW_PAGE_SIZE): Observable<FormDetails> {
    const key = this.previewKey(formId, offset, limit);
    const cached = this.previewCache.get(key);
    if (cached) return of(cached);
    const pending = this.inFlightPreview.get(key);
    if (pending) return pending;
    const req$ = this.http.get<FormDetails>(`${this.apiUrl}/forms/${formId}/preview?offset=${offset}&limit=${limit}`).pipe(
      tap(res => {
        if (this.previewCache.size >= 256) {
          const first = this.previewCache.keys().next().value;
          if (first !== undefined) this.previewCache.delete(first);
        }
        this.previewCache.set(key, res);
      }),
      finalize(() => this.inFlightPreview.delete(key)),
      shareReplay(1)
    );
    this.inFlightPreview.set(key, req$);
    return req$;
  }

  prefetchFormPreview(formId: string): void {
    const key = this.previewKey(formId, 0, PREVIEW_PAGE_SIZE);
    if (!this.previewCache.has(key) && !this.inFlightPreview.has(key)) {
      this.getFormPreview(formId, 0, PREVIEW_PAGE_SIZE).subscribe({ error: () => {} });
    }
  }

  invalidatePreviewCache(formId?: string): void {
    if (!formId) { this.previewCache.clear(); this.inFlightPreview.clear(); return; }
    const prefix = `${formId}:`;
    for (const k of Array.from(this.previewCache.keys())) if (k.startsWith(prefix)) this.previewCache.delete(k);
    for (const k of Array.from(this.inFlightPreview.keys())) if (k.startsWith(prefix)) this.inFlightPreview.delete(k);
  }

  validateFile(file: File): Observable<FormValidation> { return this.http.post<FormValidation>(`${this.apiUrl}/validate`, this.fileBody('file', [file])); }
  uploadFile(file: File): Observable<FormDetails> { return this.uploadFiles([file]).pipe(map(r => r[0])); }
  uploadSingleFile(file: File): Observable<any> { return this.uploadFiles([file]).pipe(map(r => r[0])); }
  uploadFiles(files: File[]): Observable<any[]> { return this.http.post<any[]>(`${this.apiUrl}/upload`, this.fileBody('files', files)); }
  getAllForms(): Observable<FormsResponse> { return this.http.get<FormsResponse>(`${this.apiUrl}/forms`); }
  getFormById(formId: string): Observable<any> { return this.http.get<any>(`${this.apiUrl}/forms/${formId}`); }
  deleteForm(formId: string): Observable<{ message: string }> { this.invalidatePreviewCache(formId); return this.http.delete<{ message: string }>(`${this.apiUrl}/forms/${formId}`); }
  deleteAllForms(): Observable<{ message: string }> { this.invalidatePreviewCache(); return this.http.delete<{ message: string }>(`${this.apiUrl}/forms`); }
  updateForm(formId: string, file: File): Observable<FormDetails> { this.invalidatePreviewCache(formId); return this.http.put<FormDetails>(`${this.apiUrl}/forms/${formId}/update`, this.fileBody('file', [file])); }
  parseFile(file: File): Observable<ParsedSchema> { return this.http.post<ParsedSchema>(`${this.apiUrl}/forms/parse`, this.fileBody('file', [file])); }
}
