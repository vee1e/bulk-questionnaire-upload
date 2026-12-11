"""
XLSFormParser - slim facade composing XLSFormValidator, XLSFormDataParser,
and XLSFormTemplateBuilder with single-pass validation, extraction, and
concurrent MongoDB persistence.
"""

import asyncio
import logging
import os
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Union

from fastapi import UploadFile
from services.database_service import DatabaseService
from services.excel_reader import read_excel_sheets
from services.xlsform_data_parser import XLSFormDataParser
from services.xlsform_template_builder import XLSFormTemplateBuilder
from services.xlsform_validator import XLSFormValidator

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from utils import log_metric

logger = logging.getLogger(__name__)


class XLSFormParser:
    """Facade that composes XLSFormValidator, XLSFormDataParser, and XLSFormTemplateBuilder."""

    REQUIRED_SHEETS = XLSFormValidator.REQUIRED_SHEETS
    REQUIRED_FORMS_COLUMNS = XLSFormValidator.REQUIRED_FORMS_COLUMNS
    OPTIONAL_FORMS_COLUMNS = XLSFormValidator.OPTIONAL_FORMS_COLUMNS
    REQUIRED_QUESTIONS_COLUMNS = XLSFormValidator.REQUIRED_QUESTIONS_COLUMNS
    REQUIRED_OPTIONS_COLUMNS = XLSFormValidator.REQUIRED_OPTIONS_COLUMNS
    SUPPORTED_QUESTION_TYPES = XLSFormValidator.SUPPORTED_QUESTION_TYPES
    VALID_LANGUAGES = XLSFormValidator.VALID_LANGUAGES

    _SHARED_VALIDATOR = XLSFormValidator()
    _SHARED_DATA_PARSER = XLSFormDataParser()
    _SHARED_TEMPLATE_BUILDER = XLSFormTemplateBuilder()

    def __init__(self):
        self.db_service = DatabaseService()
        self._validator = self._SHARED_VALIDATOR
        self._data_parser = self._SHARED_DATA_PARSER
        self._template_builder = self._SHARED_TEMPLATE_BUILDER

    def _convert_db_to_temp_data_format(self, form, questions, options):
        return self._template_builder._convert_db_to_temp_data_format(form, questions, options)

    def convert_db_to_temp_data_json_bytes(self, form, questions, options) -> bytes:
        return self._template_builder.convert_db_to_temp_data_json_bytes(form, questions, options)

    def _parse_form_metadata(self, df):
        return self._data_parser._parse_form_metadata(df)

    def _parse_questions_data(self, df):
        return self._data_parser._parse_questions_data(df)

    def _parse_options_data(self, df):
        return self._data_parser._parse_options_data(df)

    def validate_sheets(self, df_dict) -> Dict[str, Any]:
        return self._validator.validate_sheets(df_dict)

    def validate_bytes(self, data: bytes) -> Dict[str, Any]:
        return self._validator.validate_bytes(data)

    async def validate_file(self, file: UploadFile) -> Dict[str, Any]:
        return await self._validator.validate_file(file)

    async def parse_bytes(self, data: bytes, filename: Optional[str] = None) -> Dict[str, Any]:
        """Parse, validate, and persist an XLSForm bytes buffer. Returns ParsedForm dict."""
        start_all = time.time()
        try:
            df_dict = read_excel_sheets(data)

            forms_df = df_dict["Forms"]
            questions_df = df_dict["Questions Info"]
            options_df = df_dict["Answer Options"]

            all_errors: List[Dict[str, Any]] = []
            all_warnings: List[Dict[str, Any]] = []

            fe, fw, _ = self._validator._validate_forms_content(forms_df)
            all_errors.extend(fe)
            all_warnings.extend(fw)

            qe, qw, q_orders, choice_orders, extracted_questions = (
                self._validator._validate_and_extract_questions(questions_df, extract=True)
            )
            all_errors.extend(qe)
            all_warnings.extend(qw)

            oe, ow, o_orders, extracted_options, options_by_order = (
                self._validator._validate_and_extract_options(options_df, extract=True)
            )
            all_errors.extend(oe)
            all_warnings.extend(ow)

            for order in choice_orders - o_orders:
                all_errors.append({
                    "type": "missing_reference",
                    "message": f"Question with Order {order} is a choice question but has no corresponding options",
                    "location": "Cross-reference validation",
                    "row": None,
                    "column": None,
                })
            for order in o_orders - q_orders:
                all_errors.append({
                    "type": "orphaned_reference",
                    "message": f"Options exist for Order {order} but no corresponding question found",
                    "location": "Cross-reference validation",
                    "row": None,
                    "column": None,
                })

            if all_errors:
                error_messages = []
                for err in all_errors:
                    loc = err["location"]
                    if err.get("row"):
                        loc += f" (row {err['row']})"
                    if err.get("column"):
                        loc += f" (column {err['column']})"
                    error_messages.append(f"{err['message']} - {loc}")
                exc = Exception(
                    f"Validation failed with {len(all_errors)} error(s): "
                    + "; ".join(error_messages)
                )
                exc.validation_errors = all_errors  # type: ignore[attr-defined]
                exc.validation_warnings = all_warnings  # type: ignore[attr-defined]
                raise exc

            now_iso = datetime.now().isoformat()
            parsed_metadata = self._data_parser._parse_form_metadata(forms_df)
            questions_data = self._data_parser._build_questions_db_docs(extracted_questions, now_iso)
            options_data = self._data_parser._build_options_db_docs(extracted_options, now_iso)

            start_db = time.time()
            if hasattr(self.db_service, "save_form_bundle"):
                form_id, question_ids, option_ids = await self.db_service.save_form_bundle(
                    parsed_metadata, questions_data, options_data
                )
                db_time = time.time() - start_db
                form_time = db_time
                questions_time = db_time
                options_time = db_time
            else:
                start_form = time.time()
                form_id = await self.db_service.save_form(parsed_metadata)
                form_time = time.time() - start_form
                try:
                    start_qo = time.time()
                    question_ids, option_ids = await asyncio.gather(
                        self.db_service.save_questions(questions_data, form_id),
                        self.db_service.save_options(options_data, form_id),
                    )
                    questions_time = time.time() - start_qo
                    options_time = questions_time
                except Exception:
                    try:
                        await self.db_service.delete_form(form_id)
                    except Exception:
                        pass
                    raise

            log_metric("form_process_time", form_time)
            log_metric("questions_process_time", questions_time)
            if questions_data:
                log_metric("avg_one_question_process_time", questions_time / len(questions_data))
            log_metric("options_process_time", options_time)
            if options_data:
                log_metric("avg_one_option_process_time", options_time / len(options_data))

            form_title = self._data_parser._get_form_title(forms_df)
            form_version = parsed_metadata.get("version", "1.0.0")
            groups = self._data_parser._build_groups_dicts(extracted_questions, options_by_order)

            total_time = time.time() - start_all
            log_metric("total_form_upload_time", total_time)

            return {
                "id": form_id,
                "title": form_title,
                "version": form_version,
                "groups": groups,
                "settings": None,
                "metadata": {
                    "questions_count": len(questions_data),
                    "options_count": len(options_data),
                    "saved_question_ids": question_ids,
                    "saved_option_ids": option_ids,
                    "form_process_time": form_time,
                    "questions_process_time": questions_time,
                    "options_process_time": options_time,
                    "total_form_upload_time": total_time,
                    "validation_warnings": all_warnings,
                },
            }
        except Exception as e:
            logger.error(f"Error parsing file: {str(e)}")
            raise

    async def parse_file(self, file: UploadFile) -> Dict[str, Any]:
        """Parse, validate, and persist an uploaded XLSForm file."""
        try:
            data = await file.read()
            return await self.parse_bytes(data, filename=file.filename)
        finally:
            await file.seek(0)

    def parse_bytes_only(self, data: bytes, filename: Optional[str] = None, *, as_json_bytes: bool = False) -> Union[bytes, List[Dict[str, Any]], Dict[str, Any]]:
        """Parse an XLSForm bytes buffer and return tempData.json format without saving."""
        start_all = time.time()
        try:
            try:
                df_dict = read_excel_sheets(data)
            except Exception as e:
                msg = str(e)
                if "Excel file format cannot be determined" in msg:
                    err_type, err_msg = "invalid_file_format", (
                        "File is not a valid Excel file. "
                        "It may be a CSV file with .xlsx extension or corrupted."
                    )
                elif "password-protected" in msg.lower():
                    err_type, err_msg = "password_protected", "Excel file is password-protected."
                elif "corrupted" in msg.lower():
                    err_type, err_msg = "corrupted_file", "Excel file appears to be corrupted."
                else:
                    err_type, err_msg = "file_read_error", f"Failed to read Excel file: {msg}"
                return {
                    "valid": False,
                    "message": "Validation failed with 1 error(s) and 0 warning(s).",
                    "errors": [{"type": err_type, "message": err_msg, "location": "File structure", "row": None, "column": None}],
                    "warnings": [],
                    "file_name": filename,
                }

            all_errors: List[Dict[str, Any]] = []
            all_warnings: List[Dict[str, Any]] = []

            sheet_ok: Dict[str, bool] = {}
            for sheet_name, required_cols in (
                ("Forms", self._validator.REQUIRED_FORMS_COLUMNS),
                ("Questions Info", self._validator.REQUIRED_QUESTIONS_COLUMNS),
                ("Answer Options", self._validator.REQUIRED_OPTIONS_COLUMNS),
            ):
                v = self._validator._validate_sheet(df_dict, sheet_name, required_cols)
                if not v["exists"]:
                    sheet_ok[sheet_name] = False
                    all_errors.append({
                        "type": "missing_sheet",
                        "message": f'Required sheet "{sheet_name}" is missing',
                        "location": "File structure",
                        "row": None,
                        "column": None,
                    })
                elif v["missing_columns"]:
                    sheet_ok[sheet_name] = False
                    for col in v["missing_columns"]:
                        all_errors.append({
                            "type": "missing_column",
                            "message": f'Required column "{col}" is missing',
                            "location": f"{sheet_name} sheet",
                            "row": None,
                            "column": col,
                        })
                else:
                    sheet_ok[sheet_name] = True

            if sheet_ok["Forms"]:
                forms_df = df_dict["Forms"]
                if not forms_df.empty:
                    fe, fw, _ = self._validator._validate_forms_content(forms_df)
                    all_errors.extend(fe)
                    all_warnings.extend(fw)
                else:
                    all_errors.append({"type": "missing_data", "message": "Forms sheet is empty", "location": "Forms sheet", "row": None, "column": None})

            q_orders = set()
            choice_orders = set()
            extracted_questions: List[Any] = []
            if sheet_ok["Questions Info"]:
                questions_df = df_dict["Questions Info"]
                if not questions_df.empty:
                    qe, qw, q_orders, choice_orders, extracted_questions = (
                        self._validator._validate_and_extract_questions(questions_df, extract=True)
                    )
                    all_errors.extend(qe)
                    all_warnings.extend(qw)
                else:
                    all_errors.append({"type": "missing_data", "message": "Questions Info sheet is empty", "location": "Questions Info sheet", "row": None, "column": None})

            o_orders = set()
            options_by_order: Dict[int, List[Any]] = {}
            if sheet_ok["Answer Options"]:
                options_df = df_dict["Answer Options"]
                if not options_df.empty:
                    oe, ow, o_orders, _, options_by_order = (
                        self._validator._validate_and_extract_options(options_df, extract=True)
                    )
                    all_errors.extend(oe)
                    all_warnings.extend(ow)
                else:
                    all_warnings.append({"type": "missing_data", "message": "Answer Options sheet is empty", "location": "Answer Options sheet", "row": None, "column": None})

            if sheet_ok["Questions Info"] and sheet_ok["Answer Options"]:
                if not df_dict["Questions Info"].empty and not df_dict["Answer Options"].empty:
                    for order in choice_orders - o_orders:
                        all_errors.append({
                            "type": "missing_reference",
                            "message": f"Question with Order {order} is a choice question but has no corresponding options",
                            "location": "Cross-reference validation",
                            "row": None,
                            "column": None,
                        })
                    for order in o_orders - q_orders:
                        all_errors.append({
                            "type": "orphaned_reference",
                            "message": f"Options exist for Order {order} but no corresponding question found",
                            "location": "Cross-reference validation",
                            "row": None,
                            "column": None,
                        })

            if all_errors:
                return {
                    "valid": False,
                    "message": f"Validation failed with {len(all_errors)} error(s) and {len(all_warnings)} warning(s).",
                    "errors": all_errors,
                    "warnings": all_warnings,
                    "file_name": filename,
                }

            if not extracted_questions:
                raise Exception("No valid questions found in 'Questions Info' sheet.")

            if as_json_bytes:
                temp_data_bytes = self._template_builder.build_temp_data_json_bytes_from_extracted(
                    df_dict["Forms"], extracted_questions, options_by_order
                )
                log_metric("parse_only_time", time.time() - start_all)
                return temp_data_bytes

            temp_data_format = self._template_builder._build_temp_data_from_extracted(
                df_dict["Forms"], extracted_questions, options_by_order
            )
            log_metric("parse_only_time", time.time() - start_all)
            return temp_data_format

        except Exception as e:
            logger.error(f"Error parsing file {filename}: {str(e)}")
            raise

    async def parse_file_only(self, file: UploadFile) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
        """Parse an uploaded XLSForm and return tempData.json format without saving."""
        try:
            data = await file.read()
            return self.parse_bytes_only(data, filename=file.filename)
        finally:
            await file.seek(0)
