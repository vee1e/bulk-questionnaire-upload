import { Component, OnInit, Input, OnChanges, SimpleChanges, HostListener, PLATFORM_ID, inject, ChangeDetectorRef } from '@angular/core';
import { isPlatformBrowser, CommonModule } from '@angular/common';
import { MatCardModule } from '@angular/material/card';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatSnackBarModule, MatSnackBar } from '@angular/material/snack-bar';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { FormService, FormData } from '../../services/form.service';
import { FormValidation, ValidationIssue } from '../../models/form.model';
import { FormPreviewService } from '../../services/form-preview.service';
import { FormListComponent } from '../form-list/form-list.component';
import { SchemaModalComponent } from '../schema-modal/schema-modal.component';
import { UploadStateService } from '../../services/upload-state.service';

interface ParsedSummary { title: string; language: string; version: string; questionsCount: number; optionsCount: number; }

@Component({
  selector: 'app-upload',
  standalone: true,
  imports: [CommonModule, MatCardModule, MatButtonModule, MatIconModule, MatProgressBarModule, MatTooltipModule, MatSnackBarModule, FormListComponent, SchemaModalComponent],
  template: `
    <div *ngIf="isValidating || isUploading || isDeletingAll || isParsing" class="progress-bar">
      <div class="counter">
        <ng-container *ngIf="isValidating">Validating {{validationProgress.current}}/{{validationProgress.total}}...</ng-container>
        <ng-container *ngIf="isUploading">{{uploadPaused ? 'Paused' : 'Processing'}} {{uploadProgress.current}}/{{uploadProgress.total}} form(s)...</ng-container>
        <ng-container *ngIf="isParsing">Parsing {{parseProgress.current}}/{{parseProgress.total}}...</ng-container>
        <ng-container *ngIf="isDeletingAll">Deleting {{deleteProgress.current}}/{{deleteProgress.total}}...</ng-container>
      </div>
      <mat-progress-bar mode="indeterminate"></mat-progress-bar>
    </div>

    <mat-card class="upload-card" [class.dragover]="isDragOver" (dragover)="onDrag($event, true)" (dragleave)="onDrag($event, false)" (drop)="onDrop($event)">
      <mat-card-header>
        <mat-icon mat-card-avatar>cloud_upload</mat-icon>
        <mat-card-title>Upload &amp; Manage Forms</mat-card-title>
        <mat-card-subtitle>Drag &amp; drop Excel files or browse to upload</mat-card-subtitle>
      </mat-card-header>
      <mat-card-content>
        <div class="dropzone">
          <mat-icon class="big-ico">cloud_upload</mat-icon>
          <h2>Drag &amp; Drop Excel Files</h2>
          <p>or</p>
          <button mat-raised-button color="primary" (click)="fileInput.click()">Browse Files</button>
          <input #fileInput type="file" accept=".xls,.xlsx" style="display:none" (change)="onFileSelected($event)" multiple>
        </div>

        <div *ngIf="selectedFiles.length > 0" class="section">
          <div class="btn-row">
            <button mat-raised-button color="accent" (click)="validateFiles()" [disabled]="isValidating"><mat-icon>check_circle</mat-icon> {{isValidating ? 'Validating...' : 'Validate All'}}</button>
            <button mat-raised-button color="warn" (click)="parseFilesOnly()" [disabled]="isParsing"><mat-icon>preview</mat-icon> {{isParsing ? 'Parsing...' : 'Parse Only'}}</button>
            <button mat-raised-button color="primary" (click)="uploadFiles()" [disabled]="isUploading || !allValid"><mat-icon>upload</mat-icon> {{isUploading ? 'Uploading...' : 'Upload'}}</button>
            <button *ngIf="isUploading && !uploadPaused" mat-icon-button color="warn" (click)="pauseUpload()" matTooltip="Pause"><mat-icon>pause</mat-icon></button>
            <button *ngIf="uploadPaused" mat-icon-button color="accent" (click)="resumeUpload()" matTooltip="Resume"><mat-icon>play_arrow</mat-icon></button>
            <button *ngIf="isUploading || uploadPaused" mat-icon-button color="warn" (click)="cancelUpload()" matTooltip="Cancel"><mat-icon>stop</mat-icon></button>
          </div>

          <div class="file-card" *ngFor="let file of selectedFiles; let i = index; trackBy: trackByFile">
            <div class="file-row">
              <mat-icon>description</mat-icon>
              <span class="fname" [title]="file.name">{{file.name}}</span>
              <span *ngIf="isUploading || uploadPaused" class="badge">{{getFileUploadStatus(file.name, i)}}</span>
              <span *ngIf="validationResults[file.name] as vr" class="badge" [class.ok]="vr.valid" [class.bad]="!vr.valid">{{vr.message}}</span>
            </div>
            <ng-container *ngIf="validationResults[file.name] as vr">
              <div *ngIf="vr.errors?.length" class="issues">
                <div class="err-hdr">Errors ({{vr.errors!.length | number}}):</div>
                <div class="issue err" *ngFor="let e of sliceIssues(vr.errors!, file.name, 'e'); trackBy: trackByIdx">
                  <b>{{labelOf(e.type)}}</b> &middot; {{e.location}} <span *ngIf="e.row">Row {{e.row}}</span> <span *ngIf="e.column">{{e.column}}</span> &mdash; {{e.message}}
                </div>
                <button *ngIf="vr.errors!.length > limitOf(file.name, 'e')" mat-button color="warn" (click)="more(file.name, 'e')">Show 50 more ({{vr.errors!.length - limitOf(file.name, 'e') | number}} left)</button>
              </div>
              <div *ngIf="vr.warnings?.length" class="issues">
                <div class="warn-hdr">Warnings ({{vr.warnings!.length | number}}):</div>
                <div class="issue warn" *ngFor="let w of sliceIssues(vr.warnings!, file.name, 'w'); trackBy: trackByIdx">
                  <b>{{labelOf(w.type)}}</b> &middot; {{w.location}} <span *ngIf="w.row">Row {{w.row}}</span> &mdash; {{w.message}}
                </div>
                <button *ngIf="vr.warnings!.length > limitOf(file.name, 'w')" mat-button color="accent" (click)="more(file.name, 'w')">Show 50 more</button>
              </div>
            </ng-container>
          </div>
        </div>

        <div *ngIf="parsedResultKeys.length > 0" class="section parsed">
          <h3 class="sec-hdr"><mat-icon>description</mat-icon> Parsed Schemas (Parse Only - Not Saved)</h3>
          <div class="file-card" *ngFor="let key of parsedResultKeys; trackBy: trackByKey">
            <div class="file-row">
              <mat-icon>description</mat-icon>
              <span class="fname" [title]="key">{{key}}</span>
              <span class="badge" [class.ok]="parsedResults[key].valid !== false" [class.bad]="parsedResults[key].valid === false">
                {{parsedResults[key].valid === false ? 'Parsing Failed' : 'Parsed Successfully'}}
              </span>
            </div>
            <div *ngIf="parsedResults[key].valid !== false" class="summary-row">
              <div class="summary">
                <span><b>Title:</b> {{parsedSummaries[key].title}}</span>
                <span><b>Lang:</b> {{parsedSummaries[key].language}}</span>
                <span><b>Questions:</b> {{parsedSummaries[key].questionsCount | number}}</span>
                <span><b>Options:</b> {{parsedSummaries[key].optionsCount | number}}</span>
                <span><b>Version:</b> {{parsedSummaries[key].version}}</span>
              </div>
              <div class="acts">
                <button mat-icon-button (click)="downloadSchema(parsedResults[key], key)" matTooltip="Download JSON"><mat-icon>download</mat-icon></button>
                <button mat-icon-button color="primary" (click)="viewParsedSchema(key)" matTooltip="View Schema"><mat-icon>visibility</mat-icon></button>
              </div>
            </div>
            <div *ngIf="parsedResults[key].valid === false" class="issues">
              <div class="err-hdr">{{parsedResults[key].message}}</div>
              <div class="issue err" *ngFor="let e of sliceIssues(parsedResults[key].errors || [], key, 'pe'); trackBy: trackByIdx">
                <b>{{labelOf(e.type)}}</b> &middot; {{e.location}} <span *ngIf="e.row">Row {{e.row}}</span> &mdash; {{e.message}}
              </div>
              <button *ngIf="(parsedResults[key].errors?.length || 0) > limitOf(key, 'pe')" mat-button color="warn" (click)="more(key, 'pe')">Show 50 more</button>
            </div>
          </div>
        </div>

        <app-form-list
          [forms]="filteredForms" [loadingFormId]="loadingFormId" [isDeletingAll]="isDeletingAll" [currentPreviewedFormId]="currentPreviewedFormId"
          (formClicked)="showFormDetails($event)" (deleteForm)="deleteForm($event)" (exportForm)="exportFormAsJson($event)"
          (updateForm)="onUpdateButtonClick($event)" (deleteAllForms)="confirmDeleteAllForms()">
        </app-form-list>
      </mat-card-content>
    </mat-card>
    <input type="file" accept=".xls,.xlsx" id="global-update-file-input" style="display:none" (change)="onUpdateFileSelected($event)">
    <app-schema-modal [schema]="selectedSchema" [fileName]="selectedSchemaFileName" [visible]="showSchemaModal"
      (closed)="showSchemaModal = false; selectedSchema = null" (copied)="copySchema()" (downloaded)="downloadSchema(selectedSchema, selectedSchemaFileName)">
    </app-schema-modal>
  `,
  styles: [`
    .upload-card { background: rgba(0,0,0,0.6); border: 2px dashed rgba(255,255,255,0.3); color: #fff; min-height: 400px; }
    .upload-card.dragover { border-color: #fff; background: rgba(255,255,255,0.08); }
    .dropzone { margin: 2rem 0 3rem; display: flex; flex-direction: column; align-items: center; text-align: center; }
    .big-ico { font-size: 56px; width: 56px; height: 56px; margin-bottom: 0.75rem; }
    .dropzone h2 { margin: 0; font-size: 1.4rem; font-weight: 500; }
    .dropzone p { margin: 0.75rem 0; color: rgba(255,255,255,0.6); }
    .section { padding: 1rem; border-top: 1px solid rgba(255,255,255,0.2); }
    .sec-hdr { display: flex; align-items: center; justify-content: center; gap: 0.5rem; margin: 0 0 1rem; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 0.75rem; justify-content: center; margin-bottom: 1rem; }
    .file-card { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.15); border-radius: 8px; padding: 0.75rem; margin-bottom: 0.75rem; }
    .file-row { display: flex; align-items: center; gap: 0.5rem; }
    .fname { flex: 1; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .badge { padding: 2px 8px; border-radius: 6px; font-size: 0.78rem; font-weight: 600; background: rgba(255,255,255,0.1); }
    .badge.ok { color: #4caf50; background: rgba(76,175,80,0.12); border: 1px solid rgba(76,175,80,0.3); }
    .badge.bad { color: #f44336; background: rgba(244,67,54,0.12); border: 1px solid rgba(244,67,54,0.3); }
    .summary-row { display: flex; justify-content: space-between; align-items: center; gap: 1rem; margin-top: 0.5rem; }
    .summary { display: flex; flex-wrap: wrap; gap: 0.75rem; font-size: 0.85rem; color: rgba(255,255,255,0.85); }
    .acts { display: flex; gap: 0.4rem; }
    .issues { margin-top: 0.5rem; padding-top: 0.5rem; border-top: 1px solid rgba(255,255,255,0.12); font-size: 0.8rem; }
    .err-hdr { color: #f44336; font-weight: 600; margin-bottom: 0.35rem; }
    .warn-hdr { color: #ffc107; font-weight: 600; margin-bottom: 0.35rem; }
    .issue { padding: 0.35rem 0.5rem; border-radius: 4px; margin-bottom: 0.35rem; }
    .issue.err { background: rgba(244,67,54,0.1); border-left: 3px solid #f44336; }
    .issue.warn { background: rgba(255,193,7,0.1); border-left: 3px solid #ffc107; }
    .progress-bar { position: fixed; bottom: 0; left: 0; right: 0; z-index: 4000; background: rgba(0,0,0,0.95); text-align: center; padding: 0.5rem 0 0.2rem; border-top: 1px solid rgba(255,255,255,0.2); }
    .counter { font-size: 1rem; margin-bottom: 0.25rem; color: #ff9800; }
  `]
})
export class UploadComponent implements OnInit, OnChanges {
  @Input() searchQuery = '';
  isDragOver = false;
  selectedFiles: File[] = [];
  parsedForms: FormData[] = [];
  filteredForms: FormData[] = [];
  validationResults: Record<string, FormValidation> = {};
  parsedResults: Record<string, any> = {};
  parsedSummaries: Record<string, ParsedSummary> = {};
  parsedResultKeys: string[] = [];
  validationProgress = { current: 0, total: 0 };
  uploadProgress = { current: 0, total: 0 };
  deleteProgress = { current: 0, total: 0 };
  parseProgress = { current: 0, total: 0 };
  isValidating = false; isUploading = false; isDeletingAll = false; isParsing = false; allValid = false;
  uploadPaused = false; uploadStopped = false;
  uploadQueue: File[] = []; processedFiles: string[] = []; currentUploadIndex = 0;
  showSchemaModal = false; selectedSchemaFileName = ''; selectedSchema: any = null;
  loadingFormId: string | null = null; currentPreviewedFormId: string | null = null;
  updateTargetForm: FormData | null = null;

