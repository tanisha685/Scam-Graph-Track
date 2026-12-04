"""ReportLab A4 PDF case-file generator for ScamScope (compact layout, <= 8 pages)."""

from __future__ import annotations

import io
from collections import Counter
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    PageBreak,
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
        self.line(13 * mm, 13 * mm, A4[0] - 13 * mm, 13 * mm)
        self.setFillColor(colors.HexColor("#333333"))
        self.drawString(13 * mm, 8.5 * mm, "ScamScope | EnfoldAI | synthetic data")
        self.drawRightString(
            A4[0] - 13 * mm,
            8.5 * mm,
            f"Page {self._pageNumber} of {total_pages}",
        )
        self.restoreState()


_BAND_STYLE = {
    "High": ("HIGH", colors.HexColor("#E8F5E9"), colors.HexColor("#1B5E20")),
    "Medium": ("MEDIUM", colors.HexColor("#FFF8E1"), colors.HexColor("#8D6E00")),
    "Low": ("LOW", colors.HexColor("#ECEFF1"), colors.HexColor("#37474F")),
}


def _p(text: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text)), style)


def _fmt_ev_ids(ev_ids: list[str], limit: int = 3) -> str:
    if len(ev_ids) <= limit:
        return ", ".join(ev_ids)
    return ", ".join(ev_ids[:limit]) + f" (+{len(ev_ids) - limit})"


