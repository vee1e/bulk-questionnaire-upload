import logging
import os
import sys
import time
from typing import Any, Dict, List, Set, Tuple, Union

from services.excel_reader import Sheet, is_na, read_excel_sheets

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from utils import log_metric

logger = logging.getLogger(__name__)


class XLSFormValidator:
    REQUIRED_SHEETS = ["Forms", "Questions Info", "Answer Options"]
    REQUIRED_FORMS_COLUMNS = ["Language", "Title"]
    OPTIONAL_FORMS_COLUMNS = [
        "Version", "Project Order", "Village Order", "Block Order", "District Order",
        "Gram Panchayat Order", "Hamlet Order", "Has Census", "Is Active", "Is Bulk Upload Draft",
        "Is Bulk Upload Response", "Is Custom Label", "Is Dashboard Disable", "Is Draft Disable",
        "Is Dynamic Card", "Is Livelihood", "Is Master", "Is Media", "Is Online",
        "Is Resource Repository", "Is View Only", "Is Visible To All", "Is Preview Enabled",
        "Hide All Label", "Main Form Id", "Filter Data By", "Filter Form Id",
        "Allow Preview Download", "Parallel Import Call", "Error Management Status",
        "Copied Form Id", "Data Migrated", "Enable Asr", "Enable Tts", "Is Auto Calculate",
        "Is Reference Data", "Is Reset For Review Edit", "Offline Review Edit",
    ]
    REQUIRED_QUESTIONS_COLUMNS = ["Order", "Title", "View Sequence", "Input Type"]
    REQUIRED_OPTIONS_COLUMNS = ["Order", "Id", "Label"]

    SUPPORTED_QUESTION_TYPES = {
        1: "text", 2: "select_one", 3: "select_multiple", 4: "integer",
        5: "decimal", 6: "date", 7: "time", 8: "datetime", 9: "note", 10: "calculate",
    }
    _SUPPORTED_TYPE_KEYS = list(SUPPORTED_QUESTION_TYPES.keys())

    VALID_LANGUAGES = ["en", "fr", "es", "de", "it", "pt", "ar", "zh", "ja", "ko", "hi", "ru"]
    _VALID_LANGUAGES_SET = frozenset(VALID_LANGUAGES)
    _VALID_LANGUAGES_STR = ", ".join(VALID_LANGUAGES)

    def validate_sheets(self, df_dict: Dict[str, Sheet]) -> Dict[str, Any]:
        start_validation = time.time()
        sheets_validation = []
        form_metadata: Dict[str, Any] = {}
        questions_count = 0
        options_count = 0
        errors: List[Dict[str, Any]] = []
        warnings: List[Dict[str, Any]] = []

        forms_validation = self._validate_sheet(df_dict, "Forms", self.REQUIRED_FORMS_COLUMNS)
        sheets_validation.append(forms_validation)

        if not forms_validation["exists"]:
            errors.append({"type": "missing_sheet", "message": 'Required sheet "Forms" is missing', "location": "File structure", "row": None, "column": None})
        elif forms_validation["missing_columns"]:
            for col in forms_validation["missing_columns"]:
                errors.append({"type": "missing_column", "message": f'Required column "{col}" is missing', "location": "Forms sheet", "row": None, "column": col})
        else:
            forms_errors, forms_warnings, form_metadata = self._validate_forms_content(df_dict["Forms"])
            errors.extend(forms_errors)
            warnings.extend(forms_warnings)

        questions_validation = self._validate_sheet(df_dict, "Questions Info", self.REQUIRED_QUESTIONS_COLUMNS)
        sheets_validation.append(questions_validation)

        q_ok = questions_validation["exists"] and not questions_validation["missing_columns"]
        question_orders: Set[int] = set()
        choice_question_orders: Set[int] = set()

        if not questions_validation["exists"]:
            errors.append({"type": "missing_sheet", "message": 'Required sheet "Questions Info" is missing', "location": "File structure", "row": None, "column": None})
        elif questions_validation["missing_columns"]:
            for col in questions_validation["missing_columns"]:
                errors.append({"type": "missing_column", "message": f'Required column "{col}" is missing', "location": "Questions Info sheet", "row": None, "column": col})
        else:
            questions_df = df_dict["Questions Info"]
            questions_count = len(questions_df)
            q_errors, q_warnings, question_orders, choice_question_orders, _ = self._validate_and_extract_questions(questions_df, extract=False)
            errors.extend(q_errors)
            warnings.extend(q_warnings)

        options_validation = self._validate_sheet(df_dict, "Answer Options", self.REQUIRED_OPTIONS_COLUMNS)
        sheets_validation.append(options_validation)

        o_ok = options_validation["exists"] and not options_validation["missing_columns"]
        option_orders: Set[int] = set()

        if not options_validation["exists"]:
            errors.append({"type": "missing_sheet", "message": 'Required sheet "Answer Options" is missing', "location": "File structure", "row": None, "column": None})
        elif options_validation["missing_columns"]:
            for col in options_validation["missing_columns"]:
                errors.append({"type": "missing_column", "message": f'Required column "{col}" is missing', "location": "Answer Options sheet", "row": None, "column": col})
        else:
            options_df = df_dict["Answer Options"]
            options_count = len(options_df)
            o_errors, o_warnings, option_orders, _, _ = self._validate_and_extract_options(options_df, extract=False)
            errors.extend(o_errors)
            warnings.extend(o_warnings)

        if q_ok and o_ok:
            for order in choice_question_orders - option_orders:
                errors.append({"type": "missing_reference", "message": f"Question with Order {order} is a choice question but has no corresponding options", "location": "Cross-reference validation", "row": None, "column": None})
            for order in option_orders - question_orders:
                errors.append({"type": "orphaned_reference", "message": f"Options exist for Order {order} but no corresponding question found", "location": "Cross-reference validation", "row": None, "column": None})

        is_valid = all(sheet["exists"] and not sheet["missing_columns"] for sheet in sheets_validation) and len(errors) == 0

        log_metric("validation_time_per_form", time.time() - start_validation)

        return {
            "valid": is_valid,
            "message": "File format is valid." if is_valid else f"Found {len(errors)} error(s) and {len(warnings)} warning(s).",
            "sheets": sheets_validation,
            "form_metadata": form_metadata,
            "questions_count": questions_count,
            "options_count": options_count,
            "errors": errors,
            "warnings": warnings,
        }

    def validate_bytes(self, data: bytes) -> Dict[str, Any]:
        try:
            df_dict = read_excel_sheets(data)
            return self.validate_sheets(df_dict)
        except Exception as e:
            logger.error(f"Error validating file: {str(e)}")
            return {
                "valid": False,
                "message": "Could not read or process the file.",
                "sheets": [],
                "form_metadata": {},
                "questions_count": 0,
                "options_count": 0,
                "errors": [{"type": "file_error", "message": "Unable to read file. It may be corrupted or not a valid Excel file.", "location": "file"}],
                "warnings": [],
            }

    async def validate_file(self, file: Union[Any, bytes]) -> Dict[str, Any]:
        if isinstance(file, (bytes, bytearray, memoryview)):
            return self.validate_bytes(bytes(file))
        try:
            df_dict = read_excel_sheets(file.file)
            return self.validate_sheets(df_dict)
        except Exception as e:
            logger.error(f"Error validating file: {str(e)}")
            return {
                "valid": False,
                "message": "Could not read or process the file.",
                "sheets": [],
                "form_metadata": {},
                "questions_count": 0,
                "options_count": 0,
                "errors": [{"type": "file_error", "message": "Unable to read file. It may be corrupted or not a valid Excel file.", "location": "file"}],
                "warnings": [],
            }
        finally:
            await file.seek(0)

    def _validate_sheet(self, df_dict: Dict[str, Sheet], sheet_name: str, required_columns: List[str]) -> Dict[str, Any]:
        sheet = df_dict.get(sheet_name)
        if sheet is None:
            return {"name": sheet_name, "exists": False, "columns": [], "required_columns": required_columns, "missing_columns": list(required_columns), "row_count": 0}
        col_index = sheet._col_index
        missing_columns = [col for col in required_columns if col not in col_index]
        return {"name": sheet_name, "exists": True, "columns": list(sheet.columns), "required_columns": required_columns, "missing_columns": missing_columns, "row_count": len(sheet._raw_rows)}

    def _validate_forms_content(self, forms_df: Sheet) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
        errors: List[Dict[str, Any]] = []
        warnings: List[Dict[str, Any]] = []
        form_metadata: Dict[str, Any] = {}

        if not forms_df._raw_rows:
            errors.append({"type": "missing_data", "message": "Forms sheet is empty", "location": "Forms sheet", "row": None, "column": None})
            return errors, warnings, form_metadata

        first_row = forms_df._raw_rows[0]
        col_idx = forms_df._col_index

        lang_i = col_idx.get("Language")
        if lang_i is not None:
            raw_lang = first_row[lang_i]
            language = str(raw_lang).strip().lower()
            if is_na(raw_lang) or language == "":
                errors.append({"type": "missing_value", "message": "Language field is required", "location": "Forms sheet", "row": 1, "column": "Language"})
            elif language not in self._VALID_LANGUAGES_SET:
                warnings.append({"type": "invalid_language", "message": f'Language "{language}" is not in the standard ISO 639-1 list. Supported: {self._VALID_LANGUAGES_STR}', "location": "Forms sheet", "row": 1, "column": "Language"})
            form_metadata["language"] = language

        title_i = col_idx.get("Title")
        if title_i is not None:
            raw_title = first_row[title_i]
            title = str(raw_title).strip()
            if is_na(raw_title) or title == "" or title == "nan":
                errors.append({"type": "missing_value", "message": "Title field is required", "location": "Forms sheet", "row": 1, "column": "Title"})
            elif len(title) > 255:
                errors.append({"type": "invalid_value", "message": "Title must be 255 characters or less", "location": "Forms sheet", "row": 1, "column": "Title"})
            else:
                form_metadata["title"] = title

        nrows = len(forms_df._raw_rows)
        if nrows > 1:
            warnings.append({"type": "extra_data", "message": f"Forms sheet contains {nrows} rows, but only the first row is used", "location": "Forms sheet", "row": None, "column": None})

        return errors, warnings, form_metadata

    def _validate_and_extract_questions(
        self,
        questions_df: Sheet,
        *,
        extract: bool = True,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Set[int], Set[int], List[Tuple[int, str, str, int, str, int, str]]]:
        errors: List[Dict[str, Any]] = []
        warnings: List[Dict[str, Any]] = []
        question_orders: Set[int] = set()
        choice_question_orders: Set[int] = set()
        extracted: List[Tuple[int, str, str, int, str, int, str]] = []

        raw_rows = questions_df._raw_rows
        if not raw_rows:
            errors.append({"type": "missing_data", "message": "Questions Info sheet is empty", "location": "Questions Info sheet", "row": None, "column": None})
            return errors, warnings, question_orders, choice_question_orders, extracted

        col_idx = questions_df._col_index
        i_order = col_idx["Order"]
        i_title = col_idx["Title"]
        i_seq = col_idx["View Sequence"]
        i_type = col_idx["Input Type"]

        seen_orders: Set[int] = set()
        seen_sequences: Set[int] = set()
        supported = self.SUPPORTED_QUESTION_TYPES
        supported_keys = self._SUPPORTED_TYPE_KEYS

        for idx, row in enumerate(raw_rows):
            row_num = idx + 2
            row_ok = True

            raw_order = row[i_order]
            order_int = 0
            order_parsed = False
            if type(raw_order) is int:
                order_int = raw_order
                order_parsed = True
                if order_int <= 0:
                    errors.append({"type": "invalid_value", "message": "Order must be a positive integer", "location": "Questions Info sheet", "row": row_num, "column": "Order"})
                    row_ok = False
                elif order_int in seen_orders:
                    errors.append({"type": "duplicate_value", "message": f"Duplicate Order value: {order_int}", "location": "Questions Info sheet", "row": row_num, "column": "Order"})
                    row_ok = False
                else:
                    seen_orders.add(order_int)
            else:
                try:
                    order_int = int(raw_order)
                    order_parsed = True
                    if order_int <= 0:
                        errors.append({"type": "invalid_value", "message": "Order must be a positive integer", "location": "Questions Info sheet", "row": row_num, "column": "Order"})
                        row_ok = False
                    elif order_int in seen_orders:
                        errors.append({"type": "duplicate_value", "message": f"Duplicate Order value: {order_int}", "location": "Questions Info sheet", "row": row_num, "column": "Order"})
                        row_ok = False
                    else:
                        seen_orders.add(order_int)
                except (ValueError, TypeError):
                    errors.append({"type": "invalid_type", "message": "Order must be a valid integer", "location": "Questions Info sheet", "row": row_num, "column": "Order"})
                    row_ok = False

            raw_title = row[i_title]
            if raw_title is None:
                title_str = ""
                errors.append({"type": "missing_value", "message": "Title field is required", "location": "Questions Info sheet", "row": row_num, "column": "Title"})
                row_ok = False
            else:
                title_str = raw_title if type(raw_title) is str else str(raw_title)
                title_stripped = title_str.strip()
                if title_stripped == "" or title_stripped == "nan":
                    errors.append({"type": "missing_value", "message": "Title field is required", "location": "Questions Info sheet", "row": row_num, "column": "Title"})
                    row_ok = False
                elif len(title_stripped) > 1000:
                    warnings.append({"type": "long_value", "message": "Title is very long (>1000 characters), consider shortening", "location": "Questions Info sheet", "row": row_num, "column": "Title"})

            raw_seq = row[i_seq]
            seq_int = 0
            if type(raw_seq) is int:
                seq_int = raw_seq
                if seq_int <= 0:
                    errors.append({"type": "invalid_value", "message": "View Sequence must be a positive integer", "location": "Questions Info sheet", "row": row_num, "column": "View Sequence"})
                    row_ok = False
                elif seq_int in seen_sequences:
                    warnings.append({"type": "duplicate_value", "message": f"Duplicate View Sequence value: {seq_int}", "location": "Questions Info sheet", "row": row_num, "column": "View Sequence"})
                else:
                    seen_sequences.add(seq_int)
            else:
                try:
                    seq_int = int(raw_seq)
                    if seq_int <= 0:
                        errors.append({"type": "invalid_value", "message": "View Sequence must be a positive integer", "location": "Questions Info sheet", "row": row_num, "column": "View Sequence"})
                        row_ok = False
                    elif seq_int in seen_sequences:
                        warnings.append({"type": "duplicate_value", "message": f"Duplicate View Sequence value: {seq_int}", "location": "Questions Info sheet", "row": row_num, "column": "View Sequence"})
                    else:
                        seen_sequences.add(seq_int)
                except (ValueError, TypeError):
                    errors.append({"type": "invalid_type", "message": "View Sequence must be a valid integer", "location": "Questions Info sheet", "row": row_num, "column": "View Sequence"})
                    row_ok = False

            raw_type = row[i_type]
            input_type_int = 0
            type_valid = False
            if type(raw_type) is int:
                input_type_int = raw_type
                type_valid = True
            else:
                try:
                    input_type_int = int(raw_type)
                    type_valid = True
                except (ValueError, TypeError):
                    errors.append({"type": "invalid_type", "message": "Input Type must be a valid integer", "location": "Questions Info sheet", "row": row_num, "column": "Input Type"})
                    row_ok = False

            if type_valid:
                if input_type_int not in supported:
                    errors.append({"type": "unsupported_question_type", "message": f"Unsupported Input Type: {input_type_int}. Supported types: {supported_keys}", "location": "Questions Info sheet", "row": row_num, "column": "Input Type"})
                    row_ok = False
                if order_parsed:
                    question_orders.add(order_int)
                    if input_type_int == 2 or input_type_int == 3:
                        choice_question_orders.add(order_int)

            if extract and row_ok and not errors:
                extracted.append((
                    order_int,
                    str(raw_order),
                    title_str,
                    seq_int,
                    str(raw_seq),
                    input_type_int,
                    str(raw_type),
                ))

        return errors, warnings, question_orders, choice_question_orders, extracted

    def _validate_and_extract_options(
        self,
        options_df: Sheet,
        *,
        extract: bool = True,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Set[int], List[Tuple[int, int, str]], Dict[int, List[Tuple[str, str]]]]:
        errors: List[Dict[str, Any]] = []
        warnings: List[Dict[str, Any]] = []
        option_orders: Set[int] = set()
        extracted: List[Tuple[int, int, str]] = []
        grouped: Dict[int, List[Tuple[str, str]]] = {}

        raw_rows = options_df._raw_rows
        if not raw_rows:
            warnings.append({"type": "missing_data", "message": "Answer Options sheet is empty - no multiple choice questions available", "location": "Answer Options sheet", "row": None, "column": None})
            return errors, warnings, option_orders, extracted, grouped

        col_idx = options_df._col_index
        i_order = col_idx["Order"]
        i_id = col_idx["Id"]
        i_label = col_idx["Label"]

        seen_combinations: Set[int] = set()
        seen_add = seen_combinations.add
        opt_orders_add = option_orders.add
        ext_append = extracted.append
        grp_get = grouped.get
        _type = type
        _int = int
        _str = str
        _len = len
        idx = 1

        for row in raw_rows:
            idx += 1

            raw_order = row[i_order]
            if _type(raw_order) is _int:
                order_int = raw_order
            else:
                try:
                    order_int = _int(raw_order)
                except (ValueError, TypeError):
                    errors.append({"type": "invalid_type", "message": "Order must be a valid integer", "location": "Answer Options sheet", "row": idx, "column": "Order"})
                    continue

            opt_orders_add(order_int)
            row_ok = True
            if order_int <= 0:
                errors.append({"type": "invalid_value", "message": "Order must be a positive integer", "location": "Answer Options sheet", "row": idx, "column": "Order"})
                row_ok = False

            raw_id = row[i_id]
            if _type(raw_id) is _int:
                option_id_int = raw_id
                id_parsed = True
            else:
                try:
                    option_id_int = _int(raw_id)
                    id_parsed = True
                except (ValueError, TypeError):
                    option_id_int = 0
                    id_parsed = False
                    errors.append({"type": "invalid_type", "message": "Id must be a valid integer", "location": "Answer Options sheet", "row": idx, "column": "Id"})
                    row_ok = False

            if id_parsed:
                if option_id_int <= 0:
                    errors.append({"type": "invalid_value", "message": "Id must be a positive integer", "location": "Answer Options sheet", "row": idx, "column": "Id"})
                    row_ok = False
                combo = (order_int << 32) | (option_id_int & 0xFFFFFFFF)
                if combo in seen_combinations:
                    errors.append({"type": "duplicate_value", "message": f"Duplicate Order+Id combination: ({order_int}, {option_id_int})", "location": "Answer Options sheet", "row": idx, "column": "Order+Id"})
                    row_ok = False
                else:
                    seen_add(combo)

            raw_label = row[i_label]
            if raw_label is None:
                label_str = ""
                errors.append({"type": "missing_value", "message": "Label field is required", "location": "Answer Options sheet", "row": idx, "column": "Label"})
                row_ok = False
            else:
                label_str = raw_label if _type(raw_label) is _str else _str(raw_label)
                if label_str and label_str[0] > " " and label_str[-1] > " ":
                    if label_str == "nan":
                        errors.append({"type": "missing_value", "message": "Label field is required", "location": "Answer Options sheet", "row": idx, "column": "Label"})
                        row_ok = False
                    elif _len(label_str) > 500:
                        warnings.append({"type": "long_value", "message": "Label is very long (>500 characters), consider shortening", "location": "Answer Options sheet", "row": idx, "column": "Label"})
                else:
                    label_stripped = label_str.strip()
                    if not label_stripped or label_stripped == "nan":
                        errors.append({"type": "missing_value", "message": "Label field is required", "location": "Answer Options sheet", "row": idx, "column": "Label"})
                        row_ok = False
                    elif _len(label_stripped) > 500:
                        warnings.append({"type": "long_value", "message": "Label is very long (>500 characters), consider shortening", "location": "Answer Options sheet", "row": idx, "column": "Label"})

            if extract and row_ok and not errors:
                ext_append((order_int, option_id_int, label_str))
                opt_pair = (_str(raw_id), label_str)
                bucket = grp_get(order_int)
                if bucket is None:
                    grouped[order_int] = [opt_pair]
                else:
                    bucket.append(opt_pair)

        return errors, warnings, option_orders, extracted, grouped

    def _validate_questions_content(self, questions_df: Sheet) -> tuple:
        errors, warnings, _, _, _ = self._validate_and_extract_questions(questions_df, extract=False)
        return errors, warnings

    def _validate_options_content(self, options_df: Sheet) -> tuple:
        errors, warnings, _, _, _ = self._validate_and_extract_options(options_df, extract=False)
        return errors, warnings

    def _validate_cross_references(self, questions_df: Sheet, options_df: Sheet) -> List[Dict]:
        errors: List[Dict[str, Any]] = []
        choice_question_orders: Set[int] = set()
        question_orders: Set[int] = set()

        q_col = questions_df._col_index
        i_qo = q_col["Order"]
        i_qt = q_col["Input Type"]
        for row in questions_df._raw_rows:
            try:
                order = row[i_qo] if type(row[i_qo]) is int else int(row[i_qo])
                input_type = row[i_qt] if type(row[i_qt]) is int else int(row[i_qt])
                question_orders.add(order)
                if input_type == 2 or input_type == 3:
                    choice_question_orders.add(order)
            except (ValueError, TypeError):
                continue

        option_orders: Set[int] = set()
        o_col = options_df._col_index
        i_oo = o_col["Order"]
        for row in options_df._raw_rows:
            try:
                order = row[i_oo] if type(row[i_oo]) is int else int(row[i_oo])
                option_orders.add(order)
            except (ValueError, TypeError):
                continue

        for order in choice_question_orders - option_orders:
            errors.append({"type": "missing_reference", "message": f"Question with Order {order} is a choice question but has no corresponding options", "location": "Cross-reference validation", "row": None, "column": None})

        for order in option_orders - question_orders:
            errors.append({"type": "orphaned_reference", "message": f"Options exist for Order {order} but no corresponding question found", "location": "Cross-reference validation", "row": None, "column": None})

        return errors
