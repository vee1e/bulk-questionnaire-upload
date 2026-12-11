import asyncio
import logging
import os
import time
from typing import Any, List, Optional

import orjson
import uvicorn
from database import close_mongo_connection, connect_to_mongo
from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from models.form import FormValidation
from services.database_service import DatabaseService
from services.excel_reader import read_excel_sheets
from services.xlsform_parser import XLSFormParser
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.datastructures import UploadFile as StarletteUploadFile
from utils import log_metric

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB hard limit


def _json_response(payload: Any, status_code: int = 200) -> Response:
    """Fast JSON response using orjson directly, bypassing FastAPI's jsonable_encoder."""
    return Response(
        content=orjson.dumps(payload),
        media_type="application/json",
        status_code=status_code,
    )


# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title="mForm Bulk Upload API")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
_raw_frontend = os.getenv("FRONTEND_URL", "http://localhost:4200")
_allowed_origins = [o.strip().rstrip("/") for o in _raw_frontend.split(",") if o.strip()]
for _dev in ["http://localhost:4200", "http://localhost:8000"]:
    if _dev not in _allowed_origins:
        _allowed_origins.append(_dev)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    max_age=600,
)


# ---------------------------------------------------------------------------
# File-size guard - reads uploaded bytes ONCE (at most MAX_FILE_SIZE + 1)
# so callers reuse the buffer without seeking and re-reading.
# ---------------------------------------------------------------------------
async def _read_upload_bytes(upload: UploadFile, filename: str) -> bytes:
    chunk = await upload.read(MAX_FILE_SIZE + 1)
    if len(chunk) == 0:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Empty file",
                "message": f"The uploaded file '{filename}' is empty (0 bytes).",
                "error_type": "EMPTY_FILE",
                "suggestions": ["Make sure the file contains data", "Check that the file was uploaded completely"],
            },
        )
    if len(chunk) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail={
                "error": "File too large",
                "message": f"File exceeds the {MAX_FILE_SIZE // (1024 * 1024)} MB limit.",
                "error_type": "FILE_TOO_LARGE",
            },
        )
    return chunk


async def _check_file_size(upload: UploadFile, filename: str) -> int:
    data = await _read_upload_bytes(upload, filename)
    await upload.seek(0)
    return len(data)


def _parse_error_detail(error_message: str, filename: str) -> dict:
    base: dict = {
        "error": "Parsing failed",
        "message": f"Failed to parse Excel file '{filename}'.",
        "error_type": "PARSING_ERROR",
        "file_name": filename,
        "suggestions": [
            "Check that the Excel file has the required sheets: 'Forms', 'Questions Info', 'Answer Options'",
            "Verify that all required columns are present in each sheet",
            "Make sure data is properly formatted (numbers in numeric columns)",
        ],
    }
    if "Missing required sheets" in error_message or "does not exist" in error_message or "KeyError" in error_message:
        base.update({"error_type": "MISSING_SHEET", "message": f"A required sheet is missing in '{filename}'."})
    elif "sheet missing required columns" in error_message:
        base.update({"error_type": "MISSING_COLUMNS", "message": f"A required column is missing in '{filename}'."})
    elif "sheet is empty" in error_message or "Empty DataFrame" in error_message:
        base.update({"error_type": "EMPTY_SHEET", "message": f"A required sheet is empty in '{filename}'."})
    elif "No valid questions found" in error_message or "No valid options found" in error_message:
        base.update({"error_type": "INVALID_DATA_FORMAT", "message": "No valid questions or options were found."})
    elif "Failed to read Excel file" in error_message or "Excel file format cannot be determined" in error_message:
        base.update({"error_type": "CORRUPTED_FILE", "message": f"Unable to read '{filename}'. The file may be corrupted or not a valid Excel file."})
    elif "invalid literal for int()" in error_message or "could not convert" in error_message:
        base.update({"error_type": "INVALID_DATA_TYPE", "message": "A column contains a value of the wrong type (e.g. text where a number is expected)."})
    elif "Failed to build form schema" in error_message or "validation error" in error_message.lower():
        base.update({"error_type": "SCHEMA_VALIDATION_ERROR", "message": "Form schema validation failed. Check that all required fields are filled in."})
    elif "Failed to parse form metadata" in error_message:
        base.update({"error_type": "INVALID_FORM_METADATA", "message": "The Forms sheet contains invalid metadata."})
    elif any(k in error_message for k in ["list index out of range", "IndexError", "ValueError", "TypeError"]):
        base.update({"error_type": "DATA_FORMAT_ERROR", "message": "Data format error in the Excel file."})
    elif "Permission denied" in error_message:
        base.update({"error_type": "PERMISSION_ERROR", "message": "The file could not be read."})
    elif "cannot be determined" in error_message or "must specify an engine" in error_message:
        base.update({"error_type": "INVALID_FILE_FORMAT", "message": f"'{filename}' does not appear to be a valid Excel file."})
    return base


