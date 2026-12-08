import csv
import io
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from urllib.parse import quote
from sqlalchemy.orm import Session

from database import get_db
from models import Batch, Detection, Image
from scoring import (
    SPECIES,
    SPECIES_LABEL,
    WHO_BANDS,
    count_by_species,
    epg_of,
    factor_of,
    factor_text,
    is_duplicate,
    review_by_species,
    severity,
    threshold_of,
)

router = APIRouter(prefix="/api/batches", tags=["reports"])


def _intensity_label(sev: str, species: str) -> str:
    """WHO intensity class -> report label with that species' EPG range.
    Plain ASCII so the labels read correctly in any spreadsheet app."""
    moderate, heavy = WHO_BANDS[species]
    return {
        "Negative": "Negative (no eggs counted)",
        "Light":    f"Light (EPG 1 to {moderate - 1:,})",
        "Moderate": f"Moderate (EPG {moderate:,} to {heavy - 1:,})",
        "Heavy":    f"Heavy (EPG {heavy:,} and above)",
    }[sev]


@dataclass
class _Report:
    """Everything both report formats show, computed once."""
    batch: Batch
    threshold: float
    eggs: dict[str, int]
    total_dups: int
    total_review: int
    total_failed: int
    image_count: int
    generated: str
    # per image: [id, filename, <eggs per species...>, needs review, duplicates excluded]
    rows: list[list] = field(default_factory=list)

    @property
    def review_status(self) -> str:
        problems = []
        if self.total_review:
            problems.append(f"{self.total_review} detections still need review (not counted)")
        if self.total_failed:
            problems.append(f"{self.total_failed} images could not be processed")
        return "; ".join(problems) if problems else "Complete"

    def species_rows(self) -> list[tuple[str, int, int, str, str]]:
        """(label, eggs, epg, severity, intensity label) per egg type."""
        out = []
        for sp in SPECIES:
            epg = epg_of(self.eggs[sp], self.batch.epg_factor)
            sev = severity(epg, sp)
            out.append((SPECIES_LABEL[sp], self.eggs[sp], epg, sev, _intensity_label(sev, sp)))
        return out

    def details(self) -> list[tuple[str, object]]:
        return [
            ("EPG Formula", self.formula),
            ("Duplicates Excluded (overlapping images)", self.total_dups),
            ("Images Analysed", self.image_count),
            ("Images Not Processed", self.total_failed),
            ("Confidence Threshold", f"{round(self.threshold * 100)}%"),
            ("Generated", self.generated),
        ]

    @property
    def formula(self) -> str:
        f = factor_of(self.batch.epg_factor)
        note = " (Kato-Katz, 41.7 mg template)" if f == 24 else " (multiplier set for this kit)"
        return f"Eggs of that type x {factor_text(f)}{note}"

    @property
    def image_header(self) -> list[str]:
        return [
            "Image ID", "Filename",
            *(f"{SPECIES_LABEL[sp]} Eggs" for sp in SPECIES),
            "Needs Review", "Duplicates Excluded",
        ]

    def file_stem(self) -> str:
        return f"batch_{self.batch.id}_{self.batch.name.replace(' ', '_')}"

    def disposition(self, ext: str) -> str:
        """Download header for the report. Headers must be plain ASCII, so a name
        like "Slide 13 – participant 046" goes in the UTF-8 form, with an ASCII copy
        (other characters as "_") for anything that can't read that form."""
        name = f"{self.file_stem()}.{ext}"
        plain = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in name)
        return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"


def _collect(batch_id: int, db: Session) -> _Report:
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    threshold = threshold_of(batch.confidence_threshold)
    images = db.query(Image).filter(Image.batch_id == batch_id).order_by(Image.id).all()

    rep = _Report(
        batch=batch, threshold=threshold, eggs={sp: 0 for sp in SPECIES},
        total_dups=0, total_review=0, total_failed=0, image_count=len(images),
        generated=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )
    for img in images:
        dets = db.query(Detection).filter(Detection.image_id == img.id).all()
        counts = count_by_species(dets, threshold)
        review = sum(review_by_species(dets, threshold).values())
        dups = sum(1 for d in dets if is_duplicate(d))
        for sp in SPECIES:
            rep.eggs[sp] += counts[sp]
        rep.total_dups += dups
        rep.total_review += review
        if img.inference_failed:
            rep.total_failed += 1
        rep.rows.append([
            img.id, img.filename,
            *(counts[sp] for sp in SPECIES),
            review if review else "", dups if dups else "",
        ])
    return rep


@router.get("/{batch_id}/report.csv")
def download_report(batch_id: int, db: Session = Depends(get_db)):
    rep = _collect(batch_id, db)

    output = io.StringIO()
    writer = csv.writer(output)

    # 1. Result — what the lab reads first, one block per egg type
    writer.writerow(["KATOSCAN REPORT"])
    writer.writerow(["Sample", rep.batch.name])
    writer.writerow(["Review Status", rep.review_status])
    writer.writerow([])
    writer.writerow(["Egg Type", "Eggs Counted", "EPG (eggs per gram)", "Infection Intensity (WHO)"])
    for label, eggs, epg, _sev, intensity in rep.species_rows():
        writer.writerow([label, eggs, epg, intensity])
    writer.writerow([])

    # 2. How it was calculated
    for row in rep.details():
        writer.writerow(row)
    writer.writerow([])

    # 3. Per-image detail
    writer.writerow(rep.image_header)
    writer.writerows(rep.rows)

    # BOM so Excel opens the file as UTF-8 (sample / file names may be non-ASCII)
    content = "﻿" + output.getvalue()
    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": rep.disposition("csv")},
    )