  private issueLimits: Record<string, number> = {};
  private cancel$ = new Subject<void>();
  private platformId = inject(PLATFORM_ID);
  private uploadState = inject(UploadStateService);

  constructor(private formService: FormService, private preview: FormPreviewService, private snackBar: MatSnackBar, private cdr: ChangeDetectorRef) {}

  ngOnInit(): void {
    if (isPlatformBrowser(this.platformId)) this.loadForms();
    const msg = this.uploadState.checkInterruptedUpload();
    if (msg) this.snackBar.open(msg, 'Close', { duration: 6000 });
    this.preview.currentPreviewedFormId$.subscribe(id => (this.currentPreviewedFormId = id));
  }

  ngOnChanges(c: SimpleChanges): void { if (c['searchQuery']) this.applySearch(); }

  @HostListener('document:keydown', ['$event'])
  onKeyDown(e: KeyboardEvent): void {
    if (e.key === 'Escape' && this.showSchemaModal) { this.showSchemaModal = false; this.selectedSchema = null; return; }
    if (e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey && this.filteredForms.length && (e.key === 'j' || e.key === 'J' || e.key === 'k' || e.key === 'K')) {
      e.preventDefault();
      const idx = Math.max(0, this.filteredForms.findIndex(f => f.id === this.currentPreviewedFormId));
      const delta = (e.key === 'j' || e.key === 'J') ? 1 : -1;
      this.showFormDetails(this.filteredForms[(idx + delta + this.filteredForms.length) % this.filteredForms.length]);
    }
  }

