import os
import sys

from groq import Groq as GroqClient

from src.config import FUSION_MODEL
from src.generation.prompts import FUSION_SYSTEM_PROMPT
from src.utils.exception import OrgMindException


def fusion_answer(query, results, chat_history):
    client = GroqClient(api_key=os.getenv("GROQ_API_KEY"))
    messages = [{"role": "system", "content": FUSION_SYSTEM_PROMPT}]
    if chat_history:
        messages.extend(chat_history)

    answer_text = "\n\n".join(
        f"[{doc_name}]: {answer}" for doc_name, answer, _ in results
    )
    messages.append({
        "role": "user",
        "content": f"Query: {query}\n\nAnswers from documents:\n{answer_text}",
    })

    return client.chat.completions.create(
        model=FUSION_MODEL,
        messages=messages,
        temperature=0,
        stream=True,
    )


def stream_generator(query, results, chat_history):
    try:
        fusion_response = fusion_answer(query, results, chat_history)
        for chunk in fusion_response:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
    except Exception as exc:
        raise OrgMindException(str(exc), sys)
