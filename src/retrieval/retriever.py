import os
import sys
from concurrent.futures import ThreadPoolExecutor

from llama_index.core import Settings, StorageContext, load_index_from_storage
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.llms.groq import Groq
from llama_index.vector_stores.faiss import FaissVectorStore

from src.config import DOCS_DIR, EMBEDDING_MODEL, ROUTER_MODEL, STORAGE_DIR
from src.retrieval.bm25 import search as bm25_search
from src.retrieval.reranker import rerank
from src.ingestion.loader import load_pages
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


_retrieval_index = None
_page_text_by_reference = None


def _load_retrieval_index():
    global _retrieval_index
    if _retrieval_index is None:
        persist_dir = STORAGE_DIR / "aiesec"
        Settings.embed_model = HuggingFaceEmbedding(model_name=EMBEDDING_MODEL)
        vector_store = FaissVectorStore.from_persist_dir(str(persist_dir))
        storage_context = StorageContext.from_defaults(
            vector_store=vector_store,
            persist_dir=str(persist_dir),
        )
        _retrieval_index = load_index_from_storage(
            storage_context=storage_context
        )
        logging.info("AIESEC retrieval index loaded from: %s", persist_dir)
    return _retrieval_index


def retrieve(question, top_k=6):
    try:
        index = _load_retrieval_index()
        nodes = index.as_retriever(similarity_top_k=top_k).retrieve(question)

        results = []
        for node in nodes:
            text = node.node.get_content()
            metadata = node.node.metadata
            results.append({
                "text": text,
                "doc_name": metadata.get("doc_name"),
                "page": metadata.get("page"),
                "heading": metadata.get("heading", "") or "",
                "node_id": node.node.node_id,
                "score": node.score,
            })

        logging.info(
            "Retrieved %d chunks for question (top_k=%d)",
            len(results),
            top_k,
        )
        return results
    except Exception as exc:
        logging.error("Failed to retrieve from the AIESEC index: %s", exc)
        raise OrgMindException(str(exc), sys)


def retrieve_reranked(question, top_k=5, candidates=20):
    chunks = retrieve(question, top_k=candidates)
    return rerank(question, chunks, top_k=top_k)


def retrieve_hybrid(question, top_k=5, candidates=20):
    fused_candidates = _hybrid_candidates(question, candidate_count=candidates)
    return rerank(question, fused_candidates, top_k=top_k)


def _hybrid_candidates(question, candidate_count=20):
    faiss_results = retrieve(question, top_k=candidate_count)
    bm25_results = bm25_search(question, top_k=candidate_count)

    fused = {}
    for rank, chunk in enumerate(faiss_results, start=1):
        node_id = chunk["node_id"]
        if node_id not in fused:
            fused[node_id] = {"chunk": dict(chunk), "rrf_score": 0.0}
        fused[node_id]["rrf_score"] += 1.0 / (60 + rank)

    for rank, chunk in enumerate(bm25_results, start=1):
        node_id = chunk["node_id"]
        if node_id not in fused:
            fused[node_id] = {"chunk": dict(chunk), "rrf_score": 0.0}
        else:
            for key, value in chunk.items():
                if key not in fused[node_id]["chunk"] or not fused[node_id]["chunk"][key]:
                    fused[node_id]["chunk"][key] = value
        fused[node_id]["rrf_score"] += 1.0 / (60 + rank)

    candidates = []
    for node_id, entry in fused.items():
        chunk = dict(entry["chunk"])
        chunk["node_id"] = node_id
        chunk["rrf_score"] = entry["rrf_score"]
        candidates.append(chunk)

    candidates.sort(
        key=lambda chunk: chunk["rrf_score"],
        reverse=True,
    )
    return candidates[:candidate_count]


def _get_page_text_by_reference():
    global _page_text_by_reference
    if _page_text_by_reference is None:
        _page_text_by_reference = {
            (record["doc_name"], record["page"]): record["text"]
            for record in load_pages(DOCS_DIR)
        }
        logging.info(
            "Loaded %d full pages for page-level retrieval",
            len(_page_text_by_reference),
        )
    return _page_text_by_reference


def retrieve_pages(question, top_k=5, candidates=20):
    fused_candidates = _hybrid_candidates(question, candidate_count=candidates)
    reranked_chunks = rerank(question, fused_candidates, top_k=candidates)
    page_text = _get_page_text_by_reference()

    page_results = []
    seen_pages = set()
    for chunk in reranked_chunks:
        reference = (chunk.get("doc_name"), chunk.get("page"))
        if reference in seen_pages:
            continue
        seen_pages.add(reference)

        page_chunk = dict(chunk)
        page_chunk["text"] = page_text.get(reference, chunk.get("text", "") or "")
        page_results.append(page_chunk)
        if len(page_results) >= top_k:
            break

    return page_results
