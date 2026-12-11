import asyncio
from collections import OrderedDict
import logging
import os
import time
from typing import Any, List, Optional, Tuple

import orjson
import uvicorn
from database import close_mongo_connection, connect_to_mongo
from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from models.form import FormValidation
from services.database_service import DatabaseService
from services.xlsform_parser import XLSFormParser
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.datastructures import UploadFile as StarletteUploadFile
from utils import log_metric

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
MAX_FILE_SIZE = 50 * 1024 * 1024


def _json(payload: Any, status: int = 200) -> Response:
    return Response(content=orjson.dumps(payload), media_type="application/json", status_code=status)


limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="mForm Bulk Upload API")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

_origins = [o.strip().rstrip("/") for o in os.getenv("FRONTEND_URL", "http://localhost:4200").split(",") if o.strip()]
for _dev in ("http://localhost:4200", "http://localhost:8000"):
    if _dev not in _origins:
        _origins.append(_dev)

app.add_middleware(
    CORSMiddleware, allow_origins=_origins, allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"], allow_headers=["*"], max_age=600,
)

db_service = DatabaseService()
_PREVIEW_CACHE_MAX = 512
_preview_cache: "OrderedDict[Tuple[str, int, int], bytes]" = OrderedDict()


def _preview_cache_get(key: Tuple[str, int, int]) -> Optional[bytes]:
    val = _preview_cache.get(key)
    if val is not None:
        _preview_cache.move_to_end(key)
    return val


def _preview_cache_put(key: Tuple[str, int, int], data: bytes) -> None:
    _preview_cache[key] = data
    _preview_cache.move_to_end(key)
    while len(_preview_cache) > _PREVIEW_CACHE_MAX:
        _preview_cache.popitem(last=False)


def _preview_cache_evict(form_id: Optional[str] = None) -> None:
    if form_id is None:
        _preview_cache.clear()
        return
    for k in [k for k in _preview_cache if k[0] == form_id]:
        _preview_cache.pop(k, None)


async def _read_upload(upload: UploadFile, filename: str) -> bytes:
    data = await upload.read(MAX_FILE_SIZE + 1)
    if not data:
        raise HTTPException(400, {"error": "Empty file", "message": f"The uploaded file '{filename}' is empty (0 bytes).", "error_type": "EMPTY_FILE"})
    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(413, {"error": "File too large", "message": f"File exceeds the {MAX_FILE_SIZE // (1024 * 1024)} MB limit.", "error_type": "FILE_TOO_LARGE"})
    return data


_ERROR_RULES = (
    (("Missing required sheets", "does not exist", "KeyError"), "MISSING_SHEET", "A required sheet is missing in '{f}'."),
    (("sheet missing required columns",), "MISSING_COLUMNS", "A required column is missing in '{f}'."),
    (("sheet is empty", "Empty DataFrame"), "EMPTY_SHEET", "A required sheet is empty in '{f}'."),
    (("No valid questions found", "No valid options found"), "INVALID_DATA_FORMAT", "No valid questions or options were found."),
    (("Failed to read Excel file", "Excel file format cannot be determined"), "CORRUPTED_FILE", "Unable to read '{f}'. The file may be corrupted or not a valid Excel file."),
    (("invalid literal for int()", "could not convert"), "INVALID_DATA_TYPE", "A column contains a value of the wrong type."),
    (("cannot be determined", "must specify an engine"), "INVALID_FILE_FORMAT", "'{f}' does not appear to be a valid Excel file."),
)


def _parse_error_detail(msg: str, filename: str) -> dict:
    for needles, code, tmpl in _ERROR_RULES:
        if any(n in msg for n in needles):
            return {"error": "Parsing failed", "error_type": code, "message": tmpl.format(f=filename), "file_name": filename}
    return {"error": "Parsing failed", "error_type": "PARSING_ERROR", "message": f"Failed to parse Excel file '{filename}'.", "file_name": filename}


