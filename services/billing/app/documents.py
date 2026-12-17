"""Invoice PDF: rendering and storage (Blob Storage on Azure, a volume in local development)."""
import os
from functools import lru_cache
from pathlib import Path

from fpdf import FPDF

LOCAL_DIR = Path(os.environ.get("DOCUMENT_DIR", "/tmp/documents"))
CONTAINER = os.environ.get("BLOB_CONTAINER", "invoices")


def render(invoice, charges) -> bytes:
    """The patient is identified by id only."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "CityCare Multi-Specialty Hospital", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    for line in (f"Invoice {invoice.id}", f"Patient {invoice.patient_id}",
                 f"Date {invoice.created_at:%d %b %Y}", f"Type {invoice.type.upper()}"):
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    with pdf.table(col_widths=(90, 20, 35, 35), text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT")) as table:
        table.row(("Item", "Qty", "Rate (INR)", "Amount (INR)"))
        for c in charges:
            table.row((c.description.encode("latin-1", "replace").decode("latin-1"), str(c.quantity),
                       f"{c.unit_price:,.2f}", f"{c.amount:,.2f}"))
        table.row(("Total", "", "", f"{invoice.total:,.2f}"))
    pdf.ln(4)
    pdf.cell(0, 6, "Synthetic data for training use only.")
    return bytes(pdf.output())


@lru_cache
def _container():
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient

    service = BlobServiceClient(os.environ["BLOB_ACCOUNT_URL"], DefaultAzureCredential())
    return service.get_container_client(CONTAINER)


def save(name: str, content: bytes) -> None:
    if os.environ.get("BLOB_ACCOUNT_URL"):
        _container().upload_blob(name, content, overwrite=True, timeout=10)
    else:
        LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        (LOCAL_DIR / name).write_bytes(content)


def read(name: str) -> bytes | None:
    if os.environ.get("BLOB_ACCOUNT_URL"):
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return _container().download_blob(name, timeout=10).readall()
        except ResourceNotFoundError:
            return None
    path = LOCAL_DIR / name
    return path.read_bytes() if path.exists() else None
