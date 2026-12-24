import os
import sys
from pathlib import Path

import faiss
from llama_index.core import Settings, StorageContext, TreeIndex, VectorStoreIndex
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.llms.groq import Groq
from llama_index.vector_stores.faiss import FaissVectorStore

from src.config import EMBEDDING_DIMENSION, EMBEDDING_MODEL, ROUTER_MODEL, STORAGE_DIR
from src.ingestion.loader import load_document
from src.utils.exception import OrgMindException
from src.utils.logger import logging


def build_vector_index(documents):
    Settings.embed_model = HuggingFaceEmbedding(model_name=EMBEDDING_MODEL)
    Settings.llm = None
    faiss_index = faiss.IndexFlatL2(EMBEDDING_DIMENSION)
    vector_store = FaissVectorStore(faiss_index=faiss_index)
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    index = VectorStoreIndex.from_documents(documents, storage_context=storage_context)
    logging.info("Vector index built successfully")
    return index


def build_tree_index(documents: list):
    Settings.llm = Groq(
        model=ROUTER_MODEL,
        api_key=os.getenv("GROQ_API_KEY"),
        reasoning_effort="low",
        max_tokens=128,
    )
    index = TreeIndex.from_documents(documents)
    logging.info("Tree index built successfully")
    return index


def save_indexes(vector_index, tree_index, doc_name: str):
    try:
        vector_index.storage_context.persist(persist_dir=str(STORAGE_DIR / doc_name / "vector"))
        tree_index.storage_context.persist(persist_dir=str(STORAGE_DIR / doc_name / "tree"))
        logging.info("Indexes saved to disk")
    except Exception as exc:
        raise OrgMindException(str(exc), sys)


def index_document(file_paths: list):
    for file_path in file_paths:
        documents = load_document(file_path=file_path)
        if documents is None:
            continue
        vector_index = build_vector_index(documents)
        tree_index = build_tree_index(documents)
        doc_name = Path(file_path).stem.replace(" ", "_")
        save_indexes(vector_index=vector_index, tree_index=tree_index, doc_name=doc_name)
