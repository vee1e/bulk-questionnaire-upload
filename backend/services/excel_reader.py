"""Fast Excel (.xlsx / .xls) reader backed by Rust python-calamine with openpyxl/xlrd fallback.

Preserves exact Sheet API compatibility while storing raw list rows and
integer column indices so hot paths avoid per-row dict allocation overhead.
"""

from __future__ import annotations

import io
import math
from datetime import date, datetime
from typing import Any, BinaryIO, Dict, Iterator, List, Optional, Tuple, Union

import openpyxl
import xlrd
from python_calamine import CalamineWorkbook


def is_na(value: Any) -> bool:
    """Return True for missing/NaN cell values (matching pandas.isna semantics)."""
    if value is None:
        return True
    if type(value) is float and math.isnan(value):
        return True
    return False


def not_na(value: Any) -> bool:
    return value is not None and not (type(value) is float and math.isnan(value))


def parse_iso_datetime(value: Any) -> str:
    """Best-effort conversion of an Excel date/string cell to ISO-8601."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day).isoformat()
    text = str(value).strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%Y/%m/%d",
    ):
        try:
            return datetime.strptime(text, fmt).isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unable to parse datetime: {value!r}")


def _normalize_cell(value: Any) -> Any:
    if value is None:
        return None
    t = type(value)
    if t is int:
        return value
    if t is str:
        return None if value == "" else value
    if t is float:
        if math.isnan(value):
            return None
        if value.is_integer():
            return int(value)
        return value
    return value


class _ILocIndexer:
    __slots__ = ("_sheet",)

    def __init__(self, sheet: "Sheet") -> None:
        self._sheet = sheet

    def __getitem__(self, index: int) -> Dict[str, Any]:
        return self._sheet.row_dict(index)


class Sheet:
    """Minimal tabular container with O(1) indexed raw rows and lazy dict views."""

    __slots__ = ("columns", "_col_index", "_raw_rows", "_dict_rows", "iloc")

    def __init__(
        self,
        columns: List[str],
        rows: List[Any],
        *,
        is_raw: bool = False,
    ) -> None:
        self.columns = columns
        self._col_index: Dict[str, int] = {c: i for i, c in enumerate(columns)}
        if is_raw:
            self._raw_rows: List[List[Any]] = rows
            self._dict_rows: Optional[List[Dict[str, Any]]] = None
        else:
            self._dict_rows = rows
            self._raw_rows = [[r.get(c) for c in columns] for r in rows]
        self.iloc = _ILocIndexer(self)

    @property
    def empty(self) -> bool:
        return len(self._raw_rows) == 0

    def __len__(self) -> int:
        return len(self._raw_rows)

    def row_dict(self, index: int) -> Dict[str, Any]:
        if self._dict_rows is not None:
            return self._dict_rows[index]
        return dict(zip(self.columns, self._raw_rows[index]))

    def _ensure_dict_rows(self) -> List[Dict[str, Any]]:
        if self._dict_rows is None:
            cols = self.columns
            self._dict_rows = [dict(zip(cols, r)) for r in self._raw_rows]
        return self._dict_rows

    def iterrows(self) -> Iterator[Tuple[int, Dict[str, Any]]]:
        return enumerate(self._ensure_dict_rows())

    def group_by_int(self, column: str) -> Dict[int, List[Dict[str, Any]]]:
        """Group rows by integer value of `column` in O(N)."""
        idx = self._col_index.get(column)
        if idx is None:
            return {}
        dict_rows = self._ensure_dict_rows()
        groups: Dict[int, List[Dict[str, Any]]] = {}
        for row, drow in zip(self._raw_rows, dict_rows):
            val = row[idx]
            if val is None:
                continue
            if type(val) is int:
                key = val
            else:
                try:
                    key = int(val)
                except (ValueError, TypeError):
                    continue
            bucket = groups.get(key)
            if bucket is None:
                groups[key] = [drow]
            else:
                bucket.append(drow)
        return groups


def _build_columns(header_row: List[Any]) -> List[str]:
    columns: List[str] = []
    seen: Dict[str, int] = {}
    for idx, cell in enumerate(header_row):
        if cell is None or (type(cell) is float and math.isnan(cell)):
            base = f"Unnamed: {idx}"
        else:
            s = str(cell)
            base = f"Unnamed: {idx}" if not s.strip() else s
        count = seen.get(base, 0)
        seen[base] = count + 1
        columns.append(base if count == 0 else f"{base}.{count}")
    return columns


def _build_sheet(raw_rows: List[List[Any]]) -> Sheet:
    if not raw_rows:
        return Sheet([], [], is_raw=True)

    columns = _build_columns(raw_rows[0])
    num_cols = len(columns)
    norm_rows: List[List[Any]] = []
    norm_append = norm_rows.append
    _isnan = math.isnan
    _type = type
    _int = int
    _str = str
    _float = float

    for raw in raw_rows[1:]:
        rlen = len(raw)
        if rlen < num_cols:
            raw.extend([None] * (num_cols - rlen))
        elif rlen > num_cols:
            del raw[num_cols:]
        has_val = False
        for i in range(num_cols):
            v = raw[i]
            if v is None:
                continue
            t = _type(v)
            if t is _int:
                has_val = True
            elif t is _str:
                if v == "":
                    raw[i] = None
                else:
                    has_val = True
            elif t is _float:
                if _isnan(v):
                    raw[i] = None
                else:
                    if v.is_integer():
                        raw[i] = _int(v)
                    has_val = True
            else:
                has_val = True
        if has_val:
            norm_append(raw)

    return Sheet(columns, norm_rows, is_raw=True)


def _read_calamine(data: bytes) -> Dict[str, Sheet]:
    wb = CalamineWorkbook.from_filelike(io.BytesIO(data))
    sheets: Dict[str, Sheet] = {}
    for name in wb.sheet_names:
        raw_rows = wb.get_sheet_by_name(name).to_python(skip_empty_area=False)
        sheets[name] = _build_sheet(raw_rows)
    return sheets


def _read_xlsx_fallback(data: bytes) -> Dict[str, Sheet]:
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheets: Dict[str, Sheet] = {}
        for name in wb.sheetnames:
            ws = wb[name]
            raw_rows = [list(row) for row in ws.iter_rows(values_only=True)]
            sheets[name] = _build_sheet(raw_rows)
        return sheets
    finally:
        wb.close()


def _read_xls_fallback(data: bytes) -> Dict[str, Sheet]:
    wb = xlrd.open_workbook(file_contents=data)
    sheets: Dict[str, Sheet] = {}
    for name in wb.sheet_names():
        ws = wb.sheet_by_name(name)
        raw_rows: List[List[Any]] = []
        for r in range(ws.nrows):
            row_vals: List[Any] = []
            for c in range(ws.ncols):
                cell = ws.cell(r, c)
                if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    row_vals.append(None)
                elif cell.ctype == xlrd.XL_CELL_DATE:
                    row_vals.append(xlrd.xldate_as_datetime(cell.value, wb.datemode))
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    row_vals.append(bool(cell.value))
                else:
                    row_vals.append(cell.value)
            raw_rows.append(row_vals)
        sheets[name] = _build_sheet(raw_rows)
    return sheets


def read_excel_sheets(source: Union[bytes, bytearray, memoryview, BinaryIO]) -> Dict[str, Sheet]:
    """Read all sheets from an .xlsx or .xls bytes buffer or file-like object."""
    if isinstance(source, (bytes, bytearray, memoryview)):
        data = bytes(source) if not isinstance(source, bytes) else source
    else:
        pos = source.tell() if hasattr(source, "tell") else None
        if pos:
            source.seek(0)
        data = source.read()

    if not data:
        raise ValueError("Empty Excel file")

    is_zip = data[:4] == b"PK\x03\x04"
    is_ole = data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    if not is_zip and not is_ole:
        raise ValueError("Excel file format cannot be determined")

    try:
        return _read_calamine(data)
    except Exception:
        if is_zip:
            return _read_xlsx_fallback(data)
        return _read_xls_fallback(data)
