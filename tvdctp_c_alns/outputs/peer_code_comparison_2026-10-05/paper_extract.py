"""Read supplied paper and save page-indexed evidence for this local audit."""
import json
from pathlib import Path
from pypdf import PdfReader
import pypdfium2 as pdfium

folder = Path(__file__).resolve().parent
source = folder.parent.parent / '1-s2.0-S136655452600373X-main.pdf'
reader = PdfReader(source)
selected = list(range(7, 21)) + [21, 32]
(folder / 'paper_page_evidence.json').write_text(
    json.dumps({str(page): reader.pages[page-1].extract_text() for page in selected},
               ensure_ascii=False, indent=2), encoding='utf-8')
document = pdfium.PdfDocument(str(source))
for number in (8, 17, 19, 32):
    page = document[number-1]
    bitmap = page.render(scale=1.5)
    bitmap.to_pil().save(folder / f'paper_page_{number}.png')
    bitmap.close()
    page.close()
document.close()
print('Extracted selected pages; rendered pages 8,17,19,32.')
