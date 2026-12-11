import { Component, OnInit, OnDestroy, HostListener, ChangeDetectionStrategy, ChangeDetectorRef, ViewChild, ElementRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { Subscription } from 'rxjs';
import { FormPreviewService } from '../../services/form-preview.service';
import { FormDetails, OptionData, QuestionData } from '../../services/form.service';

const ROW_H = 104;
const VIEW_H = 380;
const OVERSCAN = 5;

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
        <p>{{selectedFormDetails.form.language}} &bull; {{selectedFormDetails.form.version}} &bull; {{selectedFormDetails.questions_count | number}} questions &bull; {{selectedFormDetails.options_count | number}} options</p>
      </div>
      <div #viewport class="q-viewport" (scroll)="onScroll($event)">
        <div class="spacer" [style.height.px]="totalHeight">
          <div class="window" [style.transform]="'translateY(' + offsetY + 'px)'">
            <div *ngFor="let item of visibleQuestions; trackBy: trackQ" class="q-item" [class.active]="item.idx === currentQuestionIndex">
              <div class="q-top">
                <span class="num">{{item.idx + 1}}</span>
                <h4 [title]="item.q.title">{{item.q.title}}</h4>
                <span class="pill">Type {{item.q.input_type}} &bull; Order {{item.q.order}}</span>
              </div>
              <div class="opts" *ngIf="item.opts.length > 0">
                <span class="opt" *ngFor="let o of item.opts.slice(0, 6); trackBy: trackO"><strong>{{o.option_id}}:</strong> {{o.label}}</span>
                <span class="more" *ngIf="item.opts.length > 6">+{{item.opts.length - 6}} more</span>
              </div>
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
  visibleQuestions: { idx: number; q: QuestionData; opts: OptionData[] }[] = [];
  totalHeight = 0;
  offsetY = 0;

  private optionsByOrder = new Map<number, OptionData[]>();
  private scrollTop = 0;
  private rafId: number | null = null;
  private sub?: Subscription;

  constructor(private preview: FormPreviewService, private cdr: ChangeDetectorRef) {}

  ngOnInit(): void {
    this.sub = this.preview.selectedFormDetails$.subscribe(details => {
      this.selectedFormDetails = details;
      this.currentQuestionIndex = 0;
      this.scrollTop = 0;
      this.optionsByOrder.clear();
      if (details) {
        // O(O) single pass instead of O(Q * (Q + O)) per CD tick
        for (const opt of details.options) {
          let list = this.optionsByOrder.get(opt.order);
          if (!list) { list = []; this.optionsByOrder.set(opt.order, list); }
          list.push(opt);
        }
      }
      this.updateWindow();
      this.cdr.markForCheck();
    });
  }

  ngOnDestroy(): void {
    this.sub?.unsubscribe();
    if (this.rafId !== null && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(this.rafId);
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
    const qs = this.selectedFormDetails?.questions ?? [];
    this.totalHeight = qs.length * ROW_H;
    if (!qs.length) { this.visibleQuestions = []; this.offsetY = 0; return; }
    const start = Math.max(0, Math.floor(this.scrollTop / ROW_H) - OVERSCAN);
    const end = Math.min(qs.length, start + Math.ceil(VIEW_H / ROW_H) + OVERSCAN * 2);
    this.offsetY = start * ROW_H;
    const out: { idx: number; q: QuestionData; opts: OptionData[] }[] = [];
    for (let i = start; i < end; i++) {
      out.push({ idx: i, q: qs[i], opts: this.optionsByOrder.get(qs[i].order) ?? [] });
    }
    this.visibleQuestions = out;
  }

  @HostListener('document:keydown', ['$event'])
  handleKeydown(e: KeyboardEvent): void {
    if (!this.selectedFormDetails) return;
    if (e.key === 'Escape') { e.preventDefault(); this.closePreview(); return; }
    if (e.shiftKey && (e.ctrlKey || e.metaKey) && (e.key === 'j' || e.key === 'J' || e.key === 'k' || e.key === 'K')) {
      e.preventDefault();
      const total = this.selectedFormDetails.questions.length;
      if (!total) return;
      const dir = (e.key === 'j' || e.key === 'J') ? 1 : -1;
      this.currentQuestionIndex = Math.max(0, Math.min(total - 1, this.currentQuestionIndex + dir));
      const targetTop = Math.max(0, this.currentQuestionIndex * ROW_H - VIEW_H / 2);
      this.scrollTop = targetTop;
      if (this.viewport) this.viewport.nativeElement.scrollTop = targetTop;
      this.updateWindow();
      this.cdr.markForCheck();
    }
  }

  closePreview(): void { this.preview.closePreview(); }
  trackQ(_i: number, item: { idx: number; q: QuestionData }): string | number { return item.q.id || item.idx; }
  trackO(_i: number, o: OptionData): string | number { return o.id || o.option_id; }
}