# ---------------------------------------------------------------------------
db_service = DatabaseService()

startup_time: Optional[float] = None


@app.on_event("startup")
async def startup_event() -> None:
    global startup_time
    startup_time = time.time()
    asyncio.create_task(_connect_with_log())


async def _connect_with_log() -> None:
    try:
        await connect_to_mongo()
        log_metric("cold_startup_time", time.strftime("%Y-%m-%d %H:%M:%S"))
    except Exception:
        logger.error("MongoDB connection failed at startup")


@app.on_event("shutdown")
async def shutdown_event() -> None:
    await close_mongo_connection()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.post("/api/validate", response_model=FormValidation)
@limiter.limit("60/minute")
async def validate_file(request: Request, file: UploadFile = File(...)):
    """Validate the uploaded Excel file format."""
    if not file.filename or not file.filename.endswith((".xls", ".xlsx")):
        return _json_response({
            "valid": False,
            "message": "Invalid file format. Only .xls/.xlsx files are allowed.",
            "sheets": [],
            "form_metadata": {},
            "questions_count": 0,
            "options_count": 0,
            "errors": None,
            "warnings": None,
        })
    data = await _read_upload_bytes(file, file.filename)
    try:
        parser = XLSFormParser()
        validation_result = parser.validate_bytes(data)
        return _json_response(validation_result)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error validating file: {e}")
        raise HTTPException(status_code=400, detail="File validation failed. Check the file format and try again.")


@app.post("/api/forms/parse")
@limiter.limit("60/minute")
async def parse_file(request: Request):
    """Parse the uploaded Excel file and return tempData.json format without saving to database."""
    form = await request.form()
    file_field = form.get("file")
    filename: Optional[str] = None
    upload: Optional[UploadFile] = None

    if isinstance(file_field, (UploadFile, StarletteUploadFile)):
        upload = file_field
        filename = file_field.filename
    elif isinstance(file_field, str):
        filename = file_field

    if not filename:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Missing file",
                "message": "No file was uploaded. Please select an Excel file (.xls or .xlsx) to parse.",
                "error_type": "MISSING_FILE",
                "suggestions": ["Make sure to select a file before submitting"],
            },
        )

    if not filename.endswith((".xls", ".xlsx")):
        ext = filename.rsplit(".", 1)[-1] if "." in filename else "unknown"
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Invalid file format",
                "message": f"Only Excel files (.xls, .xlsx) are supported. Received: '.{ext}'",
                "error_type": "INVALID_FILE_FORMAT",
                "received_format": ext,
                "supported_formats": ["xls", "xlsx"],
            },
        )

    if not upload:
        raise HTTPException(
            status_code=400,
            detail={"error": "Missing file", "message": "No file content was uploaded.", "error_type": "MISSING_FILE"},
        )

    data = await _read_upload_bytes(upload, filename)

    try:
        parser = XLSFormParser()
        result = parser.parse_bytes_only(data, filename=filename, as_json_bytes=True)

        if isinstance(result, bytes):
            return Response(content=result, media_type="application/json")
        if isinstance(result, dict) and result.get("valid") is False:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "Validation failed",
                    "message": result.get("message", "File validation failed"),
                    "error_type": "VALIDATION_ERROR",
                    "file_name": result.get("file_name", filename),
                    "errors": result.get("errors", []),
                    "warnings": result.get("warnings", []),
                    "suggestions": ["Fix the validation errors listed below", "Check that all required fields are filled in"],
                },
            )
        return _json_response(result)
    except HTTPException:
        raise
    except Exception as e:
        error_message = str(e)
        logger.error(f"Error parsing file {filename}: {error_message}")
        raise HTTPException(status_code=400, detail=_parse_error_detail(error_message, filename))


@app.post("/api/upload")
@limiter.limit("30/minute")
async def upload_files(request: Request, files: List[UploadFile] = File(...)):
    """Parse and save multiple uploaded XLSForm files concurrently."""
    parser = XLSFormParser()

    async def process_file(file: UploadFile):
        try:
            data = await _read_upload_bytes(file, file.filename or "")
            return await parser.parse_bytes(data, filename=file.filename)
        except HTTPException as exc:
            return {"error": exc.detail, "filename": file.filename, "error_type": "FILE_ERROR"}
        except Exception as e:
            logger.error(f"Error processing file {file.filename}: {e}")
            if hasattr(e, "validation_errors") and hasattr(e, "validation_warnings"):
                return {
                    "error": "Validation failed",
                    "message": "File failed validation.",
                    "error_type": "VALIDATION_ERROR",
                    "filename": file.filename,
                    "errors": e.validation_errors,
                    "warnings": e.validation_warnings,
                }
            return {"error": "Processing failed", "filename": file.filename, "error_type": "PROCESSING_ERROR"}

    batch_start = time.time()
    results = await asyncio.gather(*(process_file(f) for f in files))
    batch_time = time.time() - batch_start
    log_metric("all_forms_batch_process_time", batch_time)
    log_metric("total_forms", len(files))
    if files:
        log_metric("avg_one_form_process_time", batch_time / len(files))
    return _json_response(results)


