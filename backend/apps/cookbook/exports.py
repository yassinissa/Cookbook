"""One look for every Excel sheet the app hands out."""
import io

from django.http import HttpResponse

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def xlsx_response(sheets, filename, title):
    """`sheets` = [(name, [(column, width), …], rows)] → a download."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)
    head_font = Font(bold=True, color='FFFFFF')
    head_fill = PatternFill('solid', fgColor='7A3A17')
    wrap = Alignment(wrap_text=True, vertical='top')
    for name, columns, rows in sheets:
        ws = wb.create_sheet(name)
        ws.append([c for c, _ in columns])
        for i, (_, width) in enumerate(columns, start=1):
            cell = ws.cell(row=1, column=i)
            cell.font, cell.fill = head_font, head_fill
            ws.column_dimensions[cell.column_letter].width = width
        for row in rows:
            ws.append(row)
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = wrap
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
    wb.properties.title = title
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type=XLSX)
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp
