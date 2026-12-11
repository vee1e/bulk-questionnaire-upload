"""Single-pass XLSForm validator, parser, and zero-dict tempData.json emitter."""

import asyncio
import logging
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import orjson
from fastapi import UploadFile
from services.database_service import DatabaseService
from services.excel_reader import Sheet, is_na, parse_iso_datetime, read_excel_sheets

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from utils import log_metric

logger = logging.getLogger(__name__)

REQUIRED_SHEETS = (
    ("Forms", ["Language", "Title"]),
    ("Questions Info", ["Order", "Title", "View Sequence", "Input Type"]),
    ("Answer Options", ["Order", "Id", "Label"]),
)
SUPPORTED_TYPES = {1: "text", 2: "select_one", 3: "select_multiple", 4: "integer", 5: "decimal", 6: "date", 7: "time", 8: "datetime", 9: "note", 10: "calculate"}
_TYPE_KEYS = list(SUPPORTED_TYPES)
VALID_LANGUAGES = ["en", "fr", "es", "de", "it", "pt", "ar", "zh", "ja", "ko", "hi", "ru"]
_LANG_SET, _LANG_STR = frozenset(VALID_LANGUAGES), ", ".join(VALID_LANGUAGES)
_TRUE, _FALSE = frozenset(("true", "1", "yes", "y")), frozenset(("false", "0", "no", "n"))

_INT_COLS = (("Project Order", "projectOrder"), ("Village Order", "villageOrder"), ("Block Order", "blockOrder"), ("District Order", "districtOrder"), ("Gram Panchayat Order", "gramPanchayatOrder"), ("Hamlet Order", "hamletOrder"))
_BOOL_COLS = (
    ("Has Census", "hasCensus"), ("Is Active", "isActive"), ("Is Bulk Upload Draft", "isBulkUploadDraft"), ("Is Bulk Upload Response", "isBulkUploadResponse"),
    ("Is Custom Label", "isCustomLabel"), ("Is Dashboard Disable", "isDashboardDisable"), ("Is Draft Disable", "isDraftDisable"), ("Is Dynamic Card", "isDynamicCard"),
    ("Is Livelihood", "isLivelihood"), ("Is Master", "isMaster"), ("Is Media", "isMedia"), ("Is Online", "isOnline"), ("Is Resource Repository", "isResourceRepository"),
    ("Is View Only", "isViewOnly"), ("Is Visible To All", "isVisibleToAll"), ("Is Preview Enabled", "isPreviewEnabled"), ("Hide All Label", "hideAllLabel"),
    ("Allow Preview Download", "allowPreviewDownload"), ("Parallel Import Call", "parallelImportCall"), ("Error Management Status", "errorManagementStatus"),
    ("Data Migrated", "dataMigrated"), ("Enable Asr", "enableAsr"), ("Enable Tts", "enableTts"), ("Is Auto Calculate", "isAutoCalculate"),
    ("Is Reference Data", "isReferenceData"), ("Is Reset For Review Edit", "isResetForReviewEdit"), ("Offline Review Edit", "offlineReviewEdit"),
)
_REF_COLS = (("Main Form Id", "mainFormId"), ("Filter Form Id", "filterFormId"), ("Copied Form Id", "copiedFormId"))
_FORM_DEFAULTS: Dict[str, Any] = {
    "title": "Untitled Form", "language": "en", "version": "1",
    "projectOrder": 0, "villageOrder": 5, "blockOrder": 3, "districtOrder": 2, "gramPanchayatOrder": 4, "hamletOrder": 0,
    "hasCensus": False, "isActive": True, "isBulkUploadDraft": False, "isBulkUploadResponse": True, "isCustomLabel": True,
    "isDashboardDisable": False, "isDraftDisable": False, "isDynamicCard": False, "isLivelihood": True, "isMaster": False,
    "isMedia": False, "isOnline": False, "isResourceRepository": False, "isViewOnly": False, "isVisibleToAll": False,
    "isPreviewEnabled": True, "hideAllLabel": False, "allowPreviewDownload": False, "parallelImportCall": True,
    "errorManagementStatus": True, "dataMigrated": False, "enableAsr": False, "enableTts": False, "isAutoCalculate": False,
    "isReferenceData": False, "isResetForReviewEdit": False, "offlineReviewEdit": False,
    "mainFormId": None, "filterFormId": None, "copiedFormId": 125, "filterDataBy": ["GEOGRAPHY"], "tags": [],
}

