import re
import sys

import faiss
from llama_index.core import Document, Settings, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.vector_stores.faiss import FaissVectorStore

from src.config import (
    DOCS_DIR,
    EMBEDDING_DIMENSION,
    EMBEDDING_MODEL,
    STORAGE_DIR,
)
from src.ingestion.loader import load_pages
from src.utils.exception import OrgMindException
from src.utils.logger import logging


HEADING_PATTERN = re.compile(r"^\d+(?:\.\d+)?\.\s+.+$")


def _is_heading(line):
    line = line.strip()
    return (
        len(line) < 80
        and HEADING_PATTERN.match(line)
        and not line.endswith((".", ";", ","))
    )


def _set_node_headings(nodes, records):
    page_text = {
        (record["doc_name"], record["page"]): record["text"]
        for record in records
    }
    current_doc_name = None
    current_heading = ""

    for node in nodes:
        metadata = node.metadata
        doc_name = metadata.get("doc_name")

        if doc_name != current_doc_name:
            current_doc_name = doc_name
            current_heading = ""

        heading = ""
        page = metadata.get("page")
        start_char_idx = getattr(node, "start_char_idx", None)
        text = page_text.get((doc_name, page), "")

        if text and isinstance(start_char_idx, int):
            line_offset = 0
            for line in text.splitlines():
                if line_offset >= start_char_idx:
                    break
                if _is_heading(line):
                    heading = line.strip()
                line_offset += len(line) + 1

        if heading:
            current_heading = heading

        if not heading:
            node_text = node.get_content()
            first_line = node_text.splitlines()[0].strip() if node_text.splitlines() else ""
            if _is_heading(first_line):
                heading = first_line
                current_heading = heading

        node.metadata["heading"] = current_heading
        node.excluded_embed_metadata_keys = list(
            node.excluded_embed_metadata_keys
        )
        if "heading" not in node.excluded_embed_metadata_keys:
            node.excluded_embed_metadata_keys.append("heading")
        node.excluded_llm_metadata_keys = list(
            node.excluded_llm_metadata_keys
        )
        if "heading" not in node.excluded_llm_metadata_keys:
            node.excluded_llm_metadata_keys.append("heading")


def build_index():
    try:
        records = load_pages(DOCS_DIR)

        documents = [
            Document(
                text=record["text"],
                metadata={
                    "doc_name": record["doc_name"],
                    "page": record["page"],
                },
            )
            for record in records
        ]

        Settings.embed_model = HuggingFaceEmbedding(model_name=EMBEDDING_MODEL)

        splitter = SentenceSplitter(chunk_size=350, chunk_overlap=50)
        nodes = splitter.get_nodes_from_documents(documents)
        _set_node_headings(nodes, records)

        faiss_index = faiss.IndexFlatL2(EMBEDDING_DIMENSION)
        vector_store = FaissVectorStore(faiss_index=faiss_index)
        storage_context = StorageContext.from_defaults(vector_store=vector_store)

        index = VectorStoreIndex(
            nodes,
            storage_context=storage_context,
        )

        persist_dir = STORAGE_DIR / "aiesec"
        persist_dir.mkdir(parents=True, exist_ok=True)
        index.storage_context.persist(persist_dir=str(persist_dir))

        unique_document_count = len(
            {record["doc_name"] for record in records}
        )
        chunk_count = len(nodes)
        message = (
            f"Indexed {unique_document_count} unique documents "
            f"into {chunk_count} chunks"
        )
        print(message)
        logging.info(message)

        return index
    except Exception as exc:
        logging.error("Failed to build index: %s", exc)
        raise OrgMindException(str(exc), sys)


if __name__ == "__main__":
    build_index()
