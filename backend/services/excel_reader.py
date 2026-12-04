"""Lightweight Excel (.xlsx / .xls) reader backed directly by openpyxl and xlrd.

Replaces pandas for the narrow tabular operations used by XLSForm parsing and
validation while preserving identical behavior for sheets, headers, empty rows,
numeric coercion, and missing values.
"""

from __future__ import annotations

import io
import math
from datetime import date, datetime
from typing import Any, BinaryIO, Dict, Iterator, List, Tuple

import openpyxl
import xlrd


def is_na(value: Any) -> bool:
    """Return True for missing/NaN cell values (matching pandas.isna semantics)."""
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return False


def not_na(value: Any) -> bool:
    return not is_na(value)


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
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if value.is_integer():
            return int(value)
        return value
    if isinstance(value, str) and value == "":
        return None
    return value


class _ILocIndexer:
    __slots__ = ("_rows",)

    def __init__(self, rows: List[Dict[str, Any]]) -> None:
        self._rows = rows

    def __getitem__(self, index: int) -> Dict[str, Any]:
        return self._rows[index]


class Sheet:
    """Minimal tabular container supporting the DataFrame subset used by XLSForm services."""

    __slots__ = ("columns", "_rows", "iloc")

    def __init__(self, columns: List[str], rows: List[Dict[str, Any]]) -> None:
        self.columns = columns
        self._rows = rows
        self.iloc = _ILocIndexer(rows)

    @property
    def empty(self) -> bool:
        return len(self._rows) == 0

    def __len__(self) -> int:
        return len(self._rows)

    def iterrows(self) -> Iterator[Tuple[int, Dict[str, Any]]]:
        return enumerate(self._rows)

    def group_by_int(self, column: str) -> Dict[int, List[Dict[str, Any]]]:
        """Group rows by integer value of `column` in O(N)."""
        groups: Dict[int, List[Dict[str, Any]]] = {}
        for row in self._rows:
            val = row.get(column)
            if is_na(val):
                continue
            try:
                key = int(val)
            except (ValueError, TypeError):
                continue
            groups.setdefault(key, []).append(row)
        return groups


def _build_sheet(raw_rows: List[List[Any]]) -> Sheet:
    if not raw_rows:
        return Sheet([], [])

    header_row = raw_rows[0]
    columns: List[str] = []
    seen: Dict[str, int] = {}
    for idx, cell in enumerate(header_row):
        if is_na(cell) or str(cell).strip() == "":
            base = f"Unnamed: {idx}"
        else:
            base = str(cell)
        count = seen.get(base, 0)
        seen[base] = count + 1
        columns.append(base if count == 0 else f"{base}.{count}")

    num_cols = len(columns)
    rows: List[Dict[str, Any]] = []
    for raw in raw_rows[1:]:
        normalized = [
            _normalize_cell(raw[i]) if i < len(raw) else None
            for i in range(num_cols)
        ]
        if all(v is None for v in normalized):
            continue
        rows.append(dict(zip(columns, normalized)))

    return Sheet(columns, rows)


def _read_xlsx(data: bytes) -> Dict[str, Sheet]:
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


def _read_xls(data: bytes) -> Dict[str, Sheet]:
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


def read_excel_sheets(file_obj: BinaryIO) -> Dict[str, Sheet]:
    """Read all sheets from an .xlsx or .xls file-like object."""
    pos = file_obj.tell() if hasattr(file_obj, "tell") else None
    if pos:
        file_obj.seek(0)
    data = file_obj.read()
    if not data:
        raise ValueError("Empty Excel file")

    # Detect ZIP (.xlsx) vs OLE2 (.xls) by magic bytes
    if data[:4] == b"PK\x03\x04":
        return _read_xlsx(data)
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return _read_xls(data)

    try:
        return _read_xlsx(data)
    except Exception:
        return _read_xls(data)