_RESP_TMPL = b'{"order":"%b","input_type":"%b","answer":%b,"intialAnswer":%b,"history":[],"nestedAnswer":[],"_id":"ObjectId(\\"%b%06x\\")"}'
_FORM_TMPL = b'{"order":"%b","label":"%b","title":%b,"shortKey":"question_%b","information":"","viewSequence":"%b","input_type":"%b","validation":[{"_id":"1","error_msg":"","condition":null}],"answer_option":%b,"restrictions":[],"child":[],"parent":[],"hint":"","error_msg":"","resource_urls":[],"editable":false,"weightage":[],"_id":"ObjectId(\\"%b%06x\\")"}'
_SYNC_TMPL = b'{"order":"%b","key":"order%b","clear":false,"edit":true,"setDefault":null,"_id":"ObjectId(\\"%b%06x\\")"}'
_ANS_TMPL = b'[{"value":%b,"label":%b,"_id":"ObjectId(\\"%b%06x\\")"}]'
_OPT_TMPL = b'{"_id":%b,"name":%b,"shortKey":"","visibility":null,"did":[],"viewSequence":%b,"coordinates":[]}'


def _issue(kind: str, msg: str, loc: str, row: Optional[int] = None, col: Optional[str] = None) -> Dict[str, Any]:
    return {"type": kind, "message": msg, "location": loc, "row": row, "column": col}


def _parse_int(v: Any) -> Tuple[int, bool]:
    if type(v) is int:
        return v, True
    try:
        return int(v), True
    except (ValueError, TypeError):
        return 0, False


