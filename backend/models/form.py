from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class ValidationIssue(BaseModel):
    type: str
    message: str
    location: str
    row: Optional[int] = None
    column: Optional[str] = None


ValidationError = ValidationWarning = ValidationIssue


class SheetValidation(BaseModel):
    name: str
    exists: bool
    columns: List[str]
    required_columns: List[str]
    missing_columns: List[str]
    row_count: int


class FormValidation(BaseModel):
    valid: bool
    message: str
    sheets: Optional[List[SheetValidation]] = None
    form_metadata: Optional[Dict[str, Any]] = None
    questions_count: Optional[int] = None
    options_count: Optional[int] = None
    errors: Optional[List[ValidationIssue]] = None
    warnings: Optional[List[ValidationIssue]] = None
