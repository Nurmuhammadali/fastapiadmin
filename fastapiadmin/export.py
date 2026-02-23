import csv
import io
from typing import Any, Sequence

from starlette.responses import StreamingResponse


def export_csv(rows: Sequence[dict[str, Any]], fields: list[str], filename: str = "export.csv") -> StreamingResponse:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({f: row.get(f, "") for f in fields})

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def export_excel(rows: Sequence[dict[str, Any]], fields: list[str], filename: str = "export.xlsx") -> StreamingResponse:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(fields)

    for row in rows:
        ws.append([row.get(f, "") for f in fields])

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
