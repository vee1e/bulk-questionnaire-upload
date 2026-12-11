import { Component, Input, Output, EventEmitter, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule, DatePipe } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { FormData } from '../../services/form.service';

@Component({
  selector: 'app-form-list',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [CommonModule, DatePipe, MatButtonModule, MatIconModule, MatTooltipModule, MatProgressSpinnerModule],
  template: `
    <div *ngIf="forms.length > 0" class="form-list">
      <h3 class="hdr">Parsed Forms</h3>
      <div class="del-all">
        <button mat-raised-button color="warn" id="delete-all-forms-btn" (click)="deleteAllForms.emit()" [disabled]="isDeletingAll">
          <mat-icon>delete_sweep</mat-icon> {{isDeletingAll ? 'Deleting...' : 'Delete All Forms'}}
        </button>
      </div>
      <div *ngFor="let form of forms; trackBy: trackById" class="item"
           [class.loading]="loadingFormId === form.id" [class.previewed]="currentPreviewedFormId === form.id"
           (mouseenter)="formHovered.emit(form)" (click)="formClicked.emit(form)">
        <div class="info">
          <mat-icon *ngIf="loadingFormId !== form.id">description</mat-icon>
          <mat-spinner *ngIf="loadingFormId === form.id" diameter="22"></mat-spinner>
          <div class="meta">
            <h4 [title]="form.title">{{form.title}}</h4>
            <p>{{form.language || 'en'}} &bull; {{form.version || '1.0.0'}} &bull; {{form.created_at ? (form.created_at | date:'short') : 'Unknown'}}</p>
          </div>
        </div>
        <div class="acts">
          <button mat-icon-button (click)="exportForm.emit(form); $event.stopPropagation()" [disabled]="loadingFormId === form.id" matTooltip="Download JSON"><mat-icon>download</mat-icon></button>
          <button mat-icon-button color="accent" (click)="updateForm.emit(form); $event.stopPropagation()" [disabled]="loadingFormId === form.id" matTooltip="Update Form"><mat-icon>refresh</mat-icon></button>
          <button mat-icon-button color="warn" (click)="deleteForm.emit(form); $event.stopPropagation()" [disabled]="loadingFormId === form.id" matTooltip="Delete Form"><mat-icon>delete</mat-icon></button>
        </div>
      </div>
    </div>
  `,
  styles: [`
    .form-list { margin-top: 1rem; }
    .hdr { text-align: center; color: #fff; margin: 0 0 0.5rem; font-size: 1.1rem; font-weight: 600; }
    .del-all { display: flex; justify-content: center; padding: 0.5rem 1rem 1rem; }
    .item { display: flex; align-items: center; justify-content: space-between; padding: 0.75rem 1rem; border-top: 1px solid rgba(255,255,255,0.1); cursor: pointer; }
    .item:hover { background: rgba(255,255,255,0.05); }
    .item.loading { opacity: 0.7; }
    .item.previewed { background: rgba(255,255,255,0.15); border: 2px solid #fff; }
    .info { display: flex; align-items: center; gap: 0.75rem; flex: 1; min-width: 0; }
    .meta { min-width: 0; flex: 1; }
    .meta h4 { margin: 0 0 0.2rem; color: #fff; font-size: 0.95rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .meta p { margin: 0; color: rgba(255,255,255,0.6); font-size: 0.8rem; }
    .acts { display: flex; gap: 0.25rem; }
  `]
})
export class FormListComponent {
  @Input() forms: FormData[] = [];
  @Input() loadingFormId: string | null = null;
  @Input() isDeletingAll = false;
  @Input() currentPreviewedFormId: string | null = null;
  @Output() formClicked = new EventEmitter<FormData>();
  @Output() formHovered = new EventEmitter<FormData>();
  @Output() deleteForm = new EventEmitter<FormData>();
  @Output() exportForm = new EventEmitter<FormData>();
  @Output() updateForm = new EventEmitter<FormData>();
  @Output() deleteAllForms = new EventEmitter<void>();

  trackById(_i: number, f: FormData): string { return f.id; }
}
