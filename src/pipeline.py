import sys

from src.generation.generator import generate
from src.retrieval.retriever import retrieve_hybrid
from src.utils.exception import OrgMindException


def ask(question, chat_history=None):
    try:
        chunks = retrieve_hybrid(question, top_k=5)
        stream = generate(question, chunks, history=chat_history)
        return stream, chunks
    except Exception as exc:
        raise OrgMindException(str(exc), sys)
