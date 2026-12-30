import sys
import re

from sentence_transformers import CrossEncoder

from src.config import RERANKER_MODEL
from src.utils.exception import OrgMindException
from src.utils.logger import logging


_reranker_model = None


def _get_reranker_model():
    global _reranker_model
    if _reranker_model is None:
        _reranker_model = CrossEncoder(RERANKER_MODEL)
        logging.info("CrossEncoder reranker loaded: %s", RERANKER_MODEL)
    return _reranker_model


def rerank(question, chunks, top_k=5):
    try:
        if not chunks:
            return []

        model = _get_reranker_model()
        pairs = []
        for chunk in chunks:
            doc_name = chunk.get("doc_name", "") or ""
            doc_name = re.sub(r"^[A-Za-z]_", "", doc_name, count=1)
            heading = chunk.get("heading", "") or ""
            context_parts = [doc_name]
            if heading:
                context_parts.append(heading)
            context_parts.append(chunk["text"])
            pairs.append((question, "\n".join(context_parts)))
        scores = model.predict(pairs)

        reranked = []
        for chunk, rerank_score in zip(chunks, scores):
            reranked_chunk = dict(chunk)
            reranked_chunk["rerank_score"] = float(rerank_score)
            reranked.append(reranked_chunk)

        reranked.sort(
            key=lambda chunk: chunk["rerank_score"],
            reverse=True,
        )
        return reranked[:top_k]
    except Exception as exc:
        logging.error("Failed to rerank retrieved chunks: %s", exc)
        raise OrgMindException(str(exc), sys)