@app.on_event("startup")
async def _startup() -> None:
    async def _connect() -> None:
        try:
            await connect_to_mongo()
            log_metric("cold_startup_time", time.strftime("%Y-%m-%d %H:%M:%S"))
            forms = await db_service.get_all_forms()
            for f in forms[:8]:
                fid = f.get("id")
                if fid:
                    prev = await db_service.get_form_preview(fid, 0, 100)
                    if prev:
                        _preview_cache_put((fid, 0, 100), orjson.dumps(prev))
        except Exception:
            logger.error("MongoDB connection failed at startup")

    asyncio.create_task(_connect())


@app.on_event("shutdown")
async def _shutdown() -> None:
    await close_mongo_connection()


@app.post("/api/validate", response_model=FormValidation)
@limiter.limit("60/minute")
async def validate_file(request: Request, file: UploadFile = File(...)):
    if not file.filename or not file.filename.endswith((".xls", ".xlsx")):
        return _json({"valid": False, "message": "Invalid file format. Only .xls/.xlsx files are allowed.", "sheets": [], "form_metadata": {}, "questions_count": 0, "options_count": 0, "errors": None, "warnings": None})
    data = await _read_upload(file, file.filename)
    return _json(XLSFormParser().validate_bytes(data))


@app.post("/api/forms/parse")
@limiter.limit("60/minute")
async def parse_file(request: Request):
    field = (await request.form()).get("file")
    upload: Optional[UploadFile] = field if isinstance(field, (UploadFile, StarletteUploadFile)) else None
    filename = upload.filename if upload else (field if isinstance(field, str) else None)
    if not filename:
        raise HTTPException(400, {"error": "Missing file", "message": "No file was uploaded.", "error_type": "MISSING_FILE"})
    if not filename.endswith((".xls", ".xlsx")):
        ext = filename.rsplit(".", 1)[-1] if "." in filename else "unknown"
        raise HTTPException(400, {"error": "Invalid file format", "message": f"Only Excel files (.xls, .xlsx) are supported. Received: '.{ext}'", "error_type": "INVALID_FILE_FORMAT"})
    if not upload:
        raise HTTPException(400, {"error": "Missing file", "message": "No file content was uploaded.", "error_type": "MISSING_FILE"})
    data = await _read_upload(upload, filename)
    try:
        res = XLSFormParser().parse_bytes_only(data, filename=filename, as_json_bytes=True)
        if isinstance(res, bytes):
            return Response(content=res, media_type="application/json")
        if isinstance(res, dict) and res.get("valid") is False:
            raise HTTPException(400, {"error": "Validation failed", "message": res.get("message", "File validation failed"), "error_type": "VALIDATION_ERROR", "file_name": res.get("file_name", filename), "errors": res.get("errors", []), "warnings": res.get("warnings", [])})
        return _json(res)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error parsing %s: %s", filename, e)
        raise HTTPException(400, _parse_error_detail(str(e), filename))


@app.post("/api/upload")
@limiter.limit("30/minute")
async def upload_files(request: Request, files: List[UploadFile] = File(...)):
    parser = XLSFormParser()

    async def _one(f: UploadFile):
        try:
            return await parser.parse_bytes(await _read_upload(f, f.filename or ""), filename=f.filename)
        except HTTPException as exc:
            return {"error": exc.detail, "filename": f.filename, "error_type": "FILE_ERROR"}
        except Exception as e:
            logger.error("Error processing %s: %s", f.filename, e)
            if hasattr(e, "validation_errors"):
                return {"error": "Validation failed", "message": "File failed validation.", "error_type": "VALIDATION_ERROR", "filename": f.filename, "errors": e.validation_errors, "warnings": getattr(e, "validation_warnings", [])}
            return {"error": "Processing failed", "filename": f.filename, "error_type": "PROCESSING_ERROR"}

    t0 = time.time()
    results = await asyncio.gather(*(_one(f) for f in files))
    log_metric("all_forms_batch_process_time", time.time() - t0)
    return _json(results)


