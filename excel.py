"""يبني تقرير Excel: ورقة ملخص، ثم ورقة لكل قسم."""
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="3B1D6E")
HEADER_FONT = Font(bold=True, color="FFFFFF")


def put(sheet, line, column, value, kind="text"):
    cell = sheet.cell(row=line, column=column)
    if value in (None, ""):
        return cell
    if kind == "date":
        cell.value = date.fromisoformat(value)
        cell.number_format = "yyyy-mm-dd"
    elif kind == "number":
        cell.value = value
    else:
        cell.value = str(value)
        cell.data_type = "s"  # نص دايمًا، فما يشتغل كمعادلة لو بدأ بـ =
    return cell


def build(summary, sheets, title, right_to_left=True):
    """summary: [(نص، رقم)]   sheets: [(اسم، [(عنوان، نوع)], صفوف)]"""
    book = Workbook()
    first = book.active
    first.title = title[:31]
    put(first, 1, 1, "TechTrack").font = Font(bold=True, size=16, color="3B1D6E")
    put(first, 2, 1, date.today().isoformat(), "date").alignment = Alignment(horizontal="right" if right_to_left else "left")
    for line, (label, value) in enumerate(summary, 4):
        put(first, line, 1, label)
        put(first, line, 2, value, "number").font = Font(bold=True)
    first.column_dimensions["A"].width = 32
    first.sheet_view.rightToLeft = right_to_left

    for name, columns, records in sheets:
        sheet = book.create_sheet(name[:31])
        sheet.sheet_view.rightToLeft = right_to_left
        for i, (label, kind) in enumerate(columns, 1):
            cell = put(sheet, 1, i, label)
            cell.fill, cell.font = HEADER_FILL, HEADER_FONT
            longest = max([len(label), 12 if kind == "date" else 0] + [len(str(r[i - 1] or "")) for r in records])
            sheet.column_dimensions[get_column_letter(i)].width = min(longest + 4, 45)
        for line, record in enumerate(records, 2):
            for i, (value, (_, kind)) in enumerate(zip(record, columns), 1):
                put(sheet, line, i, value, kind)
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(records) + 1}"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