  onDrag(e: DragEvent, over: boolean): void { e.preventDefault(); e.stopPropagation(); this.isDragOver = over; }
  onDrop(e: DragEvent): void {
    this.onDrag(e, false);
    const files = Array.from(e.dataTransfer?.files || []).filter(f => /\.(xls|xlsx)$/i.test(f.name));
    if (files.length) this.addFiles(files);
  }
  onFileSelected(e: any): void { this.addFiles(Array.from(e.target.files) as File[]); }

  private addFiles(files: File[]): void {
    this.selectedFiles = [...this.selectedFiles, ...files];
    this.validationResults = {}; this.parsedResults = {}; this.parsedSummaries = {}; this.parsedResultKeys = []; this.issueLimits = {}; this.allValid = false;
  }

  validateFiles(): void {
    if (!this.selectedFiles.length) return;
    this.isValidating = true; this.validationResults = {}; this.issueLimits = {};
    this.validationProgress = { current: 0, total: this.selectedFiles.length };
    let done = 0, valid = 0;
    this.selectedFiles.forEach(file => this.formService.validateFile(file).subscribe({
      next: r => { this.validationResults[file.name] = r; if (r.valid) valid++; if (++done === this.selectedFiles.length) { this.isValidating = false; this.allValid = valid === done; } this.validationProgress.current = done; },
      error: () => { this.validationResults[file.name] = { valid: false, message: 'Validation failed', errors: [{ type: 'file_error', message: 'Validation failed', location: 'file' }], warnings: [] }; if (++done === this.selectedFiles.length) { this.isValidating = false; this.allValid = valid === done; } this.validationProgress.current = done; }
    }));
  }