def _validate_and_extract(df_dict: Dict[str, Sheet], *, extract: bool) -> Dict[str, Any]:
    sheets_val, errors, warnings, form_meta, sheet_ok = [], [], [], {}, {}
    for name, req_cols in REQUIRED_SHEETS:
        sheet = df_dict.get(name)
        if sheet is None:
            sheets_val.append({"name": name, "exists": False, "columns": [], "required_columns": req_cols, "missing_columns": list(req_cols), "row_count": 0})
            errors.append(_issue("missing_sheet", f'Required sheet "{name}" is missing', "File structure"))
            sheet_ok[name] = False
        else:
            missing = [c for c in req_cols if c not in sheet._col_index]
            sheets_val.append({"name": name, "exists": True, "columns": list(sheet.columns), "required_columns": req_cols, "missing_columns": missing, "row_count": len(sheet._raw_rows)})
            for c in missing:
                errors.append(_issue("missing_column", f'Required column "{c}" is missing', f"{name} sheet", col=c))
            sheet_ok[name] = not missing

    if sheet_ok["Forms"]:
        forms = df_dict["Forms"]
        if not forms._raw_rows:
            errors.append(_issue("missing_data", "Forms sheet is empty", "Forms sheet"))
        else:
            row0, ci = forms._raw_rows[0], forms._col_index
            rl, rt = row0[ci["Language"]], row0[ci["Title"]]
            lang, title = str(rl).strip().lower(), str(rt).strip()
            if is_na(rl) or not lang:
                errors.append(_issue("missing_value", "Language field is required", "Forms sheet", 1, "Language"))
            elif lang not in _LANG_SET:
                warnings.append(_issue("invalid_language", f'Language "{lang}" is not in the standard ISO 639-1 list. Supported: {_LANG_STR}', "Forms sheet", 1, "Language"))
            form_meta["language"] = lang
            if is_na(rt) or not title or title == "nan":
                errors.append(_issue("missing_value", "Title field is required", "Forms sheet", 1, "Title"))
            elif len(title) > 255:
                errors.append(_issue("invalid_value", "Title must be 255 characters or less", "Forms sheet", 1, "Title"))
            else:
                form_meta["title"] = title
            if len(forms._raw_rows) > 1:
                warnings.append(_issue("extra_data", f"Forms sheet contains {len(forms._raw_rows)} rows, but only the first row is used", "Forms sheet"))

    q_orders: Set[int] = set()
    choice_orders: Set[int] = set()
    extracted_q: List[Tuple[int, str, str, int, str, int, str]] = []
    q_count = 0
    if sheet_ok["Questions Info"]:
        qs = df_dict["Questions Info"]
        q_count = len(qs._raw_rows)
        if not q_count:
            errors.append(_issue("missing_data", "Questions Info sheet is empty", "Questions Info sheet"))
        else:
            ci = qs._col_index
            io_, it_, is_, itp_ = ci["Order"], ci["Title"], ci["View Sequence"], ci["Input Type"]
            seen_o: Set[int] = set()
            seen_s: Set[int] = set()
            _type, _int, _str, _len = type, int, str, len
            ext_app, qo_add, co_add, so_add, ss_add = extracted_q.append, q_orders.add, choice_orders.add, seen_o.add, seen_s.add
            rn = 1
            for row in qs._raw_rows:
                rn += 1
                ok = True
                ro = row[io_]
                if _type(ro) is _int:
                    o_int, o_ok = ro, True
                else:
                    o_int, o_ok = _parse_int(ro)
                    if not o_ok:
                        errors.append(_issue("invalid_type", "Order must be a valid integer", "Questions Info sheet", rn, "Order"))
                        ok = False
                if o_ok:
                    if o_int <= 0:
                        errors.append(_issue("invalid_value", "Order must be a positive integer", "Questions Info sheet", rn, "Order"))
                        ok = False
                    elif o_int in seen_o:
                        errors.append(_issue("duplicate_value", f"Duplicate Order value: {o_int}", "Questions Info sheet", rn, "Order"))
                        ok = False
                    else:
                        so_add(o_int)

                rt = row[it_]
                if rt is None:
                    t_str = ""
                    errors.append(_issue("missing_value", "Title field is required", "Questions Info sheet", rn, "Title"))
                    ok = False
                else:
                    t_str = rt if _type(rt) is _str else _str(rt)
                    ts = t_str if (t_str and t_str[0] > " " and t_str[-1] > " ") else t_str.strip()
                    if not ts or ts == "nan":
                        errors.append(_issue("missing_value", "Title field is required", "Questions Info sheet", rn, "Title"))
                        ok = False
                    elif _len(ts) > 1000:
                        warnings.append(_issue("long_value", "Title is very long (>1000 characters), consider shortening", "Questions Info sheet", rn, "Title"))

                rs = row[is_]
                s_int, s_ok = (rs, True) if _type(rs) is _int else _parse_int(rs)
                if not s_ok:
                    errors.append(_issue("invalid_type", "View Sequence must be a valid integer", "Questions Info sheet", rn, "View Sequence"))
                    ok = False
                elif s_int <= 0:
                    errors.append(_issue("invalid_value", "View Sequence must be a positive integer", "Questions Info sheet", rn, "View Sequence"))
                    ok = False
                elif s_int in seen_s:
                    warnings.append(_issue("duplicate_value", f"Duplicate View Sequence value: {s_int}", "Questions Info sheet", rn, "View Sequence"))
                else:
                    ss_add(s_int)

                rtp = row[itp_]
                tp_int, tp_ok = (rtp, True) if _type(rtp) is _int else _parse_int(rtp)
                if not tp_ok:
                    errors.append(_issue("invalid_type", "Input Type must be a valid integer", "Questions Info sheet", rn, "Input Type"))
                    ok = False
                else:
                    if tp_int not in SUPPORTED_TYPES:
                        errors.append(_issue("unsupported_question_type", f"Unsupported Input Type: {tp_int}. Supported types: {_TYPE_KEYS}", "Questions Info sheet", rn, "Input Type"))
                        ok = False
                    if o_ok:
                        qo_add(o_int)
                        if tp_int == 2 or tp_int == 3:
                            co_add(o_int)

                if extract and ok and not errors:
                    ext_app((o_int, _str(o_int), t_str, s_int, _str(s_int), tp_int, _str(tp_int)))

    o_orders: Set[int] = set()
    extracted_o: List[Tuple[int, int, str]] = []
    options_by_order: Dict[int, List[Tuple[str, str]]] = {}
    o_count = 0
    if sheet_ok["Answer Options"]:
        os_ = df_dict["Answer Options"]
        o_count = len(os_._raw_rows)
        if not o_count:
            warnings.append(_issue("missing_data", "Answer Options sheet is empty - no multiple choice questions available", "Answer Options sheet"))
        else:
            ci = os_._col_index
            io_, ii_, il_ = ci["Order"], ci["Id"], ci["Label"]
            seen_c: Set[int] = set()
            sc_add, oo_add, eo_app, grp_get = seen_c.add, o_orders.add, extracted_o.append, options_by_order.get
            _type, _int, _str, _len = type, int, str, len
            rn = 1
            for row in os_._raw_rows:
                rn += 1
                ro = row[io_]
                o_int, o_ok = (ro, True) if _type(ro) is _int else _parse_int(ro)
                if not o_ok:
                    errors.append(_issue("invalid_type", "Order must be a valid integer", "Answer Options sheet", rn, "Order"))
                    continue
                oo_add(o_int)
                ok = o_int > 0
                if not ok:
                    errors.append(_issue("invalid_value", "Order must be a positive integer", "Answer Options sheet", rn, "Order"))

                ri = row[ii_]
                id_int, id_ok = (ri, True) if _type(ri) is _int else _parse_int(ri)
                if not id_ok:
                    errors.append(_issue("invalid_type", "Id must be a valid integer", "Answer Options sheet", rn, "Id"))
                    ok = False
                else:
                    if id_int <= 0:
                        errors.append(_issue("invalid_value", "Id must be a positive integer", "Answer Options sheet", rn, "Id"))
                        ok = False
                    combo = (o_int << 32) | (id_int & 0xFFFFFFFF)
                    if combo in seen_c:
                        errors.append(_issue("duplicate_value", f"Duplicate Order+Id combination: ({o_int}, {id_int})", "Answer Options sheet", rn, "Order+Id"))
                        ok = False
                    else:
                        sc_add(combo)

                rl = row[il_]
                if rl is None:
                    l_str = ""
                    errors.append(_issue("missing_value", "Label field is required", "Answer Options sheet", rn, "Label"))
                    ok = False
                else:
                    l_str = rl if _type(rl) is _str else _str(rl)
                    ls = l_str if (l_str and l_str[0] > " " and l_str[-1] > " ") else l_str.strip()
                    if not ls or ls == "nan":
                        errors.append(_issue("missing_value", "Label field is required", "Answer Options sheet", rn, "Label"))
                        ok = False
                    elif _len(ls) > 500:
                        warnings.append(_issue("long_value", "Label is very long (>500 characters), consider shortening", "Answer Options sheet", rn, "Label"))

                if extract and ok and not errors:
                    eo_app((o_int, id_int, l_str))
                    pair = (_str(id_int), l_str)
                    b = grp_get(o_int)
                    if b is None:
                        options_by_order[o_int] = [pair]
                    else:
                        b.append(pair)

    if sheet_ok["Questions Info"] and sheet_ok["Answer Options"]:
        for o in choice_orders - o_orders:
            errors.append(_issue("missing_reference", f"Question with Order {o} is a choice question but has no corresponding options", "Cross-reference validation"))
        for o in o_orders - q_orders:
            errors.append(_issue("orphaned_reference", f"Options exist for Order {o} but no corresponding question found", "Cross-reference validation"))

    return {
        "valid": not errors and all(sheet_ok.values()), "sheets": sheets_val, "form_metadata": form_meta,
        "questions_count": q_count, "options_count": o_count, "errors": errors, "warnings": warnings,
        "extracted_q": extracted_q, "extracted_o": extracted_o, "options_by_order": options_by_order,
    }


