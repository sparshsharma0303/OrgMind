import os
import sys
from concurrent.futures import ThreadPoolExecutor

from llama_index.core import Settings, StorageContext, load_index_from_storage
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.llms.groq import Groq
from llama_index.vector_stores.faiss import FaissVectorStore

from src.config import EMBEDDING_MODEL, ROUTER_MODEL, STORAGE_DIR
from src.utils.exception import OrgMindException
from src.utils.logger import logging


def load_indexes():
    try:
        Settings.embed_model = HuggingFaceEmbedding(model_name=EMBEDDING_MODEL)
        doc_folders = [folder for folder in STORAGE_DIR.iterdir() if folder.is_dir()]
        if not doc_folders:
            raise Exception("No indexed documents found in storage/")

        indexes = []
        for doc_folder in doc_folders:
            doc_name = doc_folder.name
            vector_store = FaissVectorStore.from_persist_dir(str(doc_folder / "vector"))
            storage_context = StorageContext.from_defaults(
                vector_store=vector_store,
                persist_dir=str(doc_folder / "vector"),
            )
            vector_index = load_index_from_storage(storage_context=storage_context)
            logging.info("Vector index loaded for: %s", doc_name)

            storage_context = StorageContext.from_defaults(persist_dir=str(doc_folder / "tree"))
            tree_index = load_index_from_storage(storage_context=storage_context)
            logging.info("Tree index loaded for: %s", doc_name)
            indexes.append((doc_name, vector_index, tree_index))

        logging.info("Tree and vector indexes loaded successfully")
        return indexes
    except Exception as exc:
        raise OrgMindException(str(exc), sys)


def query_single_doc(args):
    doc_name, vector_index, tree_index, query, route = args
    llm = Groq(
        model=ROUTER_MODEL,
        api_key=os.getenv("GROQ_API_KEY"),
        reasoning_effort="low",
        max_tokens=128,
    )
    Settings.llm = llm
    if route == "specific":
        tree_index._llm = llm
    engine = (
        tree_index.as_query_engine(llm=llm)
        if route == "specific"
        else vector_index.as_query_engine(llm=llm)
    )
    response = engine.query(query)
    return doc_name, str(response), getattr(response, "source_nodes", [])
