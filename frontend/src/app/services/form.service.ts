import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { map } from 'rxjs/operators';
import { FormValidation } from '../models/form.model';
import { getRuntimeConfig } from '../runtime-config';

export interface FormData { id: string; title: string; language: string; version: string; created_at: string; }
export interface QuestionData { id: string; form_id: string; order: number; title: string; view_sequence: number; input_type: number; created_at: string; }
export interface OptionData { id: string; form_id: string; order: number; option_id: number; label: string; created_at: string; }
export interface FormDetails { form: FormData; questions: QuestionData[]; options: OptionData[]; questions_count: number; options_count: number; }
export interface FormsResponse { forms: FormData[]; count: number; }
export interface ParsedSchema { id: string | null; title: { default: string }; version: string; language: string; groups: any[]; settings: any; metadata: any; raw_data?: any; }

@Injectable({ providedIn: 'root' })
export class FormService {
  private readonly apiUrl = (getRuntimeConfig().API_URL as string) || 'http://localhost:8000/api';

  constructor(private http: HttpClient) {}

  private fileBody(field: string, files: File[]): globalThis.FormData {
    const fd = new globalThis.FormData();
    files.forEach(f => fd.append(field, f));
    return fd;
  }

  validateFile(file: File): Observable<FormValidation> { return this.http.post<FormValidation>(`${this.apiUrl}/validate`, this.fileBody('file', [file])); }
  uploadFile(file: File): Observable<FormDetails> { return this.uploadFiles([file]).pipe(map(r => r[0])); }
  uploadSingleFile(file: File): Observable<any> { return this.uploadFiles([file]).pipe(map(r => r[0])); }
  uploadFiles(files: File[]): Observable<any[]> { return this.http.post<any[]>(`${this.apiUrl}/upload`, this.fileBody('files', files)); }
  getAllForms(): Observable<FormsResponse> { return this.http.get<FormsResponse>(`${this.apiUrl}/forms`); }
  getFormById(formId: string): Observable<any> { return this.http.get<any>(`${this.apiUrl}/forms/${formId}`); }
  deleteForm(formId: string): Observable<{ message: string }> { return this.http.delete<{ message: string }>(`${this.apiUrl}/forms/${formId}`); }
  deleteAllForms(): Observable<{ message: string }> { return this.http.delete<{ message: string }>(`${this.apiUrl}/forms`); }
  updateForm(formId: string, file: File): Observable<FormDetails> { return this.http.put<FormDetails>(`${this.apiUrl}/forms/${formId}/update`, this.fileBody('file', [file])); }
  parseFile(file: File): Observable<ParsedSchema> { return this.http.post<ParsedSchema>(`${this.apiUrl}/forms/parse`, this.fileBody('file', [file])); }
}
