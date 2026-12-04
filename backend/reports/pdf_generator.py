"""ReportLab A4 PDF case-file generator for ScamScope."""

from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


class _NumberedCanvas(canvas.Canvas):
    """Canvas rendering 'Page X of Y' and synthetic footer on every A4 page."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, object]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int) -> None:
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setStrokeColor(colors.grey)
        self.line(15 * mm, 14 * mm, A4[0] - 15 * mm, 14 * mm)
        self.setFillColor(colors.HexColor("#333333"))
        self.drawString(15 * mm, 9 * mm, "ScamScope | EnfoldAI | synthetic data")
        self.drawRightString(
            A4[0] - 15 * mm,
            9 * mm,
            f"Page {self._pageNumber} of {total_pages}",
        )
        self.restoreState()


_BAND_STYLE = {
    "High": ("HIGH", colors.HexColor("#E8F5E9"), colors.HexColor("#1B5E20")),
    "Medium": ("MEDIUM", colors.HexColor("#FFF8E1"), colors.HexColor("#8D6E00")),
    "Low": ("LOW", colors.HexColor("#ECEFF1"), colors.HexColor("#37474F")),
}


def _p(text: object, style: ParagraphStyle) -> Paragraph:
    safe = escape(str(text))
    return Paragraph(safe, style)


def _band_badge(band: str, cell_style: ParagraphStyle) -> Paragraph:
    label, bg, fg = _BAND_STYLE.get(band, ("LOW", colors.lightgrey, colors.black))
    return Paragraph(
        f'<font color="{fg.hexval()}"><b>[{label}]</b></font>',
        cell_style,
    )


def _make_table(
    rows: list[list[object]],
    col_widths: list[float],
    band_col: int | None = None,
    band_values: list[str] | None = None,
) -> Table:
    tbl = Table(rows, colWidths=col_widths, repeatRows=1)
    cmds: list[tuple[object, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for r_idx in range(1, len(rows)):
        if r_idx % 2 == 0:
            cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC")))
        if band_col is not None and band_values is not None and (r_idx - 1) < len(band_values):
            band = band_values[r_idx - 1]
            _, bg, _ = _BAND_STYLE.get(band, ("LOW", colors.lightgrey, colors.black))
            cmds.append(("BACKGROUND", (band_col, r_idx), (band_col, r_idx), bg))
    tbl.setStyle(TableStyle(cmds))
    return tbl


def export_case_pdf(case: dict[str, object]) -> bytes:
    """Render a deterministic structured case object to an A4 PDF byte string."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=20 * mm,
        title=f"ScamScope Case {case['header']['case_id']}",
        author="ScamScope",
    )
    content_width = A4[0] - 30 * mm

    base_styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CaseTitle",
        parent=base_styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16,
        spaceAfter=4,
        textColor=colors.HexColor("#0F172A"),
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=base_styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        spaceBefore=10,
        spaceAfter=4,
        textColor=colors.HexColor("#1E293B"),
    )
    h3_style = ParagraphStyle(
        "SectionH3",
        parent=base_styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=10,
        spaceBefore=6,
        spaceAfter=3,
        textColor=colors.HexColor("#334155"),
    )
    body_style = ParagraphStyle(
        "CaseBody",
        parent=base_styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        spaceAfter=4,
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=base_styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        wordWrap="CJK",
    )
    hdr_cell_style = ParagraphStyle(
        "HdrCell",
        parent=cell_style,
        fontName="Helvetica-Bold",
        textColor=colors.white,
    )

    story: list[object] = []
    hdr = case["header"]
    seed = hdr["seed"]
    params = hdr["parameters"]

    # a. Header
    story.append(_p(f"ScamScope Infrastructure Case File: {hdr['case_id']}", title_style))
    meta_rows = [
        [_p("Field", hdr_cell_style), _p("Value", hdr_cell_style)],
        [_p("Case ID", cell_style), _p(hdr["case_id"], cell_style)],
        [
            _p("Seed Indicator", cell_style),
            _p(f"{seed['value']} ({seed['id']}, {seed['type']})", cell_style),
        ],
        [
            _p("Parameters", cell_style),
            _p(f"depth={params['depth']}, min_conf={params['min_conf']}", cell_style),
        ],
        [_p("Generated Date", cell_style), _p(hdr["generated_date"], cell_style)],
        [_p("Data Notice", cell_style), _p(hdr["notice"], cell_style)],
    ]
    story.append(_make_table(meta_rows, [38 * mm, content_width - 38 * mm]))
    story.append(Spacer(1, 6))

    # b. Executive summary
    exec_sum = case["executive_summary"]
    story.append(_p("1. Executive Summary", h2_style))
    sum_box = Table(
        [[_p(exec_sum["text"], body_style)]],
        colWidths=[content_width],
    )
    sum_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#475569")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(sum_box)

    top_acts = exec_sum.get("recommended_actions", [])
    if top_acts:
        story.append(Spacer(1, 4))
        act_rows = [
            [
                _p("#", hdr_cell_style),
                _p("Recipient", hdr_cell_style),
                _p("Indicator", hdr_cell_style),
                _p("Action", hdr_cell_style),
                _p("Evidence IDs", hdr_cell_style),
            ]
        ]
        for idx, act in enumerate(top_acts, 1):
            act_rows.append(
                [
                    _p(idx, cell_style),
                    _p(act["recipient"], cell_style),
                    _p(f"{act['indicator_value']} ({act['indicator_type']})", cell_style),
                    _p(act["action"], cell_style),
                    _p(", ".join(act["evidence_ids"][:6]), cell_style),
                ]
            )
        story.append(
            _make_table(
                act_rows,
                [8 * mm, 38 * mm, 42 * mm, content_width - 120 * mm, 32 * mm],
            )
        )

    # c. Findings in three tiers
    findings = case["findings"]
    story.append(_p("2. Findings by Confidence Tier", h2_style))

    def add_tier_table(title: str, items: list[dict[str, object]], include_note: bool = False) -> None:
        story.append(_p(title, h3_style))
        if not items:
            story.append(_p("None in this tier.", body_style))
            return
        headers = [
            _p("Band", hdr_cell_style),
            _p("ID", hdr_cell_style),
            _p("Type", hdr_cell_style),
            _p("Value", hdr_cell_style),
            _p("Conf", hdr_cell_style),
            _p("Evidence IDs", hdr_cell_style),
        ]
        widths = [18 * mm, 20 * mm, 24 * mm, 52 * mm, 14 * mm, content_width - 128 * mm]
        if include_note:
            headers.append(_p("Note", hdr_cell_style))
            widths = [18 * mm, 18 * mm, 22 * mm, 42 * mm, 13 * mm, 28 * mm, content_width - 141 * mm]

        rows: list[list[object]] = [headers]
        bands: list[str] = []
        for it in items:
            band = str(it["confidence_band"])
            bands.append(band)
            row: list[object] = [
                _band_badge(band, cell_style),
                _p(it["id"], cell_style),
                _p(it["type"], cell_style),
                _p(it["value"], cell_style),
                _p(f"{it['display_confidence']:.2f}", cell_style),
                _p(", ".join(it["evidence_ids"][:6]), cell_style),
            ]
            if include_note:
                row.append(_p(it.get("note", ""), cell_style))
            rows.append(row)
        story.append(_make_table(rows, widths, band_col=0, band_values=bands))

    add_tier_table("2a. Verified within this dataset (HIGH)", findings["verified_high"])
    add_tier_table("2b. Probable, needs review (MEDIUM)", findings["probable_medium"])
    add_tier_table(
        "2c. Weak hypotheses (LOW)",
        findings["weak_or_ignored"]["low_confidence_indicators"],
        include_note=True,
    )

    suppressed_sigs = findings["weak_or_ignored"]["suppressed_signals"]
    story.append(_p("2d. Ignored or Suppressed Signals (Not Treated as Proof)", h3_style))
    if not suppressed_sigs:
        story.append(_p("No signals were suppressed.", body_style))
    else:
        ig_rows = [
            [
                _p("Source", hdr_cell_style),
                _p("Target", hdr_cell_style),
                _p("Relation", hdr_cell_style),
                _p("Reason Not Treated as Proof", hdr_cell_style),
                _p("Evidence IDs", hdr_cell_style),
            ]
        ]
        for ig in suppressed_sigs[:30]:
            ig_rows.append(
                [
                    _p(ig["source"], cell_style),
                    _p(f"{ig['target']} ({ig['target_value']})", cell_style),
                    _p(ig["relationship"], cell_style),
                    _p(ig["reason"], cell_style),
                    _p(", ".join(ig["evidence_ids"][:4]), cell_style),
                ]
            )
        story.append(
            _make_table(
                ig_rows,
                [20 * mm, 42 * mm, 24 * mm, content_width - 114 * mm, 28 * mm],
            )
        )
        if len(suppressed_sigs) > 30:
            story.append(
                _p(f"Showing 30 of {len(suppressed_sigs)} suppressed signals (full list in JSON export).", body_style)
            )

    # d. Relationship explanations (top 15 + cited evidence)
    story.append(_p("3. Relationship Explanations (Top 15 Strongest Links)", h2_style))
    rel_expls = case["relationship_explanations"]
    if not rel_expls:
        story.append(_p("No active links to explain.", body_style))
    else:
        rel_rows = [
            [
                _p("Band", hdr_cell_style),
                _p("Link", hdr_cell_style),
                _p("Conf", hdr_cell_style),
                _p("Explanation & Cited Evidence", hdr_cell_style),
            ]
        ]
        rel_bands: list[str] = []
        for re_item in rel_expls:
            band = str(re_item["confidence_band"])
            rel_bands.append(band)
            ev_lines = "; ".join(
                f"{er['id']}: {er['description']} ({er['source']}, {er['observed_at']})"
                for er in re_item["evidence_records"][:3]
            )
            detail = f"{re_item['reason']} Evidence IDs: {', '.join(re_item['evidence_ids'])}. Records: {ev_lines}"
            rel_rows.append(
                [
                    _band_badge(band, cell_style),
                    _p(
                        f"{re_item['source_value']} -> {re_item['target_value']} ({re_item['relationship']})",
                        cell_style,
                    ),
                    _p(f"{re_item['display_confidence']:.2f}", cell_style),
                    _p(detail, cell_style),
                ]
            )
        story.append(
            _make_table(
                rel_rows,
                [18 * mm, 48 * mm, 14 * mm, content_width - 80 * mm],
                band_col=0,
                band_values=rel_bands,
            )
        )

    # e. Timeline
    story.append(_p("4. Synthetic Observation Timeline", h2_style))
    tl_items = case["timeline"]
    tl_rows = [
        [
            _p("Timestamp (Synthetic)", hdr_cell_style),
            _p("Event Kind", hdr_cell_style),
            _p("Description", hdr_cell_style),
            _p("Evidence IDs", hdr_cell_style),
        ]
    ]
    for ev in tl_items[:60]:
        tl_rows.append(
            [
                _p(ev["timestamp"], cell_style),
                _p(ev["event_kind"], cell_style),
                _p(ev["description"], cell_style),
                _p(", ".join(ev["evidence_ids"][:4]), cell_style),
            ]
        )
    story.append(
        _make_table(
            tl_rows,
            [32 * mm, 30 * mm, content_width - 90 * mm, 28 * mm],
        )
    )
    if len(tl_items) > 60:
        story.append(
            _p(f"Showing 60 of {len(tl_items)} synthetic timeline events (full timeline in JSON export).", body_style)
        )

    # f. Who should act on what
    story.append(_p("5. Who Should Act on What", h2_style))
    wsa = case["who_should_act"]
    story.append(_p("5a. Recommended Actions (HIGH Confidence Only)", h3_style))
    rec_acts = wsa["recommended_actions"]
    if not rec_acts:
        story.append(_p("No High-confidence actionable indicators.", body_style))
    else:
        ra_rows = [
            [
                _p("Band", hdr_cell_style),
                _p("Recipient", hdr_cell_style),
                _p("Indicator", hdr_cell_style),
                _p("Recommended Action", hdr_cell_style),
                _p("Evidence IDs", hdr_cell_style),
            ]
        ]
        ra_bands: list[str] = []
        for act in rec_acts:
            ra_bands.append("High")
            ra_rows.append(
                [
                    _band_badge("High", cell_style),
                    _p(act["recipient"], cell_style),
                    _p(f"{act['indicator_value']} ({act['indicator_type']})", cell_style),
                    _p(act["action"], cell_style),
                    _p(", ".join(act["evidence_ids"][:5]), cell_style),
                ]
            )
        story.append(
            _make_table(
                ra_rows,
                [18 * mm, 38 * mm, 42 * mm, content_width - 126 * mm, 28 * mm],
                band_col=0,
                band_values=ra_bands,
            )
        )

    story.append(_p("5b. Review Before Acting (MEDIUM Confidence)", h3_style))
    rev_acts = wsa["review_before_acting"]
    if not rev_acts:
        story.append(_p("None.", body_style))
    else:
        rv_rows = [
            [
                _p("Band", hdr_cell_style),
                _p("Recipient", hdr_cell_style),
                _p("Indicator", hdr_cell_style),
                _p("Guidance", hdr_cell_style),
                _p("Evidence IDs", hdr_cell_style),
            ]
        ]
        rv_bands: list[str] = []
        for act in rev_acts:
            rv_bands.append("Medium")
            rv_rows.append(
                [
                    _band_badge("Medium", cell_style),
                    _p(act["recipient"], cell_style),
                    _p(f"{act['indicator_value']} ({act['indicator_type']})", cell_style),
                    _p(act["action"], cell_style),
                    _p(", ".join(act["evidence_ids"][:5]), cell_style),
                ]
            )
        story.append(
            _make_table(
                rv_rows,
                [18 * mm, 38 * mm, 42 * mm, content_width - 126 * mm, 28 * mm],
                band_col=0,
                band_values=rv_bands,
            )
        )

    story.append(_p("5c. Excluded From Automated Action (Shared / Bridge Infrastructure)", h3_style))
    excl_acts = wsa["excluded_from_action"]
    if not excl_acts:
        story.append(_p("None.", body_style))
    else:
        ex_rows = [
            [
                _p("ID", hdr_cell_style),
                _p("Type & Value", hdr_cell_style),
                _p("Why Excluded", hdr_cell_style),
                _p("Evidence IDs", hdr_cell_style),
            ]
        ]
        for ex in excl_acts[:20]:
            ex_rows.append(
                [
                    _p(ex["id"], cell_style),
                    _p(f"{ex['type']}: {ex['value']}", cell_style),
                    _p(ex["reason"], cell_style),
                    _p(", ".join(ex["evidence_ids"][:4]), cell_style),
                ]
            )
        story.append(
            _make_table(
                ex_rows,
                [20 * mm, 48 * mm, content_width - 96 * mm, 28 * mm],
            )
        )

    # g. Limitations and uncertainty
    story.append(_p("6. Limitations and Uncertainty", h2_style))
    for lim in case["limitations"]:
        story.append(
            _p(
                f"<b>{escape(str(lim['topic']))}:</b> {escape(str(lim['detail']))} "
                f"(Evidence: {escape(', '.join(lim['evidence_ids']))})",
                body_style,
            )
        )

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
