import logging
import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

import orjson
from services.excel_reader import Sheet, not_na

logger = logging.getLogger(__name__)

_ORDER_MAPPINGS = (
    ("Project Order", "projectOrder"),
    ("Village Order", "villageOrder"),
    ("Block Order", "blockOrder"),
    ("District Order", "districtOrder"),
    ("Gram Panchayat Order", "gramPanchayatOrder"),
    ("Hamlet Order", "hamletOrder"),
)

_BOOLEAN_MAPPINGS = (
    ("Has Census", "hasCensus"),
    ("Is Active", "isActive"),
    ("Is Bulk Upload Draft", "isBulkUploadDraft"),
    ("Is Bulk Upload Response", "isBulkUploadResponse"),
    ("Is Custom Label", "isCustomLabel"),
    ("Is Dashboard Disable", "isDashboardDisable"),
    ("Is Draft Disable", "isDraftDisable"),
    ("Is Dynamic Card", "isDynamicCard"),
    ("Is Livelihood", "isLivelihood"),
    ("Is Master", "isMaster"),
    ("Is Media", "isMedia"),
    ("Is Online", "isOnline"),
    ("Is Resource Repository", "isResourceRepository"),
    ("Is View Only", "isViewOnly"),
    ("Is Visible To All", "isVisibleToAll"),
    ("Is Preview Enabled", "isPreviewEnabled"),
    ("Hide All Label", "hideAllLabel"),
    ("Allow Preview Download", "allowPreviewDownload"),
    ("Parallel Import Call", "parallelImportCall"),
    ("Error Management Status", "errorManagementStatus"),
    ("Data Migrated", "dataMigrated"),
    ("Enable Asr", "enableAsr"),
    ("Enable Tts", "enableTts"),
    ("Is Auto Calculate", "isAutoCalculate"),
    ("Is Reference Data", "isReferenceData"),
    ("Is Reset For Review Edit", "isResetForReviewEdit"),
    ("Offline Review Edit", "offlineReviewEdit"),
)

_REFERENCE_MAPPINGS = (
    ("Main Form Id", "mainFormId"),
    ("Filter Form Id", "filterFormId"),
    ("Copied Form Id", "copiedFormId"),
)

_TRUE_STRS = frozenset(("true", "1", "yes", "y"))
_FALSE_STRS = frozenset(("false", "0", "no", "n"))
_EMPTY_TUPLE = ()
_DEFAULT_VALIDATION = ({"_id": "1", "error_msg": "", "condition": None},)
_SENTINEL_RESP = b'"__RESP_QUESTIONS__"'
_SENTINEL_FORM = b'"__FORM_QUESTIONS__"'
_SENTINEL_SYNC = b'"__SYNC_QUESTIONS__"'


