import re
import sys

from rank_bm25 import BM25Okapi

from src.utils.exception import OrgMindException
from src.utils.logger import logging


TOKEN_PATTERN = re.compile(r"\w+")
_bm25 = None
_bm25_nodes = []


def _tokenize(text):
    return TOKEN_PATTERN.findall((text or "").lower())


def build_bm25(index):
    global _bm25, _bm25_nodes
    if _bm25 is not None:
        return _bm25

    try:
        nodes = list(index.docstore.docs.values())
        corpus = []
        for node in nodes:
            metadata = node.metadata
            doc_name = metadata.get("doc_name", "") or ""
            heading = metadata.get("heading", "") or ""
            text = node.get_content()
            search_text = f"{doc_name} {heading} {text}"
            corpus.append(_tokenize(search_text))

        _bm25_nodes = nodes
        _bm25 = BM25Okapi(corpus)
        logging.info("BM25 index built from %d nodes", len(nodes))
        return _bm25
    except Exception as exc:
        logging.error("Failed to build BM25 index: %s", exc)
        raise OrgMindException(str(exc), sys)


def search(question, top_k=20):
    try:
        from src.retrieval.retriever import _load_retrieval_index

        index = _load_retrieval_index()
        bm25 = build_bm25(index)
        scores = bm25.get_scores(_tokenize(question))
        ranked_positions = sorted(
            range(len(_bm25_nodes)),
            key=lambda position: scores[position],
            reverse=True,
        )[:top_k]

        results = []
        for position in ranked_positions:
            node = _bm25_nodes[position]
            metadata = node.metadata
            results.append({
                "text": node.get_content(),
                "doc_name": metadata.get("doc_name"),
                "page": metadata.get("page"),
                "heading": metadata.get("heading", "") or "",
                "node_id": node.node_id,
                "score": float(scores[position]),
            })

        return results
    except Exception as exc:
        logging.error("Failed to search BM25 index: %s", exc)
        raise OrgMindException(str(exc), sys)
