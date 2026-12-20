"""Local document extraction. Images use an installed Tesseract executable."""
from io import BytesIO
from pathlib import Path


def extract_text(name: str, data: bytes) -> str:
    suffix = Path(name).suffix.lower()
    if suffix in {'.txt', '.md', '.csv'}:
        return data.decode('utf-8-sig')
    if suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise ValueError('Password-protected PDFs are not supported.')
        return '\n\n'.join(page.extract_text() or '' for page in reader.pages)
    if suffix == '.docx':
        from docx import Document
        document = Document(BytesIO(data))
        paragraphs = [p.text for p in document.paragraphs]
        rows = [' | '.join(cell.text for cell in row.cells)
                for table in document.tables for row in table.rows]
        return '\n'.join(paragraphs + rows)
    if suffix in {'.png', '.jpg', '.jpeg', '.webp', '.tiff'}:
        from PIL import Image
        import pytesseract
        try:
            with Image.open(BytesIO(data)) as image:
                return pytesseract.image_to_string(image, timeout=180)
        except pytesseract.TesseractNotFoundError as exc:
            raise ValueError('Image OCR requires Tesseract on the worker PATH. Install it or use the Docker deployment.') from exc
    raise ValueError(f'Unsupported file type: {suffix}')


def token_blocks(tokenizer, texts, block_size):
    """Keep document boundaries and mask only actual padding, not EOS tokens."""
    blocks = []
    for text in texts:
        ids = tokenizer.encode(text, add_special_tokens=False)
        if tokenizer.eos_token_id is not None:
            ids.append(tokenizer.eos_token_id)
        for start in range(0, len(ids), block_size):
            chunk = ids[start:start + block_size]
            if len(chunk) < 2:
                continue
            padding = block_size - len(chunk)
            blocks.append({
                'input_ids': chunk + [tokenizer.pad_token_id] * padding,
                'attention_mask': [1] * len(chunk) + [0] * padding,
                'labels': chunk + [-100] * padding,
            })
    return blocks