@app.get("/api/forms")
@limiter.limit("120/minute")
async def get_all_forms(request: Request):
    forms = await db_service.get_all_forms()
    return _json({"forms": forms, "count": len(forms)})


@app.get("/api/forms/{form_id}/preview")
@limiter.limit("300/minute")
async def get_form_preview(
    request: Request,
    form_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    key = (form_id, offset, limit)
    cached = _preview_cache_get(key)
    if cached is not None:
        return Response(content=cached, media_type="application/json")
    preview = await db_service.get_form_preview(form_id, offset=offset, limit=limit)
    if not preview:
        raise HTTPException(404, "Form not found")
    raw = orjson.dumps(preview)
    _preview_cache_put(key, raw)
    return Response(content=raw, media_type="application/json")


@app.get("/api/forms/{form_id}")
@limiter.limit("120/minute")
async def get_form_by_id(request: Request, form_id: str):
    form, questions, options = await asyncio.gather(
        db_service.get_form_by_id(form_id),
        db_service.get_questions_by_form_id(form_id),
        db_service.get_options_by_form_id(form_id),
    )
    if not form:
        raise HTTPException(404, "Form not found")
    return Response(content=XLSFormParser().convert_db_to_temp_data_json_bytes(form, questions, options), media_type="application/json")


@app.put("/api/forms/{form_id}/update")
@limiter.limit("30/minute")
async def update_form(request: Request, form_id: str, file: UploadFile = File(...)):
    if not file.filename or not file.filename.endswith((".xls", ".xlsx")):
        raise HTTPException(400, "Invalid file format. Only .xls/.xlsx files are allowed.")
    data = await _read_upload(file, file.filename)
    try:
        err, extracted = XLSFormParser().extract_for_update(data)
    except Exception as e:
        logger.error("Error reading update file %s: %s", form_id, e)
        raise HTTPException(400, {"error": "Validation failed", "message": "Could not read or process the file.", "error_type": "VALIDATION_ERROR"})
    if err or extracted is None:
        raise HTTPException(400, {"error": "Validation failed", "error_type": "VALIDATION_ERROR", **(err or {})})

    meta, q_docs, o_docs = extracted
    _preview_cache_evict(form_id)
    if hasattr(db_service, "update_form_and_return"):
        payload = await db_service.update_form_and_return(form_id, meta, q_docs, o_docs)
        if payload is None:
            raise HTTPException(500, "Failed to update form.")
        return _json(payload)
    if not await db_service.update_form(form_id, meta, q_docs, o_docs):
        raise HTTPException(500, "Failed to update form.")
    form, questions, options = await asyncio.gather(
        db_service.get_form_by_id(form_id),
        db_service.get_questions_by_form_id(form_id),
        db_service.get_options_by_form_id(form_id),
    )
    return _json({"form": form, "questions": questions, "options": options, "questions_count": len(questions), "options_count": len(options)})


@app.delete("/api/forms/{form_id}")
@limiter.limit("30/minute")
async def delete_form(request: Request, form_id: str):
    t0 = time.time()
    deleted = (await db_service.delete_form_with_counts(form_id))[0] if hasattr(db_service, "delete_form_with_counts") else await db_service.delete_form(form_id)
    _preview_cache_evict(form_id)
    log_metric("delete_form_time", time.time() - t0)
    if not deleted:
        raise HTTPException(404, "Form not found")
    return _json({"message": "Form deleted successfully"})


@app.delete("/api/forms")
@limiter.limit("10/minute")
async def delete_all_forms(request: Request):
    t0 = time.time()
    if not await db_service.delete_all_forms():
        raise HTTPException(500, "Failed to delete all forms.")
    _preview_cache_evict()
    log_metric("delete_all_forms_time", time.time() - t0)
    return _json({"message": "All forms deleted successfully"})


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
