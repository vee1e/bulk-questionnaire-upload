import { Component, Output, EventEmitter, ViewChild, ElementRef, HostListener, ChangeDetectionStrategy } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';

@Component({
  selector: 'app-search',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, MatIconModule],
  template: `
    <div class="search-box">
      <mat-icon>search</mat-icon>
      <input #searchInput type="text" placeholder="Search forms... (Ctrl/⌘+K)" [(ngModel)]="searchQuery" (input)="search.emit(searchQuery)" />
    </div>
  `,
  styles: [`
    .search-box { max-width: 400px; margin: 0 auto; display: flex; align-items: center; gap: 8px; background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.15); border-radius: 12px; padding: 10px 14px; }
    .search-box:focus-within { border-color: rgba(255,255,255,0.4); background: rgba(255,255,255,0.1); }
    mat-icon { color: rgba(255,255,255,0.7); font-size: 20px; width: 20px; height: 20px; }
    input { flex: 1; background: transparent; border: none; outline: none; color: #fff; font-size: 15px; }
    input::placeholder { color: rgba(255,255,255,0.5); }
  `]
})
export class SearchComponent {
  @Output() search = new EventEmitter<string>();
  @ViewChild('searchInput') searchInput?: ElementRef<HTMLInputElement>;
  searchQuery = '';

  @HostListener('window:keydown', ['$event'])
  onKeydown(e: KeyboardEvent): void {
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      this.searchInput?.nativeElement.focus();
    }
  }
}