  async uploadFiles(): Promise<void> {
    if (!this.selectedFiles.length || !this.allValid) return;
    this.isUploading = true; this.uploadPaused = this.uploadStopped = false;
    this.uploadQueue = [...this.selectedFiles]; this.processedFiles = []; this.currentUploadIndex = 0;
    this.uploadProgress = { current: 0, total: this.selectedFiles.length };
    this.cancel$ = new Subject<void>();
    this.persistState();

    for (let i = 0; i < this.uploadQueue.length && !this.uploadStopped; i += 3) {
      while (this.uploadPaused && !this.uploadStopped) await new Promise(r => setTimeout(r, 100));
      if (this.uploadStopped) break;
      const chunk = this.uploadQueue.slice(i, i + 3);
      await Promise.allSettled(chunk.map(file => new Promise<void>(resolve => {
        this.formService.uploadSingleFile(file).pipe(takeUntil(this.cancel$)).subscribe({
          next: r => { if (!this.uploadStopped) { this.processedFiles.push(file.name); this.uploadProgress.current = this.processedFiles.length; this.snackBar.open(r?.error ? `Failed: ${file.name}` : `Processed ${file.name}`, 'Close', { duration: 2500, verticalPosition: 'top' }); this.persistState(); } },
          error: () => { if (!this.uploadStopped) this.snackBar.open(`Failed to upload ${file.name}`, 'Close', { duration: 3000 }); resolve(); },
          complete: () => resolve()
        });
      })));
      this.currentUploadIndex += chunk.length;
      this.persistState();
    }
    if (!this.uploadStopped) {
      const ok = this.processedFiles.length, fail = this.uploadQueue.length - ok;
      this.snackBar.open(fail ? `Processed ${ok}, ${fail} failed.` : `Successfully processed all ${ok} form(s)!`, 'Close', { duration: 4000, verticalPosition: 'top' });
      this.resetUpload(); this.loadForms();
    }
  }