def _band_badge(band: str, cell_style: ParagraphStyle) -> Paragraph:
    label, _, fg = _BAND_STYLE.get(band, ("LOW", colors.lightgrey, colors.black))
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
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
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
    """Render a deterministic structured case object to an A4 PDF (<= 8 pages)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=13 * mm,
        rightMargin=13 * mm,
        topMargin=13 * mm,
        bottomMargin=17 * mm,
        title=f"ScamScope Case {case['header']['case_id']}",
        author="ScamScope",
    )
    content_width = A4[0] - 26 * mm

    base_styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CaseTitle",
        parent=base_styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        spaceAfter=4,
        textColor=colors.HexColor("#0F172A"),
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=base_styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        spaceBefore=7,
        spaceAfter=3,
        textColor=colors.HexColor("#1E293B"),
    )
    h3_style = ParagraphStyle(
        "SectionH3",
        parent=base_styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        spaceBefore=5,
        spaceAfter=2,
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
        fontSize=7.2,
        leading=9.0,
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
    exec_sum = case["executive_summary"]
    band_counts = exec_sum["confidence_band_counts"]

    # ==================== PAGE 1: Header, Band Counts, Summary, 3 Next Steps ====================
    story.append(_p(f"ScamScope Infrastructure Case File: {hdr['case_id']}", title_style))
    meta_rows = [
        [_p("Case ID", hdr_cell_style), _p("Seed Indicator", hdr_cell_style), _p("Parameters", hdr_cell_style), _p("Generated (Synthetic)", hdr_cell_style)],
        [
            _p(hdr["case_id"], cell_style),
            _p(f"{seed['value']} ({seed['type']}, {seed['id']})", cell_style),
            _p(f"depth={params['depth']}, min_conf={params['min_conf']}", cell_style),
            _p(hdr["generated_date"], cell_style),
        ],
    ]
    story.append(_make_table(meta_rows, [26 * mm, 66 * mm, 38 * mm, content_width - 130 * mm]))
    story.append(Paragraph(f"<i>{escape(str(hdr['notice']))}</i>", body_style))

    # HIGH / MEDIUM / LOW counts strip (works in B&W and colour)
    counts_row = [
        [
            Paragraph(f"<b>HIGH (Verified): {band_counts['High']}</b>", cell_style),
            Paragraph(f"<b>MEDIUM (Probable): {band_counts['Medium']}</b>", cell_style),
            Paragraph(f"<b>LOW (Hypothesis): {band_counts['Low']}</b>", cell_style),
            Paragraph(f"<b>IGNORED / SUPPRESSED: {band_counts['Suppressed']}</b>", cell_style),
        ]
    ]
    counts_tbl = Table(counts_row, colWidths=[content_width / 4.0] * 4)
    counts_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), _BAND_STYLE["High"][1]),
                ("BACKGROUND", (1, 0), (1, 0), _BAND_STYLE["Medium"][1]),
                ("BACKGROUND", (2, 0), (2, 0), _BAND_STYLE["Low"][1]),
                ("BACKGROUND", (3, 0), (3, 0), colors.HexColor("#F1F5F9")),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#475569")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(counts_tbl)
    story.append(Spacer(1, 5))

    # Executive Summary box
    story.append(_p("1. Executive Summary", h2_style))
    sum_box = Table([[_p(exec_sum["text"], body_style)]], colWidths=[content_width])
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
    story.append(Spacer(1, 6))

    # Three Next Steps on Page 1
    story.append(_p("Three Recommended Next Steps", h3_style))
    next_steps = exec_sum.get("next_steps", [])
    if next_steps:
        ns_rows = [[_p("#", hdr_cell_style), _p("Recommended Step", hdr_cell_style)]]
        for idx, step_txt in enumerate(next_steps, 1):
            ns_rows.append([_p(idx, cell_style), _p(step_txt, cell_style)])
        story.append(_make_table(ns_rows, [10 * mm, content_width - 10 * mm]))
    else:
        story.append(_p("Review probable indicators in Annex B before acting.", body_style))

    story.append(PageBreak())

    # ==================== MAIN SECTIONS: Who Should Act, Relationships, Timeline, Limitations ====================
    wsa = case["who_should_act"]
    story.append(_p("2. Who Should Act on What (Summary by Recipient)", h2_style))
    rec_rows = [
        [
            _p("Band", hdr_cell_style),
            _p("Recipient", hdr_cell_style),
            _p("Count", hdr_cell_style),
            _p("Top 3 Examples", hdr_cell_style),
            _p("Annex", hdr_cell_style),
        ]
    ]
    rec_bands: list[str] = []
    for row in wsa["summary_by_recipient"]:
        rec_bands.append("High")
        rec_rows.append(
            [
                _band_badge("High", cell_style),
                _p(f"{row['recipient']} ({row['target_summary']})", cell_style),
                _p(row["count"], cell_style),
                _p(", ".join(row.get("top_examples", [])[:3]), cell_style),
                _p(row["annex"], cell_style),
            ]
        )
    for row in wsa["review_summary_by_recipient"]:
        rec_bands.append("Medium")
        rec_rows.append(
            [
                _band_badge("Medium", cell_style),
                _p(f"{row['recipient']} (review before acting: {row['target_summary']})", cell_style),
                _p(row["count"], cell_style),
                _p(", ".join(row.get("top_examples", [])[:3]), cell_style),
                _p(row["annex"], cell_style),
            ]
        )
    if len(rec_rows) > 1:
        story.append(
            _make_table(
                rec_rows,
                [17 * mm, 52 * mm, 13 * mm, content_width - 98 * mm, 16 * mm],
                band_col=0,
                band_values=rec_bands,
            )
        )

    excl_acts = wsa["excluded_from_action"]
    if excl_acts:
        excl_counts = Counter(str(x["type"]) for x in excl_acts)
        excl_desc = ", ".join(f"{cnt} {t}" for t, cnt in sorted(excl_counts.items()))
        story.append(
            Paragraph(
                f"<b>Excluded from automated action ({escape(excl_desc)}):</b> Shared hosting IPs, wildcard certificates, "
                "and bridge-flagged fingerprints are excluded so unrelated legitimate infrastructure is not affected (see Annex C).",
                body_style,
            )
        )

    # Top 15 Relationship Explanations
    story.append(_p("3. Relationship Explanations (Top 15 Strongest Links)", h2_style))
    rel_expls = case["relationship_explanations"]
    ev_by_id = {str(ev["id"]): ev for ev in case.get("evidence", [])}
    if not rel_expls:
        story.append(_p("No active links to explain.", body_style))
    else:
        rel_rows = [
            [
                _p("Band", hdr_cell_style),
                _p("Link", hdr_cell_style),
                _p("Conf", hdr_cell_style),
                _p("Reason & Cited Evidence", hdr_cell_style),
            ]
        ]
        rel_bands: list[str] = []
        for re_item in rel_expls:
            band = str(re_item["confidence_band"])
            rel_bands.append(band)
            first_eid = re_item["evidence_ids"][0] if re_item["evidence_ids"] else None
            first_ev = ev_by_id.get(str(first_eid)) if first_eid else None
            ev_note = (
                f"Sample record {first_ev['id']} ({first_ev['source']}, {first_ev['observed_at']}): {first_ev['description']}"
                if first_ev
                else ""
            )
            detail = f"{re_item['reason']} Evidence: {_fmt_ev_ids(re_item['evidence_ids'], 4)}. {ev_note}"
            rel_rows.append(
                [
                    _band_badge(band, cell_style),
                    _p(f"{re_item['source_value']} -> {re_item['target_value']}", cell_style),
                    _p(f"{re_item['display_confidence']:.2f}", cell_style),
                    _p(detail, cell_style),
                ]
            )
        story.append(
            _make_table(
                rel_rows,
                [17 * mm, 48 * mm, 13 * mm, content_width - 78 * mm],
                band_col=0,
                band_values=rel_bands,
            )
        )

    # Concise Timeline (key milestones, max 12 rows)
    story.append(_p("4. Synthetic Observation Timeline (Key Milestones)", h2_style))
    tl_items = case["timeline"]
    if len(tl_items) > 12:
        step_stride = max(1, len(tl_items) // 11)
        sampled_tl = [tl_items[i] for i in range(0, len(tl_items), step_stride)][:11]
        if tl_items[-1] not in sampled_tl:
            sampled_tl.append(tl_items[-1])
    else:
        sampled_tl = tl_items

    tl_rows = [
        [
            _p("Timestamp (Synthetic)", hdr_cell_style),
            _p("Event", hdr_cell_style),
            _p("Description", hdr_cell_style),
            _p("Evidence", hdr_cell_style),
        ]
    ]
    for ev in sampled_tl:
        tl_rows.append(
            [
                _p(ev["timestamp"], cell_style),
                _p(ev["event_kind"], cell_style),
                _p(ev["description"], cell_style),
                _p(_fmt_ev_ids(ev["evidence_ids"], 2), cell_style),
            ]
        )
    story.append(_make_table(tl_rows, [32 * mm, 30 * mm, content_width - 86 * mm, 24 * mm]))
    if len(tl_items) > len(sampled_tl):
        story.append(
            _p(f"Showing {len(sampled_tl)} milestone events of {len(tl_items)} total (full timeline in JSON).", body_style)
        )

    # Limitations
    story.append(_p("5. Limitations and Uncertainty", h2_style))
    for lim in case["limitations"]:
        story.append(
            Paragraph(
                f"<b>{escape(str(lim['topic']))}:</b> {escape(str(lim['detail']))} "
                f"(Evidence: {escape(_fmt_ev_ids(lim['evidence_ids'], 3))})",
                body_style,
            )
        )

    # ==================== ANNEXES (LAST) ====================
    story.append(PageBreak())
    findings = case["findings"]

    # Annex A: High Confidence (truncated to top 50)
    annex_limit = 50
    story.append(_p("Annex A: Verified Indicators & Recommended Actions (HIGH Confidence)", h2_style))
    high_items = findings["verified_high"]
    if not high_items:
        story.append(_p("None.", body_style))
    else:
        action_by_id = {str(a["indicator_id"]): a for a in wsa["recommended_actions"]}
        a_rows = [
            [
                _p("Band", hdr_cell_style),
                _p("Type", hdr_cell_style),
                _p("Indicator Value", hdr_cell_style),
                _p("Conf", hdr_cell_style),
                _p("Recipient", hdr_cell_style),
                _p("Evidence", hdr_cell_style),
            ]
        ]
        a_bands: list[str] = []
        for it in high_items[:annex_limit]:
            a_bands.append("High")
            rec = action_by_id.get(str(it["id"]), {}).get("recipient", "Investigators")
            a_rows.append(
                [
                    _band_badge("High", cell_style),
                    _p(it["type"], cell_style),
                    _p(it["value"], cell_style),
                    _p(f"{it['display_confidence']:.2f}", cell_style),
                    _p(rec, cell_style),
                    _p(_fmt_ev_ids(it["evidence_ids"], 2), cell_style),
                ]
            )
        story.append(
            _make_table(
                a_rows,
                [16 * mm, 20 * mm, 52 * mm, 12 * mm, content_width - 126 * mm, 26 * mm],
                band_col=0,
                band_values=a_bands,
            )
        )
        if len(high_items) > annex_limit:
            story.append(_p(f"{len(high_items) - annex_limit} more in the JSON.", body_style))

    # Annex B: Medium Confidence (truncated to top 50)
    story.append(_p("Annex B: Probable Indicators — Review Before Acting (MEDIUM Confidence)", h2_style))
    med_items = findings["probable_medium"]
    if not med_items:
        story.append(_p("None.", body_style))
    else:
        b_rows = [
            [
                _p("Band", hdr_cell_style),
                _p("Type", hdr_cell_style),
                _p("Indicator Value", hdr_cell_style),
                _p("Conf", hdr_cell_style),
                _p("Path", hdr_cell_style),
                _p("Evidence", hdr_cell_style),
            ]
        ]
        b_bands: list[str] = []
        for it in med_items[:annex_limit]:
            b_bands.append("Medium")
            b_rows.append(
                [
                    _band_badge("Medium", cell_style),
                    _p(it["type"], cell_style),
                    _p(it["value"], cell_style),
                    _p(f"{it['display_confidence']:.2f}", cell_style),
                    _p(it["display_path"], cell_style),
                    _p(_fmt_ev_ids(it["evidence_ids"], 2), cell_style),
                ]
            )
        story.append(
            _make_table(
                b_rows,
                [17 * mm, 20 * mm, 42 * mm, 12 * mm, content_width - 115 * mm, 24 * mm],
                band_col=0,
                band_values=b_bands,
            )
        )
        if len(med_items) > annex_limit:
            story.append(_p(f"{len(med_items) - annex_limit} more in the JSON.", body_style))

    # Annex C: Weak Hypotheses & Ignored Signals
    story.append(_p("Annex C: Weak Hypotheses (LOW) & Ignored Signals", h2_style))
    low_items = findings["weak_or_ignored"]["low_confidence_indicators"]
    if low_items:
        c_rows = [
            [
                _p("Band", hdr_cell_style),
                _p("Type", hdr_cell_style),
                _p("Indicator Value", hdr_cell_style),
                _p("Conf", hdr_cell_style),
                _p("Note", hdr_cell_style),
                _p("Evidence", hdr_cell_style),
            ]
        ]
        c_bands: list[str] = []
        for it in low_items:
            c_bands.append("Low")
            c_rows.append(
                [
                    _band_badge("Low", cell_style),
                    _p(it["type"], cell_style),
                    _p(it["value"], cell_style),
                    _p(f"{it['display_confidence']:.2f}", cell_style),
                    _p(it.get("note", ""), cell_style),
                    _p(_fmt_ev_ids(it["evidence_ids"], 2), cell_style),
                ]
            )
        story.append(
            _make_table(
                c_rows,
                [16 * mm, 22 * mm, 44 * mm, 12 * mm, content_width - 118 * mm, 24 * mm],
                band_col=0,
                band_values=c_bands,
            )
        )

    suppressed_sigs = findings["weak_or_ignored"]["suppressed_signals"]
    if suppressed_sigs:
        story.append(_p("Ignored / Suppressed Infrastructure Signals (Grouped Summary)", h3_style))
        # Group suppressed signals by (target, target_type, target_value) so Annex C stays concise
        grouped_ig: dict[str, dict[str, object]] = {}
        for ig in suppressed_sigs:
            tgt = str(ig["target"])
            if tgt not in grouped_ig:
                grouped_ig[tgt] = {
                    "target": tgt,
                    "target_type": ig["target_type"],
                    "target_value": ig["target_value"],
                    "relationship": ig["relationship"],
                    "count": 0,
                    "reason": ig["reason"],
                    "evidence_ids": [],
                }
            grouped_ig[tgt]["count"] += 1
            grouped_ig[tgt]["evidence_ids"].extend(ig["evidence_ids"])

        ig_rows = [
            [
                _p("Ignored Hub / Target", hdr_cell_style),
                _p("Edges", hdr_cell_style),
                _p("Reason Not Treated as Proof", hdr_cell_style),
                _p("Evidence", hdr_cell_style),
            ]
        ]
        for g in sorted(grouped_ig.values(), key=lambda x: (-int(x["count"]), str(x["target"]))):
            ig_rows.append(
                [
                    _p(f"{g['target_value']} ({g['target_type']})", cell_style),
                    _p(g["count"], cell_style),
                    _p(g["reason"], cell_style),
                    _p(_fmt_ev_ids(list(dict.fromkeys(g["evidence_ids"])), 2), cell_style),
                ]
            )
        story.append(
            _make_table(
                ig_rows,
                [48 * mm, 13 * mm, content_width - 85 * mm, 24 * mm],
            )
        )

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
