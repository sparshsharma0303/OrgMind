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
