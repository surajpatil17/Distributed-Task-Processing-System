import random
import time
from datetime import datetime, timezone
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.storage import get_storage_subdir
from app.database import SessionLocal
from app.workers.celery_app import celery_app
from app.workers.tasks.base import (
    mark_completed,
    mark_failure_or_retry,
    mark_progress,
    mark_running,
)

REPORT_STEPS = [
    ("Fetching data", 0.25),
    ("Processing records", 0.50),
    ("Generating charts", 0.75),
    ("Compiling PDF report", 1.0),
]

SECTIONS = {
    "sales": [
        "Executive Summary",
        "Revenue Breakdown",
        "Top Products",
        "Regional Analysis",
        "Forecast",
    ],
    "analytics": [
        "Overview",
        "Traffic Sources",
        "User Behavior",
        "Conversion Funnel",
        "Recommendations",
    ],
    "inventory": [
        "Stock Summary",
        "Low Stock Alerts",
        "Turnover Rates",
        "Supplier Analysis",
        "Reorder Suggestions",
    ],
}


def _render_pdf(
    out_path: Path,
    task_id: str,
    report_type: str,
    date_range: dict,
    filters: dict,
    sections: list[str],
    records_processed: int,
) -> None:
    """Render a real multi-section PDF document using ReportLab."""
    doc = SimpleDocTemplate(str(out_path), pagesize=letter)
    styles = getSampleStyleSheet()
    story = []

    story.append(
        Paragraph(
            f"Distributed Task System - {report_type.title()} Report",
            styles["Title"],
        )
    )
    story.append(Spacer(1, 12))
    story.append(
        Paragraph(
            f"<b>Task ID:</b> {task_id}<br/>"
            f"<b>Generated At (UTC):</b> {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}<br/>"
            f"<b>Date Range:</b> {date_range.get('start', 'N/A')} to {date_range.get('end', 'N/A')}<br/>"
            f"<b>Filters Applied:</b> {filters or 'None'}<br/>"
            f"<b>Records Processed:</b> {records_processed:,}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 18))

    # Summary metrics table
    table_data = [["Section", "Status", "Records Analyzed", "Key Metric"]]
    for idx, section in enumerate(sections, start=1):
        table_data.append(
            [
                section,
                "Verified",
                f"{(records_processed // len(sections)) + idx * 17:,}",
                f"{random.randint(82, 99)}.{random.randint(1, 9)}%",
            ]
        )

    table = Table(table_data, colWidths=[180, 90, 120, 90])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f8fafc")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 18))

    for section in sections:
        story.append(Paragraph(section, styles["Heading2"]))
        story.append(
            Paragraph(
                f"Automated worker analysis for {section.lower()} across {records_processed:,} "
                f"records during {date_range.get('start', 'N/A')} - {date_range.get('end', 'N/A')}.",
                styles["Normal"],
            )
        )
        story.append(Spacer(1, 8))

    doc.build(story)


@celery_app.task(
    bind=True,
    name="tasks.generate_report",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=3,
)
def generate_report(self, task_id: str, payload: dict):
    """
    Real PDF report generation task with multi-step progress updates.

    Payload:
        report_type (str): "sales", "analytics", or "inventory"
        date_range (dict): {"start": "2024-01-01", "end": "2024-01-31"}
        filters (dict): Optional filters to apply
        simulate_failure (bool): Force failure to demonstrate retries
    """
    celery_task_id = self.request.id
    worker_id = self.request.hostname

    mark_running(
        SessionLocal,
        celery_task_id,
        task_id,
        worker_id,
        message=f"Starting {payload.get('report_type', 'analytics')} PDF report",
    )

    try:
        if payload.get("simulate_failure"):
            raise RuntimeError("Simulated report data source timeout")

        report_type = payload.get("report_type", "analytics")
        date_range = payload.get(
            "date_range", {"start": "2026-01-01", "end": "2026-01-31"}
        )
        filters = payload.get("filters", {})

        total_time = 0.0
        for step_name, progress in REPORT_STEPS:
            self.update_state(
                state="PROGRESS",
                meta={
                    "step": step_name,
                    "progress": progress,
                    "percent": int(progress * 100),
                },
            )
            step_time = 0.4
            time.sleep(step_time)
            total_time += step_time
            mark_progress(
                SessionLocal,
                celery_task_id,
                task_id,
                progress=min(95, int(progress * 95)),
                message=step_name,
            )

        report_sections = SECTIONS.get(report_type, SECTIONS["analytics"])
        records_processed = int(payload.get("records_processed", random.randint(2500, 50000)))

        reports_dir = get_storage_subdir("reports")
        out_path = reports_dir / f"{task_id}.pdf"
        _render_pdf(
            out_path=out_path,
            task_id=str(task_id),
            report_type=report_type,
            date_range=date_range,
            filters=filters,
            sections=report_sections,
            records_processed=records_processed,
        )

        file_size_kb = round(out_path.stat().st_size / 1024, 2)
        rel_path = f"reports/{out_path.name}"

        result = {
            "status": "generated",
            "report_type": report_type,
            "date_range": date_range,
            "filters_applied": filters,
            "file_format": "pdf",
            "output_file": rel_path,
            "file_size_kb": file_size_kb,
            "sections": report_sections,
            "records_processed": records_processed,
            "processing_time_seconds": round(total_time, 2),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

        mark_completed(
            SessionLocal,
            celery_task_id,
            task_id,
            result=result,
            output_file_path=rel_path,
            message=f"PDF report generated ({file_size_kb} KB)",
        )
        return result

    except Exception as exc:
        retry_count = self.request.retries if isinstance(self.request.retries, int) else 0
        max_retries = self.max_retries if isinstance(self.max_retries, int) else 3
        mark_failure_or_retry(
            SessionLocal, celery_task_id, task_id, exc, retry_count, max_retries
        )
        raise
