import { Component, Input, Output, EventEmitter, HostListener, ChangeDetectionStrategy, ChangeDetectorRef, Optional, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';

const PREVIEW_LIMIT = 25;
const ROW_H = 86;
const VIEW_H = 340;
const OVERSCAN = 5;

@Component({
  selector: 'app-schema-modal',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [CommonModule, MatButtonModule, MatIconModule],
  template: `
    <div *ngIf="visible" class="overlay" (click)="closed.emit()">
      <div class="modal" (click)="$event.stopPropagation()">
        <div class="hdr">
          <h3><mat-icon>description</mat-icon> Parsed Schema: {{fileName}}</h3>
          <button mat-icon-button (click)="closed.emit()"><mat-icon>close</mat-icon></button>
        </div>
        <div class="body">
          <div class="grid">
            <div><strong>Title:</strong> {{getFormTitle()}}</div>
            <div><strong>Language:</strong> {{getFormLanguage()}}</div>
            <div><strong>Version:</strong> {{getFormVersion()}}</div>
            <div><strong>Questions:</strong> {{getFormQuestionsCount() | number}}</div>
            <div><strong>Options:</strong> {{getFormOptionsCount() | number}}</div>
          </div>

          <div *ngIf="allQuestions.length > 0">
            <div class="row-hdr">
              <h4>Questions ({{filteredQuestions.length | number}} / {{allQuestions.length | number}})</h4>
              <input class="filter" type="text" [value]="filterQuery" (input)="onFilterInput($event)" placeholder="Filter by #order or title..." />
            </div>
            <div class="q-viewport" (scroll)="onViewportScroll($event)">
              <div class="spacer" [style.height.px]="totalVirtualHeight">
                <div class="window" [style.transform]="'translateY(' + offsetY + 'px)'">
                  <div *ngFor="let q of visibleQuestions; trackBy: trackQ" class="q-item">
                    <div class="q-top"><span>#{{q.order}}</span><span class="type">Type {{q.input_type}}</span></div>
                    <div class="q-title" [title]="q.title">{{q.title}}</div>
                    <div *ngIf="q.answer_option?.length" class="opts">
                      <span *ngFor="let o of q.answer_option.slice(0, 6); trackBy: trackO"><b>{{o._id}}:</b> {{o.name}}</span>
                      <span *ngIf="q.answer_option.length > 6">+{{q.answer_option.length - 6}} more</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div>
            <div class="row-hdr">
              <h4>Raw JSON Schema <span *ngIf="isJsonTruncated" class="trunc">First 25 of {{allQuestions.length | number}} questions</span></h4>
            </div>
            <pre class="json">{{formatJsonSchema()}}</pre>
          </div>
        </div>
        <div class="acts">
          <button mat-raised-button color="accent" (click)="copied.emit()"><mat-icon>content_copy</mat-icon> Copy JSON</button>
          <button mat-raised-button color="primary" (click)="downloaded.emit()"><mat-icon>download</mat-icon> Download JSON</button>
          <button mat-raised-button (click)="closed.emit()"><mat-icon>close</mat-icon> Close</button>
        </div>
      </div>
    </div>
  `,
  styles: [`
    .overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.8); display: flex; align-items: center; justify-content: center; z-index: 1000; backdrop-filter: blur(4px); }
    .modal { background: #141423; border: 1px solid rgba(255,255,255,0.15); border-radius: 12px; width: 82vw; max-width: 900px; max-height: 86vh; display: flex; flex-direction: column; overflow: hidden; }
    .hdr { display: flex; align-items: center; justify-content: space-between; padding: 1rem 1.25rem; border-bottom: 1px solid rgba(255,255,255,0.1); }
    .hdr h3 { margin: 0; display: flex; align-items: center; gap: 0.5rem; font-size: 1.05rem; }
    .body { flex: 1; overflow-y: auto; padding: 1.25rem; display: flex; flex-direction: column; gap: 1.25rem; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 0.75rem; font-size: 0.9rem; color: rgba(255,255,255,0.85); }
    .row-hdr { display: flex; align-items: center; justify-content: space-between; gap: 0.75rem; margin-bottom: 0.5rem; }
    .row-hdr h4 { margin: 0; font-size: 0.95rem; }
    .trunc { font-size: 0.75rem; color: #fbbf24; background: rgba(251,191,36,0.15); padding: 2px 6px; border-radius: 4px; margin-left: 6px; }
    .filter { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.2); border-radius: 6px; color: #fff; padding: 5px 10px; font-size: 0.85rem; min-width: 210px; outline: none; }
    .q-viewport { height: 340px; overflow-y: auto; border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 0 0.75rem; contain: strict; }
    .spacer { position: relative; width: 100%; }
    .window { position: absolute; top: 0; left: 0; right: 0; will-change: transform; }
    .q-item { height: 78px; margin: 8px 0; padding: 0.5rem 0.75rem; background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; overflow: hidden; box-sizing: border-box; }
    .q-top { display: flex; justify-content: space-between; font-size: 0.8rem; font-weight: 600; margin-bottom: 3px; }
    .type { background: rgba(255,255,255,0.1); padding: 1px 6px; border-radius: 4px; font-weight: 500; }
    .q-title { font-size: 0.85rem; color: rgba(255,255,255,0.85); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .opts { display: flex; gap: 0.35rem; margin-top: 3px; font-size: 0.72rem; color: rgba(255,255,255,0.7); white-space: nowrap; overflow: hidden; }
    .opts span { background: rgba(255,255,255,0.07); padding: 1px 5px; border-radius: 4px; }
    .json { max-height: 260px; overflow: auto; margin: 0; padding: 0.9rem; background: #0d1117; border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; font-family: ui-monospace, Menlo, monospace; font-size: 0.78rem; white-space: pre-wrap; word-break: break-word; }
    .acts { display: flex; justify-content: flex-end; gap: 0.75rem; padding: 1rem 1.25rem; border-top: 1px solid rgba(255,255,255,0.1); }
  `]
})
export class SchemaModalComponent implements OnDestroy {
  private _schema: any = null;
  private title = 'N/A';
  private lang = 'N/A';
  private version = 'N/A';
  private qCount = 0;
  private oCount = 0;
  private jsonPreview = '';
  private scrollTop = 0;
  private rafId: number | null = null;
  private filterTimer: ReturnType<typeof setTimeout> | null = null;

  allQuestions: any[] = [];
  filteredQuestions: any[] = [];
  visibleQuestions: any[] = [];
  filterQuery = '';
  isJsonTruncated = false;
  totalVirtualHeight = 0;
  offsetY = 0;

  constructor(@Optional() private cdr?: ChangeDetectorRef) {}

  @Input() get schema(): any { return this._schema; }
  set schema(val: any) { if (val !== this._schema) { this._schema = val; this.rebuild(val); } }
  @Input() fileName = '';
  @Input() visible = false;
  @Output() closed = new EventEmitter<void>();
  @Output() copied = new EventEmitter<void>();
  @Output() downloaded = new EventEmitter<void>();

  ngOnDestroy(): void {
    if (this.rafId !== null && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(this.rafId);
    if (this.filterTimer !== null) clearTimeout(this.filterTimer);
  }

  @HostListener('document:keydown.escape')
  onEscapeKey(): void { if (this.visible) this.closed.emit(); }

  private rebuild(schema: any): void {
    this.filterQuery = ''; this.scrollTop = 0; this.offsetY = 0; this.isJsonTruncated = false;
    if (!schema) {
      this.title = this.lang = this.version = 'N/A'; this.qCount = this.oCount = 0;
      this.allQuestions = this.filteredQuestions = this.visibleQuestions = [];
      this.totalVirtualHeight = 0; this.jsonPreview = ''; return;
    }
    if (Array.isArray(schema) && schema.length) {
      const def = schema[0];
      const l0 = Array.isArray(def.language) ? def.language[0] : null;
      this.title = l0?.title || 'N/A';
      this.lang = typeof def.language === 'string' ? def.language : (l0?.lng || 'N/A');
      this.version = def.version || 'N/A';
      this.allQuestions = Array.isArray(l0?.question) ? l0.question : [];
      this.qCount = Array.isArray(def.question) ? def.question.length : this.allQuestions.length;
      let o = 0;
      for (const q of this.allQuestions) if (Array.isArray(q?.answer_option)) o += q.answer_option.length;
      this.oCount = o;
      if (this.qCount > PREVIEW_LIMIT) {
        this.isJsonTruncated = true;
        const more = `... (${(this.qCount - PREVIEW_LIMIT).toLocaleString()} more questions omitted from inline preview)`;
        const p: any = { ...def };
        if (Array.isArray(def.question)) p.question = [...def.question.slice(0, PREVIEW_LIMIT), more];
        if (l0 && Array.isArray(l0.question)) p.language = [{ ...l0, question: [...l0.question.slice(0, PREVIEW_LIMIT), more] }, ...def.language.slice(1)];
        if (Array.isArray(def.syncStatus?.questions)) p.syncStatus = { ...def.syncStatus, questions: [...def.syncStatus.questions.slice(0, PREVIEW_LIMIT), more] };
        this.jsonPreview = JSON.stringify([p], null, 2);
      } else {
        this.jsonPreview = JSON.stringify(schema, null, 2);
      }
    } else {
      this.title = schema.title?.default || 'N/A'; this.lang = schema.language || 'N/A'; this.version = schema.version || 'N/A';
      this.qCount = schema.metadata?.questions_count ?? 0; this.oCount = schema.metadata?.options_count ?? 0;
      this.allQuestions = []; this.jsonPreview = JSON.stringify(schema, null, 2);
    }
    this.filteredQuestions = this.allQuestions;
    this.updateVirtualWindow();
  }

  onViewportScroll(e: Event): void {
    this.scrollTop = (e.target as HTMLElement).scrollTop;
    if (this.rafId !== null) return;
    if (typeof requestAnimationFrame === 'function') {
      this.rafId = requestAnimationFrame(() => { this.rafId = null; this.updateVirtualWindow(); this.cdr?.markForCheck(); });
    } else this.updateVirtualWindow();
  }

  onFilterInput(e: Event): void {
    this.filterQuery = (e.target as HTMLInputElement).value;
    if (this.filterTimer !== null) clearTimeout(this.filterTimer);
    this.filterTimer = setTimeout(() => { this.applyFilter(this.filterQuery); this.cdr?.markForCheck(); }, 80);
  }

  applyFilter(query: string): void {
    const q = query.trim().toLowerCase();
    this.scrollTop = 0;
    this.filteredQuestions = !q ? this.allQuestions : this.allQuestions.filter(item => String(item.order ?? '').includes(q) || String(item.title ?? '').toLowerCase().includes(q));
    this.updateVirtualWindow();
  }

  updateVirtualWindow(): void {
    const total = this.filteredQuestions.length;
    this.totalVirtualHeight = total * ROW_H;
    if (!total) { this.visibleQuestions = []; this.offsetY = 0; return; }
    const start = Math.max(0, Math.floor(this.scrollTop / ROW_H) - OVERSCAN);
    const end = Math.min(total, start + Math.ceil(VIEW_H / ROW_H) + OVERSCAN * 2);
    this.offsetY = start * ROW_H;
    this.visibleQuestions = this.filteredQuestions.slice(start, end);
  }

  trackQ(i: number, q: any): any { return q.order ?? i; }
  trackO(i: number, o: any): any { return o._id ?? i; }
  getFormTitle(): string { return this.title; }
  getFormLanguage(): string { return this.lang; }
  getFormVersion(): string { return this.version; }
  getFormQuestionsCount(): number { return this.qCount; }
  getFormOptionsCount(): number { return this.oCount; }
  getFormQuestions(): any[] { return this.allQuestions; }
  formatJsonSchema(): string { return this.jsonPreview; }
}
