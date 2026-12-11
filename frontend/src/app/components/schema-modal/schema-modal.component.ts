import {
  Component,
  Input,
  Output,
  EventEmitter,
  HostListener,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Optional,
  OnDestroy
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';

const PREVIEW_QUESTION_LIMIT = 25;
const QUESTION_ROW_HEIGHT = 86;
const VIEWPORT_HEIGHT = 340;
const OVERSCAN = 5;

@Component({
  selector: 'app-schema-modal',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [CommonModule, MatButtonModule, MatIconModule],
  template: `
    <div *ngIf="visible" class="schema-modal-overlay" (click)="closed.emit()">
      <div class="schema-modal-content" (click)="$event.stopPropagation()">
        <div class="schema-modal-header">
          <h3>
            <mat-icon class="schema-modal-icon">description</mat-icon>
            Parsed Schema: {{fileName}}
          </h3>
          <button mat-icon-button (click)="closed.emit()" class="close-modal-btn">
            <mat-icon>close</mat-icon>
          </button>
        </div>

        <div class="schema-modal-body">
          <div class="schema-section">
            <h4>
              <mat-icon class="section-icon">info</mat-icon>
              Form Information
            </h4>
            <div class="schema-info-grid">
              <div class="info-item">
                <strong>Title:</strong>
                <span>{{getFormTitle()}}</span>
              </div>
              <div class="info-item">
                <strong>Language:</strong>
                <span>{{getFormLanguage()}}</span>
              </div>
              <div class="info-item">
                <strong>Version:</strong>
                <span>{{getFormVersion()}}</span>
              </div>
              <div class="info-item">
                <strong>Questions:</strong>
                <span>{{getFormQuestionsCount() | number}}</span>
              </div>
              <div class="info-item">
                <strong>Options:</strong>
                <span>{{getFormOptionsCount() | number}}</span>
              </div>
            </div>
          </div>

          <div class="schema-section" *ngIf="allQuestions.length > 0">
            <div class="section-header-row">
              <h4>
                <mat-icon class="section-icon">quiz</mat-icon>
                Questions Structure ({{filteredQuestions.length | number}} of {{allQuestions.length | number}})
              </h4>
              <input
                type="text"
                class="question-filter-input"
                [value]="filterQuery"
                (input)="onFilterInput($event)"
                placeholder="Filter by #order or title..." />
            </div>

            <div class="questions-viewport" (scroll)="onViewportScroll($event)">
              <div class="virtual-spacer" [style.height.px]="totalVirtualHeight">
                <div class="virtual-window" [style.transform]="'translateY(' + offsetY + 'px)'">
                  <div *ngFor="let question of visibleQuestions; trackBy: trackQuestion" class="question-item">
                    <div class="question-header">
                      <span class="question-name">#{{question.order}}</span>
                      <span class="question-type">Type {{question.input_type}}</span>
                    </div>
                    <div class="question-label" [title]="question.title">{{question.title}}</div>
                    <div *ngIf="question.answer_option && question.answer_option.length > 0" class="question-choices">
                      <span class="choice-chip" *ngFor="let option of question.answer_option.slice(0, 6); trackBy: trackOption">
                        <strong>{{option._id}}:</strong> {{option.name}}
                      </span>
                      <span *ngIf="question.answer_option.length > 6" class="choice-more">
                        +{{question.answer_option.length - 6}} more
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="schema-section">
            <div class="section-header-row">
              <h4>
                <mat-icon class="section-icon">code</mat-icon>
                Raw JSON Schema
                <span *ngIf="isJsonTruncated" class="truncated-badge">
                  Previewing first 25 of {{allQuestions.length | number}} questions
                </span>
              </h4>
            </div>
            <div class="json-container">
              <pre class="json-content">{{formatJsonSchema()}}</pre>
            </div>
          </div>
        </div>

        <div class="schema-modal-actions">
          <button mat-raised-button color="accent" (click)="copied.emit()">
            <mat-icon>content_copy</mat-icon>
            Copy JSON
          </button>
          <button mat-raised-button color="primary" (click)="downloaded.emit()">
            <mat-icon>download</mat-icon>
            Download JSON
          </button>
          <button mat-raised-button (click)="closed.emit()">
            <mat-icon>close</mat-icon>
            Close
          </button>
        </div>
      </div>
    </div>
  `,
  styles: [`
    .schema-modal-overlay {
      position: fixed;
      top: 0; left: 0; right: 0; bottom: 0;
      background: rgba(0, 0, 0, 0.8);
      display: flex;
      align-items: center;
      justify-content: center;
      z-index: 1000;
      backdrop-filter: blur(4px);
    }

    .schema-modal-content {
      background: rgba(20, 20, 35, 0.95);
      border: 1px solid rgba(255, 255, 255, 0.15);
      border-radius: 12px;
      width: 80vw;
      max-width: 900px;
      max-height: 85vh;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
    }

    .schema-modal-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 1.5rem;
      border-bottom: 1px solid rgba(255, 255, 255, 0.1);
      background: rgba(255, 255, 255, 0.03);

      h3 {
        margin: 0;
        color: #ffffff;
        font-size: 1.1rem;
        font-weight: 600;
        display: flex;
        align-items: center;
        gap: 0.5rem;
      }

      .schema-modal-icon { color: #ffffff; }
      .close-modal-btn { color: rgba(255, 255, 255, 0.7); }
    }

    .schema-modal-body {
      flex: 1;
      overflow-y: auto;
      padding: 1.5rem;
      display: flex;
      flex-direction: column;
      gap: 1.5rem;
    }

    .section-header-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      flex-wrap: wrap;
      margin-bottom: 0.75rem;
      padding-bottom: 0.5rem;
      border-bottom: 1px solid rgba(255, 255, 255, 0.1);

      h4 {
        margin: 0 !important;
        padding: 0 !important;
        border: none !important;
      }
    }

    .question-filter-input {
      background: rgba(255, 255, 255, 0.06);
      border: 1px solid rgba(255, 255, 255, 0.2);
      border-radius: 6px;
      color: #ffffff;
      padding: 0.35rem 0.65rem;
      font-size: 0.85rem;
      min-width: 220px;
      outline: none;

      &:focus {
        border-color: rgba(255, 255, 255, 0.5);
      }
    }

    .truncated-badge {
      font-size: 0.75rem;
      font-weight: 500;
      color: #fbbf24;
      background: rgba(251, 191, 36, 0.14);
      padding: 0.15rem 0.5rem;
      border-radius: 4px;
      margin-left: 0.5rem;
    }

    .schema-section {
      h4 {
        margin: 0 0 1rem 0;
        color: #ffffff;
        font-size: 1rem;
        font-weight: 600;
        display: flex;
        align-items: center;
        gap: 0.5rem;
        padding-bottom: 0.5rem;
        border-bottom: 1px solid rgba(255, 255, 255, 0.1);
      }

      .section-icon {
        color: #ffffff !important;
        font-size: 18px;
      }
    }

    .schema-info-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 1rem;
    }

    .info-item {
      display: flex;
      gap: 0.5rem;
      color: rgba(255, 255, 255, 0.8);
      font-size: 0.9rem;

      strong {
        color: #ffffff;
        min-width: 80px;
      }
    }

    .questions-viewport {
      height: 340px;
      overflow-y: auto;
      border: 1px solid rgba(255, 255, 255, 0.1);
      border-radius: 8px;
      padding: 0 0.75rem;
      background: rgba(255, 255, 255, 0.02);
      contain: strict;
    }

    .virtual-spacer {
      position: relative;
      width: 100%;
    }

    .virtual-window {
      position: absolute;
      top: 0;
      left: 0;
      right: 0;
      will-change: transform;
    }

    .question-item {
      height: 78px;
      margin: 8px 0;
      padding: 0.55rem 0.75rem;
      border: 1px solid rgba(255, 255, 255, 0.1);
      border-radius: 6px;
      background: rgba(255, 255, 255, 0.03);
      overflow: hidden;
      box-sizing: border-box;

      .question-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 0.25rem;

        .question-name {
          color: #ffffff;
          font-weight: 600;
          font-size: 0.82rem;
        }

        .question-type {
          background: rgba(255, 255, 255, 0.1);
          color: #ffffff;
          padding: 0.1rem 0.45rem;
          border-radius: 4px;
          font-size: 0.72rem;
          font-weight: 500;
        }
      }

      .question-label {
        color: rgba(255, 255, 255, 0.85);
        font-size: 0.85rem;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }

      .question-choices {
        display: flex;
        gap: 0.35rem;
        margin-top: 0.25rem;
        overflow: hidden;
        white-space: nowrap;

        .choice-chip {
          font-size: 0.72rem;
          color: rgba(255, 255, 255, 0.75);
          background: rgba(255, 255, 255, 0.07);
          padding: 0.05rem 0.4rem;
          border-radius: 4px;
        }

        .choice-more {
          font-size: 0.72rem;
          color: rgba(255, 255, 255, 0.5);
          padding: 0.05rem 0.25rem;
        }
      }
    }

    .json-container {
      max-height: 280px;
      overflow: auto;
      border: 1px solid rgba(255, 255, 255, 0.1);
      border-radius: 8px;
      background: #0d1117;
    }

    .json-content {
      margin: 0;
      padding: 1rem;
      color: #ffffff;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.78rem;
      line-height: 1.4;
      white-space: pre-wrap;
      word-wrap: break-word;
    }

    .schema-modal-actions {
      display: flex;
      gap: 0.75rem;
      padding: 1.25rem 1.5rem;
      border-top: 1px solid rgba(255, 255, 255, 0.1);
      background: rgba(255, 255, 255, 0.02);
      justify-content: flex-end;
    }

    @media (max-width: 768px) {
      .schema-modal-content {
        width: 95vw;
        max-height: 95vh;
      }
      .schema-info-grid { grid-template-columns: 1fr; }
      .schema-modal-actions { flex-direction: column; }
    }
  `]
})
export class SchemaModalComponent implements OnDestroy {
  private _schema: any = null;
  private cachedTitle = 'N/A';
  private cachedLanguage = 'N/A';
  private cachedVersion = 'N/A';
  private cachedQuestionsCount = 0;
  private cachedOptionsCount = 0;
  private cachedJsonPreview = '';
  private rafId: number | null = null;
  private filterTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(@Optional() private cdr?: ChangeDetectorRef) {}

  allQuestions: any[] = [];
  filteredQuestions: any[] = [];
  visibleQuestions: any[] = [];
  filterQuery = '';
  isJsonTruncated = false;
  totalVirtualHeight = 0;
  offsetY = 0;
  private scrollTop = 0;

  @Input()
  get schema(): any {
    return this._schema;
  }
  set schema(value: any) {
    if (value === this._schema) return;
    this._schema = value;
    this.recomputeCache(value);
  }

  @Input() fileName = '';
  @Input() visible = false;
  @Output() closed = new EventEmitter<void>();
  @Output() copied = new EventEmitter<void>();
  @Output() downloaded = new EventEmitter<void>();

  ngOnDestroy(): void {
    if (this.rafId !== null && typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(this.rafId);
    }
    if (this.filterTimer !== null) {
      clearTimeout(this.filterTimer);
    }
  }

  @HostListener('document:keydown.escape')
  onEscapeKey(): void {
    if (this.visible) {
      this.closed.emit();
    }
  }

  private recomputeCache(schema: any): void {
    this.filterQuery = '';
    this.scrollTop = 0;
    this.offsetY = 0;
    this.isJsonTruncated = false;

    if (!schema) {
      this.cachedTitle = 'N/A';
      this.cachedLanguage = 'N/A';
      this.cachedVersion = 'N/A';
      this.cachedQuestionsCount = 0;
      this.cachedOptionsCount = 0;
      this.allQuestions = [];
      this.filteredQuestions = [];
      this.visibleQuestions = [];
      this.totalVirtualHeight = 0;
      this.cachedJsonPreview = '';
      return;
    }

    // Extract fields once in O(N) instead of on every Angular change-detection tick
    if (Array.isArray(schema) && schema.length > 0) {
      const formDef = schema[0];
      const hasLangArr = Array.isArray(formDef.language) && formDef.language.length > 0;
      const lang0 = hasLangArr ? formDef.language[0] : null;

      this.cachedTitle = lang0?.title || 'N/A';
      this.cachedLanguage = typeof formDef.language === 'string'
        ? formDef.language
        : (lang0?.lng || 'N/A');
      this.cachedVersion = formDef.version || 'N/A';

      const langQuestions: any[] = Array.isArray(lang0?.question) ? lang0.question : [];
      this.allQuestions = langQuestions;
      this.cachedQuestionsCount = Array.isArray(formDef.question)
        ? formDef.question.length
        : langQuestions.length;

      let opts = 0;
      for (let i = 0; i < langQuestions.length; i++) {
        const ao = langQuestions[i]?.answer_option;
        if (Array.isArray(ao)) opts += ao.length;
      }
      this.cachedOptionsCount = opts;
    } else {
      this.cachedTitle = schema.title?.default || 'N/A';
      this.cachedLanguage = schema.language || 'N/A';
      this.cachedVersion = schema.version || 'N/A';
      this.cachedQuestionsCount = schema.metadata?.questions_count ?? 0;
      this.cachedOptionsCount = schema.metadata?.options_count ?? 0;
      this.allQuestions = [];
    }

    this.filteredQuestions = this.allQuestions;
    this.updateVirtualWindow();
    this.cachedJsonPreview = this.buildBoundedJsonPreview(schema);
  }

  private buildBoundedJsonPreview(schema: any): string {
    if (!schema) return '';
    if (Array.isArray(schema) && schema.length > 0 && this.cachedQuestionsCount > PREVIEW_QUESTION_LIMIT) {
      this.isJsonTruncated = true;
      const formDef = schema[0];
      const omitted = this.cachedQuestionsCount - PREVIEW_QUESTION_LIMIT;
      const previewDef: any = { ...formDef };

      if (Array.isArray(formDef.question)) {
        previewDef.question = [
          ...formDef.question.slice(0, PREVIEW_QUESTION_LIMIT),
          `... (${omitted.toLocaleString()} more questions omitted from inline preview — click Copy or Download for full JSON)`
        ];
      }
      if (Array.isArray(formDef.language) && formDef.language.length > 0) {
        const lang0 = formDef.language[0];
        previewDef.language = [
          {
            ...lang0,
            question: Array.isArray(lang0.question)
              ? [
                  ...lang0.question.slice(0, PREVIEW_QUESTION_LIMIT),
                  `... (${omitted.toLocaleString()} more questions omitted from inline preview)`
                ]
              : lang0.question
          },
          ...formDef.language.slice(1)
        ];
      }
      if (formDef.syncStatus && Array.isArray(formDef.syncStatus.questions)) {
        previewDef.syncStatus = {
          ...formDef.syncStatus,
          questions: [
            ...formDef.syncStatus.questions.slice(0, PREVIEW_QUESTION_LIMIT),
            `... (${omitted.toLocaleString()} more sync entries omitted)`
          ]
        };
      }
      return JSON.stringify([previewDef], null, 2);
    }
    return JSON.stringify(schema, null, 2);
  }

  onViewportScroll(event: Event): void {
    const target = event.target as HTMLElement;
    this.scrollTop = target.scrollTop;
    if (this.rafId !== null) return;
    if (typeof requestAnimationFrame === 'function') {
      this.rafId = requestAnimationFrame(() => {
        this.rafId = null;
        this.updateVirtualWindow();
        this.cdr?.markForCheck();
      });
    } else {
      this.updateVirtualWindow();
    }
  }

  onFilterInput(event: Event): void {
    const val = (event.target as HTMLInputElement).value;
    this.filterQuery = val;
    if (this.filterTimer !== null) {
      clearTimeout(this.filterTimer);
    }
    this.filterTimer = setTimeout(() => {
      this.applyFilter(val);
      this.cdr?.markForCheck();
    }, 80);
  }

  applyFilter(query: string): void {
    const q = query.trim().toLowerCase();
    this.scrollTop = 0;
    if (!q) {
      this.filteredQuestions = this.allQuestions;
    } else {
      const out: any[] = [];
      const src = this.allQuestions;
      for (let i = 0; i < src.length; i++) {
        const item = src[i];
        const ord = String(item.order ?? '');
        const title = String(item.title ?? '').toLowerCase();
        if (ord.includes(q) || title.includes(q)) {
          out.push(item);
        }
      }
      this.filteredQuestions = out;
    }
    this.updateVirtualWindow();
  }

  updateVirtualWindow(): void {
    const total = this.filteredQuestions.length;
    this.totalVirtualHeight = total * QUESTION_ROW_HEIGHT;
    if (total === 0) {
      this.visibleQuestions = [];
      this.offsetY = 0;
      return;
    }
    const startIdx = Math.max(0, Math.floor(this.scrollTop / QUESTION_ROW_HEIGHT) - OVERSCAN);
    const visibleCount = Math.ceil(VIEWPORT_HEIGHT / QUESTION_ROW_HEIGHT) + OVERSCAN * 2;
    const endIdx = Math.min(total, startIdx + visibleCount);
    this.offsetY = startIdx * QUESTION_ROW_HEIGHT;
    this.visibleQuestions = this.filteredQuestions.slice(startIdx, endIdx);
  }

  trackQuestion(_index: number, item: any): any {
    return item.order ?? _index;
  }

  trackOption(_index: number, opt: any): any {
    return opt._id ?? _index;
  }

  getFormTitle(): string {
    return this.cachedTitle;
  }

  getFormLanguage(): string {
    return this.cachedLanguage;
  }

  getFormVersion(): string {
    return this.cachedVersion;
  }

  getFormOptionsCount(): number {
    return this.cachedOptionsCount;
  }

  getFormQuestionsCount(): number {
    return this.cachedQuestionsCount;
  }

  getFormQuestions(): any[] {
    return this.allQuestions;
  }

  formatJsonSchema(): string {
    return this.cachedJsonPreview;
  }
}
