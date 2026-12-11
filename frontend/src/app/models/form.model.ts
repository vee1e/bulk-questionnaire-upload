export interface ValidationIssue {
  type: string;
  message: string;
  location: string;
  row?: number;
  column?: string;
}

export type ValidationError = ValidationIssue;
export type ValidationWarning = ValidationIssue;

export interface SheetValidation {
  name: string;
  exists: boolean;
  columns: string[];
  required_columns: string[];
  missing_columns: string[];
  row_count: number;
}

export interface FormValidation {
  valid: boolean;
  message: string;
  sheets?: SheetValidation[];
  form_metadata?: Record<string, any>;
  questions_count?: number;
  options_count?: number;
  errors?: ValidationIssue[];
  warnings?: ValidationIssue[];
}
