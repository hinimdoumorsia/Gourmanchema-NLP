from pypdf import PdfReader, PdfWriter
import os

pdf = r"dictionnaire_gulmance.pdf"
output = "pages_decoupees"

os.makedirs(output, exist_ok=True)

reader = PdfReader(pdf)

for i in range(0, len(reader.pages), 2):
    writer = PdfWriter()

    writer.add_page(reader.pages[i])

    if i + 1 < len(reader.pages):
        writer.add_page(reader.pages[i + 1])

    filename = os.path.join(output, f"bloc_{i//2 + 1}.pdf")

    with open(filename, "wb") as f:
        writer.write(f)

print(f"Découpage terminé : {len(reader.pages)} pages → {len(os.listdir(output))} fichiers")