import sys
import unicodedata
from pathlib import Path
import re
import sys
import fitz
from llama_index.core import SimpleDirectoryReader

from src.utils.exception import OrgMindException
from src.utils.logger import logging
HEADER = re.compile(r"AIESEC (in )?India Compendium\s*[–-]")


def validate_pdf(file_path):
    path = Path(file_path)
    if path.exists():
        logging.info("File exists: %s", file_path)
    else:
        logging.error("PDF not found: %s", file_path)
        return False

    if path.suffix.lower() == ".pdf":
        logging.info("Valid PDF file: %s", file_path)
        return True

    logging.error("Not a PDF file: %s", file_path)
    return False


def load_document(file_path: str):
    if not validate_pdf(file_path):
        logging.error("Document validation failed: %s", file_path)
        return None

    try:
        return SimpleDirectoryReader(input_files=[file_path]).load_data()
    except Exception as exc:
        raise OrgMindException(str(exc), sys)


def load_pages(docs_dir):
    pdf_files = sorted(Path(docs_dir).glob("*.pdf"))
    if not pdf_files:
        try:
            raise ValueError("No PDF files found in docs_dir")
        except Exception as exc:
            raise OrgMindException(str(exc), sys)

    pages = []
    for pdf_path in pdf_files:
        doc_name = pdf_path.stem.removesuffix(".docx")
        pdf_pages = []
        pdf_had_text = False
        try:
            with fitz.open(pdf_path) as document:
                for page_number, page in enumerate(document, start=1):
                    text = page.get_text(sort=True)
                    text = unicodedata.normalize("NFKC", text)
                    text = text.replace("\u200b", " ")

                    cleaned_lines = [
                        line
                        for line in text.splitlines()
                        if not HEADER.search(line)
                    ]
                    cleaned_text = "\n".join(cleaned_lines).strip()

                    if cleaned_text:
                        pdf_had_text = True
                        pdf_pages.append({
                            "text": cleaned_text,
                            "doc_name": doc_name,
                            "page": page_number,
                        })
        except Exception as exc:
            logging.error("Could not process PDF %s: %s", pdf_path.name, exc)
            continue
        pages.extend(pdf_pages)
        if not pdf_had_text:
            logging.warning("PDF yielded no text on any page: %s", pdf_path.name)

    return pages