  pauseUpload(): void { this.uploadPaused = true; this.persistState(); this.snackBar.open('Upload paused', 'Close', { duration: 2000 }); }
  resumeUpload(): void { this.uploadPaused = false; this.persistState(); this.snackBar.open('Upload resumed', 'Close', { duration: 2000 }); }
  cancelUpload(): void {
    if (!confirm('Cancel upload? Progress will be lost.')) return;
    this.uploadStopped = true; this.cancel$.next(); this.resetUpload();
    this.snackBar.open('Upload cancelled', 'Close', { duration: 3000 });
  }

  private resetUpload(): void {
    this.isUploading = this.uploadPaused = this.uploadStopped = this.allValid = false;
    this.uploadQueue = []; this.processedFiles = []; this.selectedFiles = []; this.validationResults = {};
    this.currentUploadIndex = 0; this.uploadProgress = { current: 0, total: 0 };
    this.cancel$.next(); this.cancel$ = new Subject<void>(); this.uploadState.clearUploadSession(); this.cdr.detectChanges();
  }

  private persistState(): void {
    const compact: Record<string, { valid: boolean; message: string }> = {};
    for (const k of Object.keys(this.validationResults)) compact[k] = { valid: this.validationResults[k].valid, message: this.validationResults[k].message };
    this.uploadState.saveUploadState({
      isUploading: this.isUploading, uploadPaused: this.uploadPaused, uploadStopped: this.uploadStopped,
      uploadQueue: this.uploadQueue.map(f => ({ name: f.name, size: f.size, type: f.type, lastModified: f.lastModified })),
      processedFiles: this.processedFiles, currentUploadIndex: this.currentUploadIndex, uploadProgress: this.uploadProgress, validationResults: compact, allValid: this.allValid
    });
  }

