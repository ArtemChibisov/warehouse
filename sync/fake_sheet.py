"""In-memory stand-in for a gspread ``Worksheet``: only the calls ``GspreadSheetClient`` makes.

Values come back as strings, like ``get_all_values()`` does, and row deletion shifts the rows
below up by one, as in Google Sheets.
"""


def _column_index(letter: str) -> int:
    return ord(letter.upper()) - ord("A")


def _parse_a1(cell: str) -> tuple[int, int]:
    """'B3' -> (row 3, column index 1). Single-letter columns are enough for this tab."""
    return int(cell[1:]), _column_index(cell[0])


class FakeWorksheet:
    def __init__(self, rows: list[list] | None = None):
        self.rows: list[list[str]] = [[str(v) for v in row] for row in (rows or [])]
        self.calls: list[str] = []
        self.fail_with: Exception | None = None  # raise on the next call, to test error paths

    def _call(self, name: str) -> None:
        self.calls.append(name)
        if self.fail_with is not None:
            error, self.fail_with = self.fail_with, None
            raise error

    def get_all_values(self) -> list[list[str]]:
        self._call("get_all_values")
        width = max((len(r) for r in self.rows), default=0)
        return [r + [""] * (width - len(r)) for r in self.rows]

    def row_values(self, number: int) -> list[str]:
        self._call("row_values")
        return list(self.rows[number - 1]) if number <= len(self.rows) else []

    def col_values(self, number: int) -> list[str]:
        self._call("col_values")
        column = [r[number - 1] if len(r) >= number else "" for r in self.rows]
        while column and not column[-1]:
            column.pop()
        return column

    def update(self, range_name: str, values: list[list], value_input_option: str = "RAW"):
        self._call("update")
        self._write(range_name, values)

    def _write(self, range_name: str, values: list[list]):
        start_row, start_col = _parse_a1(range_name)
        for offset, values_row in enumerate(values):
            number = start_row + offset
            while len(self.rows) < number:
                self.rows.append([])
            row = self.rows[number - 1]
            needed = start_col + len(values_row)
            row.extend([""] * (needed - len(row)))
            for i, value in enumerate(values_row):
                row[start_col + i] = str(value)

    def append_row(self, values: list, value_input_option: str = "RAW"):
        self._call("append_row")
        while self.rows and not any(self.rows[-1]):
            self.rows.pop()
        self.rows.append([str(v) for v in values])

    def batch_update(self, data: list[dict], value_input_option: str = "RAW"):
        self._call("batch_update")
        for entry in data:
            self._write(entry["range"], entry["values"])

    def append_rows(self, values: list[list], value_input_option: str = "RAW"):
        self._call("append_rows")
        while self.rows and not any(self.rows[-1]):
            self.rows.pop()
        self.rows.extend([str(v) for v in row] for row in values)

    def delete_rows(self, number: int):
        self._call("delete_rows")
        del self.rows[number - 1]

    def clear(self):
        self._call("clear")
        self.rows = []


_shared: FakeWorksheet | None = None


def shared_worksheet() -> FakeWorksheet:
    """One worksheet per process, so code under test and the test see the same tab."""
    global _shared
    if _shared is None:
        _shared = FakeWorksheet()
    return _shared


def reset_shared_worksheet() -> FakeWorksheet:
    global _shared
    _shared = FakeWorksheet()
    return _shared
