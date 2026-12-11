"""Fast .xlsx / .xls reader backed by Rust python-calamine with raw list rows."""

from __future__ import annotations

import io
import math
from datetime import date, datetime
from typing import Any, BinaryIO, Dict, List, Union

from python_calamine import CalamineWorkbook


def is_na(v: Any) -> bool:
    return v is None or (type(v) is float and math.isnan(v))


def parse_iso_datetime(v: Any) -> str:
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day).isoformat()
    text = str(v).strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(text, fmt).isoformat()
            except ValueError:
                pass
    raise ValueError(f"Unable to parse datetime: {v!r}")


class Sheet:
    __slots__ = ("columns", "_col_index", "_raw_rows")

    def __init__(self, columns: List[str], rows: List[List[Any]]) -> None:
        self.columns = columns
        self._col_index = {c: i for i, c in enumerate(columns)}
        self._raw_rows = rows

    @property
    def empty(self) -> bool:
        return not self._raw_rows

    def __len__(self) -> int:
        return len(self._raw_rows)


def _build_sheet(raw_rows: List[List[Any]]) -> Sheet:
    if not raw_rows:
        return Sheet([], [])
    columns: List[str] = []
    seen: Dict[str, int] = {}
    for idx, cell in enumerate(raw_rows[0]):
        s = "" if is_na(cell) else str(cell)
        base = s if s.strip() else f"Unnamed: {idx}"
        cnt = seen.get(base, 0)
        seen[base] = cnt + 1
        columns.append(base if cnt == 0 else f"{base}.{cnt}")

    ncols = len(columns)
    rows: List[List[Any]] = []
    append = rows.append
    _isnan, _type, _int, _str, _float = math.isnan, type, int, str, float

    for raw in raw_rows[1:]:
        rlen = len(raw)
        if rlen < ncols:
            raw.extend([None] * (ncols - rlen))
        elif rlen > ncols:
            del raw[ncols:]
        has_val = False
        for i in range(ncols):
            v = raw[i]
            if v is None:
                continue
            t = _type(v)
            if t is _int:
                has_val = True
            elif t is _str:
                if v:
                    has_val = True
                else:
                    raw[i] = None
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
            append(raw)
    return Sheet(columns, rows)


def read_excel_sheets(source: Union[bytes, bytearray, memoryview, BinaryIO]) -> Dict[str, Sheet]:
    if isinstance(source, (bytes, bytearray, memoryview)):
        data = source if isinstance(source, bytes) else bytes(source)
    else:
        if hasattr(source, "tell") and source.tell():
            source.seek(0)
        data = source.read()
    if not data:
        raise ValueError("Empty Excel file")
    if data[:4] != b"PK\x03\x04" and data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("Excel file format cannot be determined")
    wb = CalamineWorkbook.from_filelike(io.BytesIO(data))
    return {
        name: _build_sheet(wb.get_sheet_by_name(name).to_python(skip_empty_area=False))
        for name in wb.sheet_names
    }
