import { Component, OnInit, OnDestroy, HostListener, ChangeDetectionStrategy, ChangeDetectorRef, ViewChild, ElementRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { Subscription } from 'rxjs';
import { FormPreviewService } from '../../services/form-preview.service';
import { FormDetails, FormService, OptionData, PREVIEW_PAGE_SIZE, QuestionData } from '../../services/form.service';

const ROW_H = 104;
const VIEW_H = 380;
const OVERSCAN = 5;

interface RowView { idx: number; q: QuestionData | null; opts: OptionData[]; }

@Component({
  selector: 'app-navbar',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [CommonModule, MatToolbarModule, MatIconModule, MatButtonModule],
  template: `
    <mat-toolbar class="navbar">
      <div class="brand"><mat-icon>description</mat-icon><span>mForm Bulk Upload</span></div>
      <div class="acts" *ngIf="selectedFormDetails">
        <span class="hint">Shift+J/K: forms &bull; Ctrl+Shift+J/K: questions &bull; Esc: exit</span>
        <button mat-icon-button (click)="closePreview()"><mat-icon>close</mat-icon></button>
      </div>
    </mat-toolbar>

    <div class="backdrop" *ngIf="selectedFormDetails" (click)="closePreview()"></div>
    <div class="panel" *ngIf="selectedFormDetails">
      <div class="hdr">
        <h2>{{selectedFormDetails.form.title}}</h2>
        <p>{{selectedFormDetails.form.language}} &bull; {{selectedFormDetails.form.version}} &bull; {{totalQuestions | number}} questions &bull; {{selectedFormDetails.options_count | number}} options</p>
      </div>
      <div #viewport class="q-viewport" (scroll)="onScroll($event)">
        <div class="spacer" [style.height.px]="totalHeight">
          <div class="window" [style.transform]="'translateY(' + offsetY + 'px)'">
            <div *ngFor="let item of visibleQuestions; trackBy: trackQ" class="q-item" [class.active]="item.idx === currentQuestionIndex" [class.skeleton]="!item.q">
              <ng-container *ngIf="item.q; else loadingRow">
                <div class="q-top">
                  <span class="num">{{item.idx + 1}}</span>
                  <h4 [title]="item.q.title">{{item.q.title}}</h4>
                  <span class="pill">Type {{item.q.input_type}} &bull; Order {{item.q.order}}</span>
                </div>
                <div class="opts" *ngIf="item.opts.length > 0">
                  <span class="opt" *ngFor="let o of item.opts.slice(0, 6); trackBy: trackO"><strong>{{o.option_id}}:</strong> {{o.label}}</span>
                  <span class="more" *ngIf="item.opts.length > 6">+{{item.opts.length - 6}} more</span>
                </div>
              </ng-container>
              <ng-template #loadingRow>
                <div class="q-top"><span class="num">{{item.idx + 1}}</span><span class="skel-bar"></span></div>
              </ng-template>
            </div>
          </div>
        </div>
      </div>
    </div>
  `,
  styles: [`
    .navbar { background: rgba(0,0,0,0.85); color: #fff; position: relative; display: flex; justify-content: flex-end; border-bottom: 1px solid rgba(255,255,255,0.2); z-index: 1000; }
    .brand { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; gap: 0.5rem; font-size: 1.2rem; pointer-events: none; }
    .acts { display: flex; align-items: center; gap: 0.75rem; z-index: 2; }
    .hint { font-size: 0.75rem; color: rgba(255,255,255,0.65); background: rgba(255,255,255,0.08); padding: 4px 8px; border-radius: 4px; }
    .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,0.75); backdrop-filter: blur(5px); z-index: 998; }
    .panel { position: fixed; top: 80px; left: 2rem; right: 2rem; max-height: 75vh; background: #141418; color: #fff; border: 1px solid rgba(255,255,255,0.3); border-radius: 12px; padding: 1.5rem; z-index: 999; display: flex; flex-direction: column; gap: 1rem; }
    .hdr { border-bottom: 1px solid rgba(255,255,255,0.15); padding-bottom: 0.75rem; }
    .hdr h2 { margin: 0 0 0.25rem; font-size: 1.35rem; }
    .hdr p { margin: 0; color: rgba(255,255,255,0.7); font-size: 0.85rem; }
    .q-viewport { height: 380px; overflow-y: auto; border: 1px solid rgba(255,255,255,0.12); border-radius: 8px; padding: 0 0.75rem; contain: strict; }
    .spacer { position: relative; width: 100%; }
    .window { position: absolute; top: 0; left: 0; right: 0; will-change: transform; }
    .q-item { height: 96px; margin: 8px 0; padding: 0.6rem 0.75rem; background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.12); border-radius: 8px; overflow: hidden; box-sizing: border-box; }
    .q-item.active { border: 2px solid #fff; background: rgba(255,255,255,0.1); }
    .q-item.skeleton { opacity: 0.55; }
    .skel-bar { height: 14px; width: 45%; border-radius: 4px; background: rgba(255,255,255,0.14); }
    .q-top { display: flex; align-items: center; gap: 0.6rem; }
    .num { background: #fff; color: #000; min-width: 24px; height: 22px; padding: 0 6px; border-radius: 11px; display: inline-flex; align-items: center; justify-content: center; font-size: 0.75rem; font-weight: 700; }
    .q-top h4 { margin: 0; flex: 1; font-size: 0.92rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .pill { font-size: 0.72rem; color: rgba(255,255,255,0.75); background: rgba(255,255,255,0.09); padding: 2px 6px; border-radius: 4px; white-space: nowrap; }
    .opts { display: flex; gap: 0.35rem; margin-top: 0.45rem; overflow: hidden; white-space: nowrap; }
    .opt { font-size: 0.74rem; color: rgba(255,255,255,0.8); background: rgba(255,255,255,0.07); padding: 2px 6px; border-radius: 4px; }
    .more { font-size: 0.74rem; color: rgba(255,255,255,0.5); }
  `]
})
export class NavbarComponent implements OnInit, OnDestroy {
  @ViewChild('viewport') viewport?: ElementRef<HTMLElement>;
  selectedFormDetails: FormDetails | null = null;
  currentQuestionIndex = 0;
  totalQuestions = 0;
  visibleQuestions: RowView[] = [];
  totalHeight = 0;
  offsetY = 0;

  private pages = new Map<number, QuestionData[]>();
  private loadingPages = new Set<number>();
  private optionsByOrder = new Map<number, OptionData[]>();
  private activeFormId: string | null = null;
  private scrollTop = 0;
  private rafId: number | null = null;
  private sub?: Subscription;

  constructor(private preview: FormPreviewService, private formService: FormService, private cdr: ChangeDetectorRef) {}

  ngOnInit(): void {
    this.sub = this.preview.selectedFormDetails$.subscribe(details => {
      this.selectedFormDetails = details;
      this.currentQuestionIndex = 0;
      this.scrollTop = 0;
      this.pages.clear();
      this.loadingPages.clear();
      this.optionsByOrder.clear();
      this.activeFormId = details?.form.id ?? null;
      this.totalQuestions = details ? (details.questions_count || details.questions.length) : 0;
      if (details) {
        this.ingestPage(details.offset ?? 0, details.questions, details.options);
      }
      if (this.viewport) this.viewport.nativeElement.scrollTop = 0;
      this.updateWindow();
      this.cdr.markForCheck();
    });
  }

  ngOnDestroy(): void {
    this.sub?.unsubscribe();
    if (this.rafId !== null && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(this.rafId);
  }

  private ingestPage(offset: number, questions: QuestionData[], options: OptionData[]): void {
    for (let i = 0; i < questions.length; i++) {
      const absIdx = offset + i;
      const pIdx = Math.floor(absIdx / PREVIEW_PAGE_SIZE);
      let bucket = this.pages.get(pIdx);
      if (!bucket) { bucket = []; this.pages.set(pIdx, bucket); }
      bucket[absIdx - pIdx * PREVIEW_PAGE_SIZE] = questions[i];
    }
    const grouped = new Map<number, OptionData[]>();
    for (const opt of options) {
      let list = grouped.get(opt.order);
      if (!list) { list = []; grouped.set(opt.order, list); }
      list.push(opt);
    }
    grouped.forEach((list, ord) => this.optionsByOrder.set(ord, list));
  }

  private ensurePage(pageIdx: number): void {
    const fid = this.activeFormId;
    if (!fid || pageIdx < 0 || pageIdx * PREVIEW_PAGE_SIZE >= this.totalQuestions) return;
    if (this.pages.has(pageIdx) || this.loadingPages.has(pageIdx)) return;
    this.loadingPages.add(pageIdx);
    const offset = pageIdx * PREVIEW_PAGE_SIZE;
    this.formService.getFormPreview(fid, offset, PREVIEW_PAGE_SIZE).subscribe({
      next: page => {
        this.loadingPages.delete(pageIdx);
        if (this.activeFormId !== fid) return;
        this.ingestPage(offset, page.questions, page.options);
        this.updateWindow();
        this.cdr.markForCheck();
      },
      error: () => this.loadingPages.delete(pageIdx)
    });
  }

  onScroll(e: Event): void {
    this.scrollTop = (e.target as HTMLElement).scrollTop;
    if (this.rafId !== null) return;
    this.rafId = requestAnimationFrame(() => {
      this.rafId = null;
      this.updateWindow();
      this.cdr.markForCheck();
    });
  }

  private updateWindow(): void {
    this.totalHeight = this.totalQuestions * ROW_H;
    if (!this.totalQuestions) { this.visibleQuestions = []; this.offsetY = 0; return; }
    const start = Math.max(0, Math.floor(this.scrollTop / ROW_H) - OVERSCAN);
    const end = Math.min(this.totalQuestions, start + Math.ceil(VIEW_H / ROW_H) + OVERSCAN * 2);
    this.offsetY = start * ROW_H;
    const out: RowView[] = [];
    const firstPage = Math.floor(start / PREVIEW_PAGE_SIZE);
    const lastPage = Math.floor((end - 1) / PREVIEW_PAGE_SIZE);
    for (let p = firstPage; p <= lastPage; p++) this.ensurePage(p);
    // Warm next page ahead when scrolling into the second half of a page
    if (end - firstPage * PREVIEW_PAGE_SIZE > PREVIEW_PAGE_SIZE / 2) this.ensurePage(lastPage + 1);
    for (let i = start; i < end; i++) {
      const pIdx = Math.floor(i / PREVIEW_PAGE_SIZE);
      const q = this.pages.get(pIdx)?.[i - pIdx * PREVIEW_PAGE_SIZE] ?? null;
      out.push({ idx: i, q, opts: q ? (this.optionsByOrder.get(q.order) ?? []) : [] });
    }
    this.visibleQuestions = out;
  }

  @HostListener('document:keydown', ['$event'])
  handleKeydown(e: KeyboardEvent): void {
    if (!this.selectedFormDetails) return;
    if (e.key === 'Escape') { e.preventDefault(); this.closePreview(); return; }
    if (e.shiftKey && (e.ctrlKey || e.metaKey) && (e.key === 'j' || e.key === 'J' || e.key === 'k' || e.key === 'K')) {
      e.preventDefault();
      if (!this.totalQuestions) return;
      const dir = (e.key === 'j' || e.key === 'J') ? 1 : -1;
      this.currentQuestionIndex = Math.max(0, Math.min(this.totalQuestions - 1, this.currentQuestionIndex + dir));
      const targetTop = Math.max(0, this.currentQuestionIndex * ROW_H - VIEW_H / 2);
      this.scrollTop = targetTop;
      if (this.viewport) this.viewport.nativeElement.scrollTop = targetTop;
      this.updateWindow();
      this.cdr.markForCheck();
    }
  }

  closePreview(): void { this.preview.closePreview(); }
  trackQ(_i: number, item: RowView): number { return item.idx; }
  trackO(_i: number, o: OptionData): string | number { return o.id || o.option_id; }
}