@app.get("/api/forms")
@limiter.limit("120/minute")
async def get_all_forms(request: Request):
    """Get all forms from the database."""
    try:
        forms = await db_service.get_all_forms()
        return _json_response({"forms": forms, "count": len(forms)})
    except Exception as e:
        logger.error(f"Error getting forms: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve forms.")


@app.get("/api/forms/{form_id}")
@limiter.limit("120/minute")
async def get_form_by_id(request: Request, form_id: str):
    """Get a specific form by ID in tempData.json format."""
    try:
        form, questions, options = await asyncio.gather(
            db_service.get_form_by_id(form_id),
            db_service.get_questions_by_form_id(form_id),
            db_service.get_options_by_form_id(form_id),
        )
        if not form:
            raise HTTPException(status_code=404, detail="Form not found")
        parser = XLSFormParser()
        return Response(
            content=parser.convert_db_to_temp_data_json_bytes(form, questions, options),
            media_type="application/json",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting form {form_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve form.")


@app.put("/api/forms/{form_id}/update")
@limiter.limit("30/minute")
async def update_form(request: Request, form_id: str, file: UploadFile = File(...)):
    """Update an existing form by ID with a new XLS file."""
    if not file.filename or not file.filename.endswith((".xls", ".xlsx")):
        raise HTTPException(status_code=400, detail="Invalid file format. Only .xls/.xlsx files are allowed.")
    data = await _read_upload_bytes(file, file.filename)
    try:
        parser = XLSFormParser()

        try:
            df_dict = read_excel_sheets(data)
        except Exception as e:
            logger.error(f"Error reading file for update {form_id}: {e}")
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "Validation failed",
                    "message": "Could not read or process the file.",
                    "error_type": "VALIDATION_ERROR",
                    "errors": [{"type": "file_error", "message": "Unable to read file. It may be corrupted or not a valid Excel file.", "location": "file"}],
                    "warnings": [],
                },
            )
        validation_result = parser.validate_sheets(df_dict)
        if not validation_result["valid"]:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "Validation failed",
                    "message": validation_result.get("message", "File validation failed"),
                    "error_type": "VALIDATION_ERROR",
                    "errors": validation_result.get("errors", []),
                    "warnings": validation_result.get("warnings", []),
                },
            )
        form_metadata = parser._parse_form_metadata(df_dict["Forms"])
        questions_data = parser._parse_questions_data(df_dict["Questions Info"])
        options_data = parser._parse_options_data(df_dict["Answer Options"])

        if hasattr(db_service, "update_form_and_return"):
            payload = await db_service.update_form_and_return(form_id, form_metadata, questions_data, options_data)
            if payload is None:
                raise HTTPException(status_code=500, detail="Failed to update form.")
            return _json_response(payload)

        success = await db_service.update_form(form_id, form_metadata, questions_data, options_data)
        if not success:
            raise HTTPException(status_code=500, detail="Failed to update form.")

        form, questions, options = await asyncio.gather(
            db_service.get_form_by_id(form_id),
            db_service.get_questions_by_form_id(form_id),
            db_service.get_options_by_form_id(form_id),
        )
        return _json_response({
            "form": form,
            "questions": questions,
            "options": options,
            "questions_count": len(questions),
            "options_count": len(options),
        })
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating form {form_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to update form.")


@app.delete("/api/forms/{form_id}")
@limiter.limit("30/minute")
async def delete_form(request: Request, form_id: str):
    """Delete a form and all related data."""
    start = time.time()
    try:
        if hasattr(db_service, "delete_form_with_counts"):
            success, q_count, o_count = await db_service.delete_form_with_counts(form_id)
        else:
            success = await db_service.delete_form(form_id)
            q_count = 0
            o_count = 0
        log_metric("delete_form_time", time.time() - start)
        log_metric("deleted_questions", q_count)
        log_metric("deleted_options", o_count)
        if not success:
            raise HTTPException(status_code=404, detail="Form not found")
        return _json_response({"message": "Form deleted successfully"})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting form {form_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete form.")


@app.delete("/api/forms")
@limiter.limit("10/minute")
async def delete_all_forms(request: Request):
    """Delete all forms and all related data."""
    start = time.time()
    try:
        counts = await db_service.delete_all_forms()
        if not counts:
            raise HTTPException(status_code=500, detail="Failed to delete all forms.")
        log_metric("delete_all_forms_time", time.time() - start)
        log_metric("deleted_forms", counts.get("forms", 0))
        log_metric("deleted_questions", counts.get("questions", 0))
        log_metric("deleted_options", counts.get("options", 0))
        return _json_response({"message": "All forms deleted successfully"})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting all forms: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete all forms.")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