class XLSFormTemplateBuilder:
    """JSON schema assembly for the tempData.json format."""

    def _generate_object_id(self) -> str:
        """Generate a mock ObjectId string for the tempData format."""
        return secrets.token_hex(12)

    def _extract_form_config(self, forms_df: Sheet) -> Dict[str, Any]:
        """Extract form configuration from Forms sheet with sensible defaults."""
        config: Dict[str, Any] = {
            "title": "Untitled Form", "language": "en", "version": "1",
            "projectOrder": 0, "villageOrder": 5, "blockOrder": 3, "districtOrder": 2,
            "gramPanchayatOrder": 4, "hamletOrder": 0,
            "hasCensus": False, "isActive": True, "isBulkUploadDraft": False,
            "isBulkUploadResponse": True, "isCustomLabel": True, "isDashboardDisable": False,
            "isDraftDisable": False, "isDynamicCard": False, "isLivelihood": True,
            "isMaster": False, "isMedia": False, "isOnline": False,
            "isResourceRepository": False, "isViewOnly": False, "isVisibleToAll": False,
            "isPreviewEnabled": True, "hideAllLabel": False, "allowPreviewDownload": False,
            "parallelImportCall": True, "errorManagementStatus": True, "dataMigrated": False,
            "enableAsr": False, "enableTts": False, "isAutoCalculate": False,
            "isReferenceData": False, "isResetForReviewEdit": False, "offlineReviewEdit": False,
            "mainFormId": None, "filterFormId": None, "copiedFormId": 125,
            "filterDataBy": ["GEOGRAPHY"], "tags": [],
        }
        if not forms_df._raw_rows:
            return config

        first_row = forms_df._raw_rows[0]
        col_idx = forms_df._col_index

        i = col_idx.get("Title")
        if i is not None and not_na(first_row[i]):
            config["title"] = str(first_row[i]).strip()
        i = col_idx.get("Language")
        if i is not None and not_na(first_row[i]):
            config["language"] = str(first_row[i]).strip().lower()
        i = col_idx.get("Version")
        if i is not None and not_na(first_row[i]):
            config["version"] = str(first_row[i]).strip()

        for excel_col, config_key in _ORDER_MAPPINGS:
            i = col_idx.get(excel_col)
            if i is not None and not_na(first_row[i]):
                try:
                    config[config_key] = int(first_row[i])
                except (ValueError, TypeError):
                    pass

        for excel_col, config_key in _BOOLEAN_MAPPINGS:
            i = col_idx.get(excel_col)
            if i is not None and not_na(first_row[i]):
                val = str(first_row[i]).strip().lower()
                if val in _TRUE_STRS:
                    config[config_key] = True
                elif val in _FALSE_STRS:
                    config[config_key] = False

        for excel_col, config_key in _REFERENCE_MAPPINGS:
            i = col_idx.get(excel_col)
            if i is not None and not_na(first_row[i]):
                try:
                    value = first_row[i]
                    sval = str(value).strip()
                    if sval:
                        config[config_key] = int(value) if sval.isdigit() else sval
                except (ValueError, TypeError):
                    pass

        i = col_idx.get("Filter Data By")
        if i is not None and not_na(first_row[i]):
            filter_by_str = str(first_row[i]).strip()
            if filter_by_str:
                config["filterDataBy"] = [item.strip().upper() for item in filter_by_str.split(",")]

        i = col_idx.get("Tags")
        if i is not None and not_na(first_row[i]):
            tags_str = str(first_row[i]).strip()
            if tags_str:
                config["tags"] = [item.strip() for item in tags_str.split(",")]

        return config

    def _extract_db_form_config(self, form: Dict[str, Any]) -> Dict[str, Any]:
        """Extract form configuration from database form data with sensible defaults."""
        return {
            "title": form.get("title", "Untitled Form"),
            "language": form.get("language", "en"),
            "version": str(form.get("version", "1")),
            "projectOrder": 0, "villageOrder": 5, "blockOrder": 3, "districtOrder": 2,
            "gramPanchayatOrder": 4, "hamletOrder": 0,
            "hasCensus": False, "isActive": True, "isBulkUploadDraft": False,
            "isBulkUploadResponse": True, "isCustomLabel": True, "isDashboardDisable": False,
            "isDraftDisable": False, "isDynamicCard": False, "isLivelihood": True,
            "isMaster": False, "isMedia": False, "isOnline": False,
            "isResourceRepository": False, "isViewOnly": False, "isVisibleToAll": False,
            "isPreviewEnabled": True, "hideAllLabel": False, "allowPreviewDownload": False,
            "parallelImportCall": True, "errorManagementStatus": True, "dataMigrated": False,
            "enableAsr": False, "enableTts": False, "isAutoCalculate": False,
            "isReferenceData": False, "isResetForReviewEdit": False, "offlineReviewEdit": False,
            "mainFormId": None, "filterFormId": None, "copiedFormId": 125,
            "filterDataBy": ["GEOGRAPHY"], "tags": [],
        }

    def _assemble_form_definition(
        self,
        config: Dict[str, Any],
        response_questions: Any,
        form_questions: Any,
        sync_questions: Any,
        key_info_orders: List[str],
        *,
        oid_prefix: str,
        oid_seq: int,
        now: str,
        unique_id: str,
        form_unique_id: str,
        mobile_created_at: str,
        created_at: str,
    ) -> List[Dict[str, Any]]:
        def _oid(offset: int) -> str:
            return f'ObjectId("{oid_prefix}{(oid_seq + offset):06x}")'

        form_definition = {
            "_id": _oid(0),
            "formUiniqueId": form_unique_id,
            "formId": 848,
            "parentResponseId": None, "groupResponseId": None,
            "transactionId": str(uuid.uuid4()), "forParentValue": None,
            "uniqueId": unique_id,
            "userId": _oid(1),
            "partner": _oid(2),
            "project": _oid(3),
            "loginId": _oid(4),
            "hamlet": None,
            "village": _oid(5),
            "gramPanchayat": _oid(6),
            "block": _oid(7),
            "district": _oid(8),
            "state": _oid(9),
            "location": {"lat": "0.0", "lng": "0.0", "accuracy": "0.0"},
            "backgroundVoice": None,
            "question": response_questions,
            "responseUpdateHistory": [], "appVersion": "2.5.3", "responseIds": [],
            "mobileCreatedAt": f'ISODate("{mobile_created_at}")',
            "createdAt": f'ISODate("{created_at}")',
            "updatedAt": f'ISODate("{now}")',
            "blockOrder": config["blockOrder"], "districtOrder": config["districtOrder"],
            "gramPanchayatOrder": config["gramPanchayatOrder"], "hamletOrder": config["hamletOrder"],
            "hasCensus": config["hasCensus"], "hooks": [], "isActive": config["isActive"],
            "isBulkUploadDraft": config["isBulkUploadDraft"], "isBulkUploadResponse": config["isBulkUploadResponse"],
            "isCustomLabel": config["isCustomLabel"], "isDashboardDisable": config["isDashboardDisable"],
            "isDraftDisable": config["isDraftDisable"], "isDynamicCard": config["isDynamicCard"],
            "isLivelihood": config["isLivelihood"], "isMaster": config["isMaster"],
            "isMedia": config["isMedia"], "isOnline": config["isOnline"],
            "isResourceRepository": config["isResourceRepository"], "isViewOnly": config["isViewOnly"],
            "isVisibleToAll": config["isVisibleToAll"],
            "keyInfoOrders": key_info_orders,
            "language": [{"lng": config["language"], "title": config["title"], "buttons": [], "question": form_questions}],
            "syncStatus": {"groupBy": "5", "filterBy": config["filterDataBy"], "conditions": [], "questions": sync_questions, "_id": _oid(10)},
            "version": config["version"], "villageOrder": config["villageOrder"],
            "googleSheet": {}, "actions": [], "isPreviewEnabled": config["isPreviewEnabled"],
            "projects": [], "hideAllLabel": config["hideAllLabel"],
            "mainFormId": config["mainFormId"], "projectOrder": config["projectOrder"],
            "filterDataBy": config["filterDataBy"], "filterFormId": config["filterFormId"],
            "maskingConfig": [], "encryptedQuestions": [],
            "allowPreviewDownload": config["allowPreviewDownload"],
            "parallelImportCall": config["parallelImportCall"],
            "errorManagementStatus": config["errorManagementStatus"],
            "searchOrders": [], "copiedFormId": config["copiedFormId"],
            "dataMigrated": config["dataMigrated"], "enableAsr": config["enableAsr"],
            "enableTts": config["enableTts"], "isAutoCalculate": config["isAutoCalculate"],
            "isReferenceData": config["isReferenceData"],
            "isResetForReviewEdit": config["isResetForReviewEdit"],
            "metaDataConfig": [], "offlineReviewEdit": config["offlineReviewEdit"],
            "tags": config["tags"],
        }
        return [form_definition]

    def _emit_question_arrays_json(
        self,
        questions_iter: Any,
        options_by_order: Dict[Any, List[Tuple[str, str]]],
        oid_prefix_b: bytes,
    ) -> Tuple[bytes, bytes, bytes, List[str], int]:
        """Serialize response/form/sync question arrays directly to UTF-8 JSON bytes
        without allocating per-question dicts or cyclic GC containers."""
        _dumps = orjson.dumps
        resp_parts: List[bytes] = []
        form_parts: List[bytes] = []
        sync_parts: List[bytes] = []
        key_info_orders: List[str] = []

        resp_append = resp_parts.append
        form_append = form_parts.append
        sync_append = sync_parts.append
        key_append = key_info_orders.append
        opt_get = options_by_order.get
        seq = 0

        for order_key, order_str, title_str, view_seq_str, input_type_str in questions_iter:
            if len(key_info_orders) < 7:
                key_append(order_str)

            order_b = _dumps(order_str)
            itype_b = _dumps(input_type_str)
            title_b = _dumps(title_str)
            vseq_b = _dumps(view_seq_str)
            short_key_b = _dumps(f"question_{order_str}")
            sync_key_b = _dumps(f"order{order_str}")

            matching = opt_get(order_key)
            if matching:
                first_id, first_lbl = matching[0]
                fid_b = _dumps(first_id)
                flbl_b = _dumps(first_lbl)
                oid_a = f"{seq:06x}".encode()
                oid_b = f"{seq + 1:06x}".encode()
                seq += 2
                ans_b = b'[{"value":' + fid_b + b',"label":' + flbl_b + b',"_id":"ObjectId(\\"' + oid_prefix_b + oid_a + b'\\")"}]'
                init_b = b'[{"value":' + fid_b + b',"label":' + flbl_b + b',"_id":"ObjectId(\\"' + oid_prefix_b + oid_b + b'\\")"}]'
                if len(matching) == 1:
                    opts_b = (
                        b'[{"_id":' + fid_b + b',"name":' + flbl_b
                        + b',"shortKey":"","visibility":null,"did":[],"viewSequence":' + fid_b
                        + b',"coordinates":[]}]'
                    )
                else:
                    op_list = []
                    for oid_s, lbl_s in matching:
                        oid_jb = _dumps(oid_s)
                        op_list.append(
                            b'{"_id":' + oid_jb + b',"name":' + _dumps(lbl_s)
                            + b',"shortKey":"","visibility":null,"did":[],"viewSequence":' + oid_jb
                            + b',"coordinates":[]}'
                        )
                    opts_b = b"[" + b",".join(op_list) + b"]"
            else:
                ans_b = b"[]"
                init_b = b"[]"
                opts_b = b"[]"

            oid_r = f"{seq:06x}".encode()
            oid_f = f"{seq + 1:06x}".encode()
            oid_s_b = f"{seq + 2:06x}".encode()
            seq += 3

            resp_append(
                b'{"order":' + order_b + b',"input_type":' + itype_b
                + b',"answer":' + ans_b + b',"intialAnswer":' + init_b
                + b',"history":[],"nestedAnswer":[],"_id":"ObjectId(\\"' + oid_prefix_b + oid_r + b'\\")"}'
            )

            form_append(
                b'{"order":' + order_b + b',"label":' + order_b + b',"title":' + title_b
                + b',"shortKey":' + short_key_b + b',"information":"","viewSequence":' + vseq_b
                + b',"input_type":' + itype_b
                + b',"validation":[{"_id":"1","error_msg":"","condition":null}],"answer_option":' + opts_b
                + b',"restrictions":[],"child":[],"parent":[],"hint":"","error_msg":"","resource_urls":[],'
                + b'"editable":false,"weightage":[],"_id":"ObjectId(\\"' + oid_prefix_b + oid_f + b'\\")"}'
            )

            sync_append(
                b'{"order":' + order_b + b',"key":' + sync_key_b
                + b',"clear":false,"edit":true,"setDefault":null,"_id":"ObjectId(\\"' + oid_prefix_b + oid_s_b + b'\\")"}'
            )

        return (
            b"[" + b",".join(resp_parts) + b"]",
            b"[" + b",".join(form_parts) + b"]",
            b"[" + b",".join(sync_parts) + b"]",
            key_info_orders,
            seq,
        )

    def build_temp_data_json_bytes_from_extracted(
        self,
        forms_df: Sheet,
        extracted_questions: List[Tuple[int, str, str, int, str, int, str]],
        options_by_order: Dict[int, List[Tuple[str, str]]],
    ) -> bytes:
        config = self._extract_form_config(forms_df)
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        oid_prefix = os.urandom(9).hex()

        q_iter = ((q[0], q[1], q[2], q[4], q[6]) for q in extracted_questions)
        resp_b, form_b, sync_b, key_info_orders, seq = self._emit_question_arrays_json(
            q_iter, options_by_order, oid_prefix.encode()
        )
        shell = self._assemble_form_definition(
            config,
            "__RESP_QUESTIONS__",
            "__FORM_QUESTIONS__",
            "__SYNC_QUESTIONS__",
            key_info_orders,
            oid_prefix=oid_prefix,
            oid_seq=seq,
            now=now,
            unique_id=f"generated_form_{int(now_dt.timestamp())}",
            form_unique_id=f'ObjectId("{oid_prefix}{(seq + 11):06x}")',
            mobile_created_at=now,
            created_at=now,
        )
        raw = orjson.dumps(shell)
        return (
            raw.replace(_SENTINEL_RESP, resp_b, 1)
            .replace(_SENTINEL_FORM, form_b, 1)
            .replace(_SENTINEL_SYNC, sync_b, 1)
        )

    def convert_db_to_temp_data_json_bytes(
        self,
        form: Dict[str, Any],
        questions: List[Dict[str, Any]],
        options: List[Dict[str, Any]],
    ) -> bytes:
        config = self._extract_db_form_config(form)
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        oid_prefix = os.urandom(9).hex()

        options_by_order: Dict[Any, List[Tuple[str, str]]] = {}
        for opt in options:
            key = opt["order"]
            pair = (str(opt["option_id"]), str(opt["label"]))
            bucket = options_by_order.get(key)
            if bucket is None:
                options_by_order[key] = [pair]
            else:
                bucket.append(pair)

        q_iter = (
            (
                q["order"],
                str(q["order"]),
                str(q["title"]),
                str(q.get("view_sequence", q["order"])),
                str(q["input_type"]),
            )
            for q in questions
        )
        resp_b, form_b, sync_b, key_info_orders, seq = self._emit_question_arrays_json(
            q_iter, options_by_order, oid_prefix.encode()
        )
        form_id_val = form.get("id") or f"{oid_prefix}{(seq + 11):06x}"
        created_at = form.get("created_at", now)
        shell = self._assemble_form_definition(
            config,
            "__RESP_QUESTIONS__",
            "__FORM_QUESTIONS__",
            "__SYNC_QUESTIONS__",
            key_info_orders,
            oid_prefix=oid_prefix,
            oid_seq=seq,
            now=now,
            unique_id=f"db_form_{form.get('id', 'unknown')}_{int(now_dt.timestamp())}",
            form_unique_id=f'ObjectId("{form_id_val}")',
            mobile_created_at=created_at,
            created_at=created_at,
        )
        raw = orjson.dumps(shell)
        return (
            raw.replace(_SENTINEL_RESP, resp_b, 1)
            .replace(_SENTINEL_FORM, form_b, 1)
            .replace(_SENTINEL_SYNC, sync_b, 1)
        )

    def _build_temp_data_from_extracted(
        self,
        forms_df: Sheet,
        extracted_questions: List[Tuple[int, str, str, int, str, int, str]],
        options_by_order: Dict[int, List[Tuple[str, str]]],
    ) -> List[Dict[str, Any]]:
        return orjson.loads(
            self.build_temp_data_json_bytes_from_extracted(
                forms_df, extracted_questions, options_by_order
            )
        )

    def _build_temp_data_format(self, forms_df: Sheet, questions_df: Sheet, options_df: Sheet) -> List[Dict[str, Any]]:
        q_col = questions_df._col_index
        i_qo = q_col["Order"]
        i_qt = q_col["Title"]
        i_qs = q_col.get("View Sequence")
        i_qi = q_col["Input Type"]
        extracted_questions: List[Tuple[int, str, str, int, str, int, str]] = []
        for row in questions_df._raw_rows:
            raw_o = row[i_qo]
            o_int = raw_o if type(raw_o) is int else int(raw_o)
            o_str = str(raw_o)
            raw_s = row[i_qs] if i_qs is not None else raw_o
            s_int = raw_s if type(raw_s) is int else int(raw_s)
            raw_i = row[i_qi]
            i_int = raw_i if type(raw_i) is int else int(raw_i)
            extracted_questions.append((o_int, o_str, str(row[i_qt]), s_int, str(raw_s), i_int, str(raw_i)))

        o_col = options_df._col_index
        options_by_order: Dict[int, List[Tuple[str, str]]] = {}
        if "Order" in o_col and "Id" in o_col and "Label" in o_col:
            i_oo = o_col["Order"]
            i_oi = o_col["Id"]
            i_ol = o_col["Label"]
            for row in options_df._raw_rows:
                raw_o = row[i_oo]
                if raw_o is None:
                    continue
                try:
                    key = raw_o if type(raw_o) is int else int(raw_o)
                except (ValueError, TypeError):
                    continue
                pair = (str(row[i_oi]), str(row[i_ol]))
                bucket = options_by_order.get(key)
                if bucket is None:
                    options_by_order[key] = [pair]
                else:
                    bucket.append(pair)

        return self._build_temp_data_from_extracted(forms_df, extracted_questions, options_by_order)

    def _convert_db_to_temp_data_format(
        self,
        form: Dict[str, Any],
        questions: List[Dict[str, Any]],
        options: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        return orjson.loads(self.convert_db_to_temp_data_json_bytes(form, questions, options))