  parseFilesOnly(): void {
    if (!this.selectedFiles.length) return;
    this.isParsing = true; this.validationResults = {}; this.parsedResults = {}; this.parsedSummaries = {}; this.parsedResultKeys = []; this.issueLimits = {};
    this.parseProgress = { current: 0, total: this.selectedFiles.length };
    let done = 0;
    this.selectedFiles.forEach(file => this.formService.parseFile(file).subscribe({
      next: res => { this.recordParsed(file.name, res); if (++done === this.parseProgress.total) { this.isParsing = false; this.selectedFiles = []; } this.parseProgress.current = done; },
      error: err => {
        const d = err?.error?.detail ?? err?.error;
        const msg = d?.message || d?.error || err?.message || 'Parsing failed';
        this.recordParsed(file.name, { valid: false, message: msg, error_type: d?.error_type || 'PARSE_ERROR', errors: Array.isArray(d?.errors) ? d.errors : [{ type: d?.error_type || 'PARSE_ERROR', message: msg, location: 'file' }], warnings: d?.warnings || [] });
        this.snackBar.open(`Failed to parse ${file.name}`, 'Close', { duration: 4000, panelClass: 'custom-snackbar-error' });
        if (++done === this.parseProgress.total) { this.isParsing = false; this.selectedFiles = []; }
        this.parseProgress.current = done;
      }
    }));
  }

  private recordParsed(name: string, res: any): void {
    this.parsedResults[name] = res;
    const def = Array.isArray(res) ? res[0] : null;
    const l0 = Array.isArray(def?.language) ? def.language[0] : null;
    const qs: any[] = Array.isArray(l0?.question) ? l0.question : [];
    let opts = 0;
    for (const q of qs) if (Array.isArray(q?.answer_option)) opts += q.answer_option.length;
    this.parsedSummaries[name] = {
      title: l0?.title || res?.title?.default || 'N/A',
      language: typeof def?.language === 'string' ? def.language : (l0?.lng || res?.language || 'N/A'),
      version: def?.version || res?.version || 'N/A',
      questionsCount: Array.isArray(def?.question) ? def.question.length : (res?.metadata?.questions_count ?? 0),
      optionsCount: opts || (res?.metadata?.options_count ?? 0)
    };
    this.parsedResultKeys = Object.keys(this.parsedResults);
  }

  loadForms(): void {
    this.formService.getAllForms().subscribe({
      next: r => { this.parsedForms = r.forms; this.applySearch(); },
      error: () => this.snackBar.open('Failed to refresh forms list', 'Close', { duration: 3000 })
    });
  }

  applySearch(): void {
    const q = this.searchQuery.trim().toLowerCase();
    this.filteredForms = q ? this.parsedForms.filter(f => f.title?.toLowerCase().includes(q)) : this.parsedForms;
  }

  showFormDetails(form: FormData): void {
    this.loadingFormId = form.id; this.preview.setLoadingFormId(form.id);
    this.formService.getFormById(form.id).subscribe({
      next: res => { this.preview.setSelectedFormDetails(this.toFormDetails(res, form)); this.loadingFormId = null; },
      error: () => { this.loadingFormId = null; this.preview.setLoadingFormId(null); }
    });
  }

  private toFormDetails(res: any, orig: FormData): any {
    const def = Array.isArray(res) ? res[0] : null;
    const l0 = Array.isArray(def?.language) ? def.language[0] : null;
    const src: any[] = Array.isArray(l0?.question) ? l0.question : [];
    const now = new Date().toISOString();
    const questions: any[] = [], options: any[] = [];
    for (let i = 0; i < src.length; i++) {
      const q = src[i], ord = Number(q.order) || i + 1;
      questions.push({ id: q._id || `q_${i}`, form_id: orig.id, order: ord, title: q.title || 'Untitled Question', view_sequence: Number(q.viewSequence) || i + 1, input_type: Number(q.input_type) || 1, created_at: now });
      if (Array.isArray(q.answer_option)) {
        for (let j = 0; j < q.answer_option.length; j++) {
          const o = q.answer_option[j];
          options.push({ id: o._id || `o_${j}`, form_id: orig.id, order: ord, option_id: Number(o._id) || 1, label: o.name || 'Untitled Option', created_at: now });
        }
      }
    }
    return { form: { id: orig.id, title: l0?.title || orig.title, language: l0?.lng || orig.language, version: def?.version || orig.version, created_at: orig.created_at }, questions, options, questions_count: questions.length, options_count: options.length };
  }

  deleteForm(form: FormData): void {
    if (confirm(`Delete "${form.title}"?`)) this.formService.deleteForm(form.id).subscribe(() => this.loadForms());
  }