# ── Excel report (borders, colours, column widths) ───────────────────────────

# WHO intensity -> cell fill / font colour (matches the dashboard's colours)
_SEVERITY_FILL = {
    "Negative": ("F1F5F9", "475569"),
    "Light":    ("DCFCE7", "15803D"),
    "Moderate": ("FEF3C7", "B45309"),
    "Heavy":    ("FEE2E2", "B91C1C"),
}


@router.get("/{batch_id}/report.xlsx")
def download_report_xlsx(batch_id: int, db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    rep = _collect(batch_id, db)

    thin = Side(style="thin", color="94A3B8")
    BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)
    HEAD_FILL = PatternFill("solid", fgColor="1E3A8A")
    HEAD_FONT = Font(bold=True, color="FFFFFF")
    LABEL_FILL = PatternFill("solid", fgColor="F1F5F9")
    BOLD = Font(bold=True)
    LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
    RIGHT = Alignment(horizontal="right", vertical="center")
    CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)

    def cell(ws, row, col, value, *, font=None, fill=None, align=None, border=True, fmt=None):
        c = ws.cell(row=row, column=col, value=value)
        if font: c.font = font
        if fill: c.fill = fill
        if align: c.alignment = align
        if border: c.border = BORDER
        if fmt: c.number_format = fmt
        return c

    def header_row(ws, row, labels):
        for col, text in enumerate(labels, start=1):
            cell(ws, row, col, text, font=HEAD_FONT, fill=HEAD_FILL, align=CENTER)
        ws.row_dimensions[row].height = 30

    wb = Workbook()

    # ── Sheet 1: Summary ──────────────────────────────────────────────────────
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False

    ws.cell(row=1, column=1, value="KatoScan Report").font = Font(bold=True, size=16, color="1E3A8A")
    ws.merge_cells("A1:D1")
    ws.row_dimensions[1].height = 26

    r = 3
    status_ok = rep.review_status == "Complete"
    for label, value in (("Sample", rep.batch.name), ("Review Status", rep.review_status)):
        cell(ws, r, 1, label, font=BOLD, fill=LABEL_FILL, align=LEFT)
        c = cell(ws, r, 2, value, align=LEFT)
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
        for col in (3, 4):
            ws.cell(row=r, column=col).border = BORDER
        if label == "Review Status":
            c.font = Font(bold=True, color="15803D" if status_ok else "B45309")
        r += 1

    # Results per egg type
    r += 1
    ws.cell(row=r, column=1, value="Results").font = Font(bold=True, size=12)
    r += 1
    header_row(ws, r, ["Egg Type", "Eggs Counted", "EPG (eggs per gram)", "Infection Intensity (WHO)"])
    r += 1
    for label, eggs, epg, sev, intensity in rep.species_rows():
        bg, fg = _SEVERITY_FILL[sev]
        cell(ws, r, 1, label, font=BOLD, align=LEFT)
        cell(ws, r, 2, eggs, align=RIGHT, fmt="#,##0")
        cell(ws, r, 3, epg, align=RIGHT, fmt="#,##0")
        cell(ws, r, 4, intensity, font=Font(bold=True, color=fg), fill=PatternFill("solid", fgColor=bg), align=LEFT)
        r += 1

    # How it was calculated
    r += 1
    ws.cell(row=r, column=1, value="How it was calculated").font = Font(bold=True, size=12)
    r += 1
    for label, value in rep.details():
        cell(ws, r, 1, label, font=BOLD, fill=LABEL_FILL, align=LEFT)
        cell(ws, r, 2, value, align=RIGHT if isinstance(value, int) else LEFT)
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
        for col in (3, 4):
            ws.cell(row=r, column=col).border = BORDER
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Per-image counts are on the 'Per image' sheet.").font = Font(italic=True, color="64748B")

    for col, width in zip("ABCD", (40, 18, 22, 32)):
        ws.column_dimensions[col].width = width

    # ── Sheet 2: Per image ────────────────────────────────────────────────────
    wi = wb.create_sheet("Per image")
    header = rep.image_header
    header_row(wi, 1, header)
    stripe = PatternFill("solid", fgColor="F8FAFC")
    for i, row in enumerate(rep.rows, start=2):
        for col, value in enumerate(row, start=1):
            cell(
                wi, i, col, value,
                align=LEFT if col == 2 else RIGHT,
                fill=stripe if i % 2 else None,
            )
        # Highlight images that still need review
        if row[-2]:
            wi.cell(row=i, column=len(header) - 1).font = Font(bold=True, color="B45309")

    # Totals row
    t = len(rep.rows) + 2
    cell(wi, t, 1, "Total", font=BOLD, fill=LABEL_FILL)
    cell(wi, t, 2, f"{rep.image_count} images", font=BOLD, fill=LABEL_FILL, align=LEFT)
    for k, sp in enumerate(SPECIES):
        cell(wi, t, 3 + k, rep.eggs[sp], font=BOLD, fill=LABEL_FILL, align=RIGHT, fmt="#,##0")
    cell(wi, t, 3 + len(SPECIES), rep.total_review or "", font=BOLD, fill=LABEL_FILL, align=RIGHT)
    cell(wi, t, 4 + len(SPECIES), rep.total_dups or "", font=BOLD, fill=LABEL_FILL, align=RIGHT)

    wi.freeze_panes = "A2"
    wi.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(rep.rows) + 1}"
    for col, width in zip("ABCDEF", (11, 34, 16, 16, 15, 20)):
        wi.column_dimensions[col].width = width

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": rep.disposition("xlsx")},
    )
