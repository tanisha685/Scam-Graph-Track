"""Deterministic draft takedown email generation for synthetic case files."""

from __future__ import annotations

from collections.abc import Iterable


RECIPIENTS = (
    ("registrar", "abuse@registrar.example", "registrar", ("domain",)),
    ("bank risk desk", "riskdesk@examplebank.example", "bank risk desk", ("upi",)),
    ("telecom operator", "noc@telecom.example", "telecom operator", ("phone",)),
)

FORBIDDEN_INDICATOR_TYPES = {"ip", "cert_fingerprint"}


def _dedupe(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(str(value) for value in values if value))


def build_takedown_drafts(case: dict[str, object]) -> list[dict[str, object]]:
    """Build one review-only draft per recipient group from a case-file dict."""
    indicators = case.get("indicators", [])
    indicator_rows = indicators if isinstance(indicators, list) else []

    indicator_by_id = {
        str(row["id"]): row
        for row in indicator_rows
        if isinstance(row, dict) and row.get("id")
    }

    case_evidence = case.get("evidence", [])
    evidence_rows = case_evidence if isinstance(case_evidence, list) else []
    valid_evidence_ids = {
        str(row["id"])
        for row in evidence_rows
        if isinstance(row, dict) and row.get("id")
    }

    excluded_ids: set[str] = set()
    who_should_act = case.get("who_should_act", {})
    if isinstance(who_should_act, dict):
        excluded = who_should_act.get("excluded_from_action", [])
        if isinstance(excluded, list):
            excluded_ids = {
                str(row["id"])
                for row in excluded
                if isinstance(row, dict) and row.get("id")
            }

    drafts: list[dict[str, object]] = []
    for recipient_type, address, display_name, types in RECIPIENTS:
        selected_rows = [
            row
            for row in indicator_rows
            if isinstance(row, dict)
            and str(row.get("type")) in types
            and str(row.get("id")) not in excluded_ids
            and str(row.get("type")) not in FORBIDDEN_INDICATOR_TYPES
        ]

        selected_ids = _dedupe(str(row["id"]) for row in selected_rows)
        selected_values = _dedupe(str(row["value"]) for row in selected_rows)

        evidence_ids: list[str] = []
        for row in selected_rows:
            evidence_ids.extend(
                str(evidence_id)
                for evidence_id in row.get("evidence_ids", [])
                if isinstance(row.get("evidence_ids", []), list)
                and str(evidence_id) in valid_evidence_ids
            )
        evidence_ids = _dedupe(evidence_ids)[:10]

        listed_indicators = selected_values[:10]
        omitted = max(0, len(selected_values) - len(listed_indicators))
        indicator_lines = "\n".join(f"- {value}" for value in listed_indicators)
        if omitted:
            indicator_lines += f"\n- {omitted} more in the case file"

        case_id = ""
        header = case.get("header", {})
        if isinstance(header, dict):
            case_id = str(header.get("case_id", ""))

        subject = (
            f"DRAFT: Review of likely associated synthetic infrastructure"
            + (f" - {case_id}" if case_id else "")
        )
        body = (
            "DRAFT, for investigator review. Not sent.\n"
            "Based on synthetic data in ScamScope, these indicators are likely associated "
            "with the infrastructure described in this case file. This information is unverified "
            "and is provided for a limited infrastructure review only.\n\n"
            f"Recipient group: {display_name}\n"
            f"Case reference: {case_id or 'Synthetic case file'}\n\n"
            "Indicators:\n"
            f"{indicator_lines or '- No directly targeted indicators in this case file'}\n\n"
            "Evidence IDs:\n"
            + ("\n".join(f"- {evidence_id}" for evidence_id in evidence_ids)
               or "- None listed in the case file")
            + "\n\n"
            "Please review these synthetic indicators and the associated evidence. "
            "No action is requested automatically; please apply your normal review process "
            "and retain the unverified nature of this material."
        )

        drafts.append(
            {
                "recipient_type": recipient_type,
                "address": address,
                "subject": subject,
                "body": body,
                "indicators": listed_indicators,
                "evidence_ids": evidence_ids,
                "status": "DRAFT",
            }
        )

    return drafts