  confirmDeleteAllForms(): void {
    if (this.isDeletingAll || !this.parsedForms.length || !confirm('Delete ALL forms? This cannot be undone.')) return;
    this.isDeletingAll = true; this.deleteProgress = { current: 0, total: this.parsedForms.length };
    this.formService.deleteAllForms().subscribe({
      next: () => { this.isDeletingAll = false; this.loadForms(); },
      error: () => { this.isDeletingAll = false; this.snackBar.open('Failed to delete all forms', 'Close', { duration: 3000 }); }
    });
  }

  exportFormAsJson(form: FormData): void {
    this.formService.getFormById(form.id).subscribe(d => this.downloadSchema(d, `${form.title || 'form'}-${form.id}.json`));
  }

  onUpdateButtonClick(form: FormData): void {
    this.updateTargetForm = form;
    const el = document.getElementById('global-update-file-input') as HTMLInputElement | null;
    if (el) { el.value = ''; el.click(); }
  }

  onUpdateFileSelected(e: Event): void {
    const file = (e.target as HTMLInputElement).files?.[0];
    if (!file || !this.updateTargetForm || !confirm(`Update '${this.updateTargetForm.title}' with '${file.name}'?`)) return;
    const target = this.updateTargetForm;
    this.loadingFormId = target.id;
    this.formService.validateFile(file).subscribe({
      next: vr => {
        if (!vr.valid) { this.loadingFormId = null; this.updateTargetForm = null; alert(`Validation failed: ${vr.message}`); return; }
        this.formService.updateForm(target.id, file).subscribe({
          next: upd => { this.loadForms(); this.showFormDetails(upd.form); this.loadingFormId = null; this.updateTargetForm = null; this.snackBar.open(`Updated "${target.title}"`, 'Close', { duration: 4000, panelClass: ['custom-snackbar'], verticalPosition: 'top' }); },
          error: () => { this.loadingFormId = null; this.updateTargetForm = null; this.snackBar.open('Failed to update form', 'Close', { duration: 3000, panelClass: ['custom-snackbar-error'] }); }
        });
      },
      error: () => { this.loadingFormId = null; this.updateTargetForm = null; alert('Failed to validate file.'); }
    });
  }

  viewParsedSchema(key: string): void { this.selectedSchemaFileName = key; this.selectedSchema = this.parsedResults[key]; this.showSchemaModal = true; }

  private serialize(schema: any): string {
    const qLen = Array.isArray(schema) && Array.isArray(schema[0]?.question) ? schema[0].question.length : 0;
    return qLen > 500 ? JSON.stringify(schema) : JSON.stringify(schema, null, 2);
  }

  downloadSchema(schema: any, name: string): void {
    if (!schema) return;
    const url = URL.createObjectURL(new Blob([this.serialize(schema)], { type: 'application/json' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: name.endsWith('.json') ? name : `${name.replace(/\.xlsx?$/i, '')}-parsed-schema.json` });
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
  }

  copySchema(): void {
    if (!this.selectedSchema) return;
    navigator.clipboard.writeText(this.serialize(this.selectedSchema))
      .then(() => this.snackBar.open('Schema copied to clipboard!', 'Close', { duration: 3000, panelClass: ['custom-snackbar'] }))
      .catch(() => this.snackBar.open('Failed to copy schema.', 'Close', { duration: 3000, panelClass: ['custom-snackbar-error'] }));
  }

  getFileUploadStatus(name: string, i: number): string { return this.processedFiles.includes(name) || i < this.currentUploadIndex ? 'Completed' : i === this.currentUploadIndex ? (this.uploadPaused ? 'Paused' : 'Processing...') : 'Pending'; }
  limitOf(name: string, kind: string): number { return this.issueLimits[`${name}:${kind}`] ?? 50; }
  more(name: string, kind: string): void { const k = `${name}:${kind}`; this.issueLimits[k] = (this.issueLimits[k] ?? 50) + 50; }
  sliceIssues(list: ValidationIssue[], name: string, kind: string): ValidationIssue[] { const lim = this.limitOf(name, kind); return list.length <= lim ? list : list.slice(0, lim); }
  labelOf(type: string): string { return type.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()); }
  trackByFile(_i: number, f: File): string { return `${f.name}:${f.size}:${f.lastModified}`; }
  trackByKey(_i: number, k: string): string { return k; }
  trackByIdx(i: number): number { return i; }
}
