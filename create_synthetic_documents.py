from docx import Document
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

content = [
    "SYNTHETIC LABORATORY REPORT",
    "",
    "Patient Reference: PAT-SYN-005",
    "",
    "Test: HbA1c",
    "Result: 7.2 percent",
    "Reference Range: 4.0 - 5.6 percent",
    "",
    "This synthetic laboratory report is",
    "intended exclusively for software testing."
]

# Generate DOCX
doc = Document()

for line in content:
    doc.add_paragraph(line)

doc.save("synthetic-laboratory-report.docx")

# Generate PDF with selectable text
pdf = canvas.Canvas(
    "synthetic-laboratory-report.pdf",
    pagesize=letter
)

text = pdf.beginText(50, 750)
text.setFont("Helvetica", 11)

for line in content:
    text.textLine(line)

pdf.drawText(text)
pdf.save()

print("Synthetic DOCX and PDF documents created successfully.")