def _extract_config(forms_df: Optional[Sheet] = None, db_form: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = {**_FORM_DEFAULTS, "filterDataBy": ["GEOGRAPHY"], "tags": []}
    if db_form is not None:
        return {**cfg, "title": db_form.get("title", "Untitled Form"), "language": db_form.get("language", "en"), "version": str(db_form.get("version", "1"))}
    if forms_df is None or not forms_df._raw_rows:
        return cfg
    row0, ci = forms_df._raw_rows[0], forms_df._col_index
    for col, key, low in (("Title", "title", False), ("Language", "language", True), ("Version", "version", False)):
        if (i := ci.get(col)) is not None and not is_na(row0[i]):
            v = str(row0[i]).strip()
            cfg[key] = v.lower() if low else v
    for col, key in _INT_COLS:
        if (i := ci.get(col)) is not None and not is_na(row0[i]):
            v, ok = _parse_int(row0[i])
            if ok:
                cfg[key] = v
    for col, key in _BOOL_COLS:
        if (i := ci.get(col)) is not None and not is_na(row0[i]):
            s = str(row0[i]).strip().lower()
            if s in _TRUE:
                cfg[key] = True
            elif s in _FALSE:
                cfg[key] = False
    for col, key in _REF_COLS:
        if (i := ci.get(col)) is not None and not is_na(row0[i]) and (s := str(row0[i]).strip()):
            cfg[key] = int(row0[i]) if s.isdigit() else s
    for col, key, up in (("Filter Data By", "filterDataBy", True), ("Tags", "tags", False)):
        if (i := ci.get(col)) is not None and not is_na(row0[i]) and (s := str(row0[i]).strip()):
            cfg[key] = [x.strip().upper() if up else x.strip() for x in s.split(",")]
    return cfg


def _emit_temp_data_json(
    cfg: Dict[str, Any], q_rows: List[Tuple[Any, str, str, str, str]], options_by_order: Dict[Any, List[Tuple[str, str]]],
    *, unique_prefix: str, form_id_override: Optional[str] = None, created_at_override: Optional[str] = None,
) -> bytes:
    now_dt = datetime.now(timezone.utc)
    now, oid_prefix = now_dt.isoformat(), os.urandom(9).hex()
    pfx, _dumps, opt_get = oid_prefix.encode(), orjson.dumps, options_by_order.get
    resp_parts, form_parts, sync_parts = [], [], []
    r_app, f_app, s_app = resp_parts.append, form_parts.append, sync_parts.append
    r_tmpl, f_tmpl, s_tmpl, a_tmpl, o_tmpl = _RESP_TMPL, _FORM_TMPL, _SYNC_TMPL, _ANS_TMPL, _OPT_TMPL
    seq = 0

    for order_key, order_s, title_s, vseq_s, itype_s in q_rows:
        ob, ib, vb, tb = order_s.encode(), itype_s.encode(), vseq_s.encode(), _dumps(title_s)
        matching = opt_get(order_key)
        if matching:
            fid_b, flbl_b = _dumps(matching[0][0]), _dumps(matching[0][1])
            ans_b = a_tmpl % (fid_b, flbl_b, pfx, seq)
            init_b = a_tmpl % (fid_b, flbl_b, pfx, seq + 1)
            seq += 2
            opts_b = b"[" + b",".join(o_tmpl % ((oib := _dumps(os_)), _dumps(ls_), oib) for os_, ls_ in matching) + b"]"
        else:
            ans_b = init_b = opts_b = b"[]"
        r_app(r_tmpl % (ob, ib, ans_b, init_b, pfx, seq))
        f_app(f_tmpl % (ob, ob, tb, ob, vb, ib, opts_b, pfx, seq + 1))
        s_app(s_tmpl % (ob, ob, pfx, seq + 2))
        seq += 3

    def _oid(k: int) -> str:
        return f'ObjectId("{oid_prefix}{(seq + k):06x}")'

    created = created_at_override or now
    shell = [{
        "_id": _oid(0), "formUiniqueId": f'ObjectId("{form_id_override}")' if form_id_override else _oid(11),
        "formId": 848, "parentResponseId": None, "groupResponseId": None, "transactionId": str(uuid.uuid4()), "forParentValue": None,
        "uniqueId": f"{unique_prefix}_{int(now_dt.timestamp())}",
        "userId": _oid(1), "partner": _oid(2), "project": _oid(3), "loginId": _oid(4), "hamlet": None,
        "village": _oid(5), "gramPanchayat": _oid(6), "block": _oid(7), "district": _oid(8), "state": _oid(9),
        "location": {"lat": "0.0", "lng": "0.0", "accuracy": "0.0"}, "backgroundVoice": None,
        "question": "__R__", "responseUpdateHistory": [], "appVersion": "2.5.3", "responseIds": [],
        "mobileCreatedAt": f'ISODate("{created}")', "createdAt": f'ISODate("{created}")', "updatedAt": f'ISODate("{now}")',
        "keyInfoOrders": [q[1] for q in q_rows[:7]],
        "language": [{"lng": cfg["language"], "title": cfg["title"], "buttons": [], "question": "__F__"}],
        "syncStatus": {"groupBy": "5", "filterBy": cfg["filterDataBy"], "conditions": [], "questions": "__S__", "_id": _oid(10)},
        "hooks": [], "googleSheet": {}, "actions": [], "projects": [], "maskingConfig": [], "encryptedQuestions": [], "searchOrders": [], "metaDataConfig": [],
        **{k: cfg[k] for k in _FORM_DEFAULTS if k not in ("title", "language")},
    }]
    return _dumps(shell).replace(b'"__R__"', b"[" + b",".join(resp_parts) + b"]", 1).replace(b'"__F__"', b"[" + b",".join(form_parts) + b"]", 1).replace(b'"__S__"', b"[" + b",".join(sync_parts) + b"]", 1)


class XLSFormParser:
    REQUIRED_SHEETS = [s for s, _ in REQUIRED_SHEETS]
    SUPPORTED_QUESTION_TYPES = SUPPORTED_TYPES
    VALID_LANGUAGES = VALID_LANGUAGES

    def __init__(self) -> None:
        self.db_service = DatabaseService()

    def validate_sheets(self, df_dict: Dict[str, Sheet]) -> Dict[str, Any]:
        t0 = time.time()
        res = _validate_and_extract(df_dict, extract=False)
        log_metric("validation_time_per_form", time.time() - t0)
        return {
            "valid": res["valid"],
            "message": "File format is valid." if res["valid"] else f"Found {len(res['errors'])} error(s) and {len(res['warnings'])} warning(s).",
            "sheets": res["sheets"], "form_metadata": res["form_metadata"],
            "questions_count": res["questions_count"], "options_count": res["options_count"],
            "errors": res["errors"], "warnings": res["warnings"],
        }

    def validate_bytes(self, data: bytes) -> Dict[str, Any]:
        try:
            return self.validate_sheets(read_excel_sheets(data))
        except Exception as e:
            logger.error("Error validating file: %s", e)
            return {
                "valid": False, "message": "Could not read or process the file.",
                "sheets": [], "form_metadata": {}, "questions_count": 0, "options_count": 0,
                "errors": [_issue("file_error", "Unable to read file. It may be corrupted or not a valid Excel file.", "file")], "warnings": [],
            }

    async def validate_file(self, file: UploadFile) -> Dict[str, Any]:
        try:
            return self.validate_bytes(await file.read())
        finally:
            await file.seek(0)

    def _parse_form_metadata(self, forms_df: Sheet) -> Dict[str, Any]:
        meta = {"language": "en", "title": "Untitled Form", "version": "1.0.0", "created_at": datetime.now().isoformat()}
        if forms_df._raw_rows:
            row0, ci = forms_df._raw_rows[0], forms_df._col_index
            for col, key in (("Language", "language"), ("Title", "title"), ("Version", "version")):
                if (i := ci.get(col)) is not None and not is_na(row0[i]):
                    meta[key] = str(row0[i]).strip()
            if (i := ci.get("Created At")) is not None and not is_na(row0[i]):
                try:
                    meta["created_at"] = parse_iso_datetime(row0[i])
                except Exception:
                    pass
        return meta

    def parse_bytes_only(self, data: bytes, filename: Optional[str] = None, *, as_json_bytes: bool = False) -> Union[bytes, List[Dict[str, Any]], Dict[str, Any]]:
        t0 = time.time()
        try:
            df_dict = read_excel_sheets(data)
        except Exception as e:
            msg = str(e)
            et, em = ("invalid_file_format", "File is not a valid Excel file. It may be a CSV file with .xlsx extension or corrupted.") if "Excel file format cannot be determined" in msg else ("file_read_error", f"Failed to read Excel file: {msg}")
            return {"valid": False, "message": "Validation failed with 1 error(s) and 0 warning(s).", "errors": [_issue(et, em, "File structure")], "warnings": [], "file_name": filename}
        res = _validate_and_extract(df_dict, extract=True)
        if res["errors"]:
            return {"valid": False, "message": f"Validation failed with {len(res['errors'])} error(s) and {len(res['warnings'])} warning(s).", "errors": res["errors"], "warnings": res["warnings"], "file_name": filename}
        if not res["extracted_q"]:
            raise Exception("No valid questions found in 'Questions Info' sheet.")
        q_rows = [(q[0], q[1], q[2], q[4], q[6]) for q in res["extracted_q"]]
        jb = _emit_temp_data_json(_extract_config(forms_df=df_dict["Forms"]), q_rows, res["options_by_order"], unique_prefix="generated_form")
        log_metric("parse_only_time", time.time() - t0)
        return jb if as_json_bytes else orjson.loads(jb)

    async def parse_bytes(self, data: bytes, filename: Optional[str] = None) -> Dict[str, Any]:
        t0 = time.time()
        df_dict = read_excel_sheets(data)
        res = _validate_and_extract(df_dict, extract=True)
        if res["errors"]:
            exc = Exception(f"Validation failed with {len(res['errors'])} error(s)")
            exc.validation_errors, exc.validation_warnings = res["errors"], res["warnings"]  # type: ignore[attr-defined]
            raise exc
        now = datetime.now().isoformat()
        meta = self._parse_form_metadata(df_dict["Forms"])
        q_docs = [{"order": q[0], "title": q[2], "view_sequence": q[3], "input_type": q[5], "created_at": now} for q in res["extracted_q"]]
        o_docs = [{"order": o[0], "option_id": o[1], "label": o[2], "created_at": now} for o in res["extracted_o"]]
        t_db = time.time()
        if hasattr(self.db_service, "save_form_bundle"):
            form_id, q_ids, o_ids = await self.db_service.save_form_bundle(meta, q_docs, o_docs)
            f_t = q_t = o_t = time.time() - t_db
        else:
            form_id = await self.db_service.save_form(meta)
            f_t = time.time() - t_db
            try:
                t_qo = time.time()
                q_ids, o_ids = await asyncio.gather(self.db_service.save_questions(q_docs, form_id), self.db_service.save_options(o_docs, form_id))
                q_t = o_t = time.time() - t_qo
            except Exception:
                await self.db_service.delete_form(form_id)
                raise
        obo = res["options_by_order"]
        groups = [{"name": "default", "label": {"default": "Default Group"}, "appearance": None, "relevant": None, "questions": [
            {"type": q[6].lower(), "name": q[1], "label": {"default": q[2]}, "required": False, "constraints": None,
             "choices": [{"name": oid, "label": {"default": lbl}} for oid, lbl in obo[q[0]]] if q[0] in obo else None,
             "appearance": None, "relevant": None, "calculation": None, "default": None, "hint": None}
            for q in res["extracted_q"]
        ]}]
        tot_t = time.time() - t0
        log_metric("total_form_upload_time", tot_t)
        return {"id": form_id, "title": {"default": meta["title"]}, "version": meta["version"], "groups": groups, "settings": None, "metadata": {
            "questions_count": len(q_docs), "options_count": len(o_docs), "saved_question_ids": q_ids, "saved_option_ids": o_ids,
            "form_process_time": f_t, "questions_process_time": q_t, "options_process_time": o_t, "total_form_upload_time": tot_t, "validation_warnings": res["warnings"],
        }}

    def extract_for_update(self, data: bytes) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]]]:
        df_dict = read_excel_sheets(data)
        res = _validate_and_extract(df_dict, extract=True)
        if not res["valid"]:
            return {"message": f"Found {len(res['errors'])} error(s) and {len(res['warnings'])} warning(s).", "errors": res["errors"], "warnings": res["warnings"]}, None
        now = datetime.now().isoformat()
        return None, (
            self._parse_form_metadata(df_dict["Forms"]),
            [{"order": q[0], "title": q[2], "view_sequence": q[3], "input_type": q[5], "created_at": now} for q in res["extracted_q"]],
            [{"order": o[0], "option_id": o[1], "label": o[2], "created_at": now} for o in res["extracted_o"]],
        )

    def convert_db_to_temp_data_json_bytes(self, form: Dict[str, Any], questions: List[Dict[str, Any]], options: List[Dict[str, Any]]) -> bytes:
        obo: Dict[Any, List[Tuple[str, str]]] = {}
        for o in options:
            obo.setdefault(o["order"], []).append((str(o["option_id"]), str(o["label"])))
        q_rows = [(q["order"], str(q["order"]), str(q["title"]), str(q.get("view_sequence", q["order"])), str(q["input_type"])) for q in questions]
        return _emit_temp_data_json(_extract_config(db_form=form), q_rows, obo, unique_prefix=f"db_form_{form.get('id', 'unknown')}", form_id_override=form.get("id"), created_at_override=form.get("created_at"))
