import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from models.form import FormGroup, Question
from services.excel_reader import Sheet, not_na, parse_iso_datetime

logger = logging.getLogger(__name__)


class XLSFormDataParser:
    """Pure Sheet -> dict transformation, no I/O, no async."""

    def _parse_form_metadata(self, forms_df: Sheet) -> Dict[str, Any]:
        """Parse form metadata from Forms sheet."""
        metadata = {
            "language": "en",
            "title": "Untitled Form",
            "version": "1.0.0",
            "created_at": datetime.now().isoformat(),
        }
        if forms_df._raw_rows:
            first = forms_df._raw_rows[0]
            col_idx = forms_df._col_index
            i = col_idx.get("Language")
            if i is not None and not_na(first[i]):
                metadata["language"] = str(first[i]).strip()
            i = col_idx.get("Title")
            if i is not None and not_na(first[i]):
                metadata["title"] = str(first[i]).strip()
            i = col_idx.get("Version")
            if i is not None and not_na(first[i]):
                metadata["version"] = str(first[i]).strip()
            i = col_idx.get("Created At")
            if i is not None and not_na(first[i]):
                try:
                    metadata["created_at"] = parse_iso_datetime(first[i])
                except Exception:
                    pass
        return metadata

    def _parse_questions_data(self, questions_df: Sheet) -> List[Dict[str, Any]]:
        """Parse questions data for database storage."""
        now = datetime.now().isoformat()
        col_idx = questions_df._col_index
        i_order = col_idx["Order"]
        i_title = col_idx["Title"]
        i_seq = col_idx["View Sequence"]
        i_type = col_idx["Input Type"]
        return [
            {
                "order": row[i_order] if type(row[i_order]) is int else int(row[i_order]),
                "title": row[i_title] if type(row[i_title]) is str else str(row[i_title]),
                "view_sequence": row[i_seq] if type(row[i_seq]) is int else int(row[i_seq]),
                "input_type": row[i_type] if type(row[i_type]) is int else int(row[i_type]),
                "created_at": now,
            }
            for row in questions_df._raw_rows
        ]

    def _parse_options_data(self, options_df: Sheet) -> List[Dict[str, Any]]:
        """Parse options data for database storage."""
        now = datetime.now().isoformat()
        col_idx = options_df._col_index
        i_order = col_idx["Order"]
        i_id = col_idx["Id"]
        i_label = col_idx["Label"]
        return [
            {
                "order": row[i_order] if type(row[i_order]) is int else int(row[i_order]),
                "option_id": row[i_id] if type(row[i_id]) is int else int(row[i_id]),
                "label": row[i_label] if type(row[i_label]) is str else str(row[i_label]),
                "created_at": now,
            }
            for row in options_df._raw_rows
        ]

    def _build_questions_db_docs(
        self,
        extracted_questions: List[Tuple[int, str, str, int, str, int, str]],
        now: str,
    ) -> List[Dict[str, Any]]:
        return [
            {
                "order": q[0],
                "title": q[2],
                "view_sequence": q[3],
                "input_type": q[5],
                "created_at": now,
            }
            for q in extracted_questions
        ]

    def _build_options_db_docs(
        self,
        extracted_options: List[Tuple[int, int, str]],
        now: str,
    ) -> List[Dict[str, Any]]:
        return [
            {
                "order": o[0],
                "option_id": o[1],
                "label": o[2],
                "created_at": now,
            }
            for o in extracted_options
        ]

    def _get_form_title(self, forms_df: Sheet) -> Dict[str, str]:
        if forms_df._raw_rows:
            i = forms_df._col_index.get("Title")
            if i is not None:
                return {"default": forms_df._raw_rows[0][i]}
        return {"default": "Untitled Form"}

    def _build_groups_dicts(
        self,
        extracted_questions: List[Tuple[int, str, str, int, str, int, str]],
        options_by_order: Dict[int, List[Tuple[str, str]]],
    ) -> List[Dict[str, Any]]:
        questions: List[Dict[str, Any]] = []
        for q in extracted_questions:
            matching = options_by_order.get(q[0])
            choices: Optional[List[Dict[str, Any]]] = (
                [{"name": opt_id, "label": {"default": lbl}} for opt_id, lbl in matching]
                if matching
                else None
            )
            questions.append(
                {
                    "type": q[6].lower(),
                    "name": q[1],
                    "label": {"default": q[2]},
                    "required": False,
                    "constraints": None,
                    "choices": choices,
                    "appearance": None,
                    "relevant": None,
                    "calculation": None,
                    "default": None,
                    "hint": None,
                }
            )
        return [
            {
                "name": "default",
                "label": {"default": "Default Group"},
                "questions": questions,
                "appearance": None,
                "relevant": None,
            }
        ]

    def _parse_questions(self, questions_df: Sheet, options_df: Sheet) -> List[FormGroup]:
        options_by_order = options_df.group_by_int("Order")
        questions: List[Question] = []
        for _, row in questions_df.iterrows():
            questions.append(self._parse_question(row, options_by_order))
        return [FormGroup(name="default", label={"default": "Default Group"}, questions=questions)]

    def _parse_question(
        self,
        row: Dict[str, Any],
        options_by_order: Dict[int, List[Dict[str, Any]]],
    ) -> Question:
        input_type = str(row["Input Type"]).lower()
        question_data: Dict[str, Any] = {
            "type": input_type,
            "name": str(row["Order"]),
            "label": {"default": row["Title"]},
            "required": False,
            "appearance": None,
            "relevant": None,
            "calculation": None,
            "default": None,
            "hint": None,
        }
        try:
            order_int = int(row["Order"])
        except (ValueError, TypeError):
            order_int = None
        matching_choices = options_by_order.get(order_int) if order_int is not None else None
        if matching_choices:
            question_data["choices"] = [
                {"name": str(choice["Id"]), "label": {"default": choice["Label"]}}
                for choice in matching_choices
            ]
        return Question(**question_data)
