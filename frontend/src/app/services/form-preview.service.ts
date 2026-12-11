import { Injectable } from '@angular/core';
import { BehaviorSubject } from 'rxjs';
import { FormDetails } from './form.service';

@Injectable({ providedIn: 'root' })
export class FormPreviewService {
  private selectedSubject = new BehaviorSubject<FormDetails | null>(null);
  private loadingSubject = new BehaviorSubject<string | null>(null);
  private currentIdSubject = new BehaviorSubject<string | null>(null);

  selectedFormDetails$ = this.selectedSubject.asObservable();
  loadingFormId$ = this.loadingSubject.asObservable();
  currentPreviewedFormId$ = this.currentIdSubject.asObservable();

  setSelectedFormDetails(details: FormDetails | null): void {
    this.selectedSubject.next(details);
    this.currentIdSubject.next(details ? details.form.id : null);
  }

  setLoadingFormId(formId: string | null): void { this.loadingSubject.next(formId); }

  closePreview(): void {
    this.selectedSubject.next(null);
    this.loadingSubject.next(null);
    this.currentIdSubject.next(null);
  }
}
