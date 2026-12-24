import sys
from concurrent.futures import ThreadPoolExecutor

from src.generation.generator import stream_generator
from src.retrieval.retriever import load_indexes, query_single_doc
from src.retrieval.router import route_query
from src.utils.exception import OrgMindException
from src.utils.logger import logging


def retrieve_answer(query, indexes: list, chat_history: list):
    try:
        route = route_query(query)
        logging.info("Successfully retrieved route, route: %s", route)

        args = [(doc_name, vi, ti, query, route) for doc_name, vi, ti in indexes]
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(query_single_doc, args))

        stream = stream_generator(query, results, chat_history)
        return stream, route
    except Exception as exc:
        raise OrgMindException(str(exc), sys)


def format_answer(query, response, route):
    formatted = (
        f"Query: {query}\n"
        f"Route: [{route.upper()}]\n"
        f"Answer: {response}"
    )
    logging.info("Answer formatted for query: %s", query)
    return formatted


def ask(query, chat_history=None, indexes=None):
    try:
        if not chat_history:
            chat_history = []
        if indexes is None:
            indexes = load_indexes()
        stream, route = retrieve_answer(
            query=query,
            indexes=indexes,
            chat_history=chat_history,
        )
        return stream, route, chat_history
    except Exception as exc:
        raise OrgMindException(str(exc), sys)


if __name__ == "__main__":
    answer1, route1, history = ask("What is the penalty for ethics violation?")
    print(answer1)
    print("---")

    answer1_text = "".join(answer1)
    history.append({"role": "user", "content": "What is the penalty for ethics violation?"})
    history.append({"role": "assistant", "content": answer1_text})

    answer2, route2, history = ask(
        "What happens if it is repeated?",
        chat_history=history,
    )
    print(answer2)
