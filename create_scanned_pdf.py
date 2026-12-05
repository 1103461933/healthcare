from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter

# Create a synthetic scanned-document image
image = Image.new("RGB", (1700, 2200), "white")
draw = ImageDraw.Draw(image)

font_path = "C:/Windows/Fonts/arial.ttf"
title_font = ImageFont.truetype(font_path, 58)
body_font = ImageFont.truetype(font_path, 43)

lines = [
    ("SYNTHETIC LABORATORY REPORT", title_font),
    ("", body_font),
    ("Patient Reference: PAT-SYN-005", body_font),
    ("", body_font),
    ("Laboratory Test Results", title_font),
    ("", body_font),
    ("Test: HbA1c", body_font),
    ("Result: 7.2 percent", body_font),
    ("Reference Range: 4.0 - 5.6 percent", body_font),
    ("", body_font),
    ("Medication: Metformin", body_font),
    ("Dosage: 500 mg twice daily", body_font),
    ("", body_font),
    ("This is a synthetic document", body_font),
    ("created exclusively for software testing.", body_font),
]

y = 180

for text, font in lines:
    draw.text((130, y), text, fill="black", font=font)
    y += 125

image.save("synthetic-scanned-laboratory-report.png")

# Embed the image into a PDF (no selectable text)
pdf = canvas.Canvas(
    "synthetic-scanned-laboratory-report.pdf",
    pagesize=letter
)

pdf.drawImage(
    "synthetic-scanned-laboratory-report.png",
    0, 0,
    width=letter[0],
    height=letter[1]
)

pdf.save()

print("Synthetic scanned PDF created successfully.")
