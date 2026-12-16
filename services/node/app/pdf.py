"""Privacy compliance report (PDF) for a hospital administrator."""

from __future__ import annotations

import io
from datetime import UTC, datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

GREEN = colors.HexColor("#1E5B45")
BORDER = colors.HexColor("#E4E0D8")


def build_report(node: str, rounds: tuple[int | None, int | None], summary: dict, rows: list[dict],
                 privacy: dict, mia: dict | None) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"RadioFed privacy report - {node}")
    st = getSampleStyleSheet()
    h = st["Heading1"]
    h.textColor = GREEN
    story = [
        Paragraph(f"RadioFed privacy compliance report: {node}", h),
        Paragraph(f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. Rounds {rounds[0] or 'first'} to {rounds[1] or 'latest'}.", st["Normal"]),
        Spacer(1, 12),
        Paragraph("1. Outbound traffic", st["Heading2"]),
        Paragraph(
            f"Payloads sent: <b>{summary['sent']}</b> ({summary['bytes'] / 1e6:.1f} MB). "
            f"Model updates: {summary['by_kind'].get('model_update', 0)}; evaluation metrics: "
            f"{summary['by_kind'].get('evaluation_metrics', 0)}. "
            f"<b>Image, DICOM or patient-identifier payloads: {summary['image_payloads']}</b>. "
            f"Blocked by the outbound guard: {summary['blocked']}.", st["Normal"]),
        Spacer(1, 8),
    ]
    table = [["Time (UTC)", "Type", "Round", "Bytes", "SHA-256 (prefix)", "Status"]]
    for r in rows[:60]:
        table.append([r["ts"][:19], r["kind"], str(r["round"] or "-"), f"{r['bytes']:,}", r["sha256"][:16], r["status"]])
    t = Table(table, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 7.5),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F7F5F1")),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
    ]))
    story += [t, Spacer(1, 12), Paragraph("2. Differential privacy", st["Heading2"])]
    if privacy.get("enabled"):
        story.append(Paragraph(
            f"Update-level DP (clip + Gaussian noise, RDP accounting). Noise multiplier {privacy['sigma']}, "
            f"rounds released {privacy['rounds_released']}, epsilon spent <b>{privacy['eps_spent']:.2f}</b> "
            f"of budget {privacy['eps_budget']} (delta 1e-5).", st["Normal"]))
    else:
        story.append(Paragraph("DP noise was not enabled for the rounds in this period; no formal epsilon guarantee applies. "
                               "Only model updates left the site (see section 1).", st["Normal"]))
    story += [Spacer(1, 12), Paragraph("3. Membership-inference test", st["Heading2"])]
    if mia and mia.get("attack_auc") is not None:
        story.append(Paragraph(
            f"Loss-threshold attack AUC: <b>{mia['attack_auc']:.3f}</b> ({mia.get('verdict', '')}) on "
            f"{mia['members']} member and {mia['non_members']} non-member images. 0.5 = attacker no better than chance.",
            st["Normal"]))
    else:
        story.append(Paragraph("Not run in this period.", st["Normal"]))
    story += [Spacer(1, 18), Paragraph(
        "RadioFed is a clinical decision-support tool. Final diagnosis rests with a qualified clinician.", st["Italic"])]
    doc.build(story)
    return buf.getvalue()
