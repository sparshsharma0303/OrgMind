import os
import sys

from groq import Groq as GroqClient

from src.config import FUSION_MODEL
from src.generation.prompts import FUSION_SYSTEM_PROMPT, build_user_prompt
from src.utils.exception import OrgMindException


def generate(question, chunks, history=None):
    try:
        client = GroqClient(api_key=os.getenv("GROQ_API_KEY"))
        messages = [{"role": "system", "content": FUSION_SYSTEM_PROMPT}]

        if history:
            messages.extend(history)

        messages.append({
            "role": "user",
            "content": build_user_prompt(question, chunks),
        })

        response = client.chat.completions.create(
            model=FUSION_MODEL,
            messages=messages,
            temperature=0,
            reasoning_effort="low",
            stream=True,
        )

        for event in response:
            delta = event.choices[0].delta.content
            if delta:
                yield delta
    except Exception as exc:
        if isinstance(exc, OrgMindException):
            raise
        raise OrgMindException(str(exc), sys)


def stream_generator(query, results, chat_history):
    yield from generate(query, results, chat_history)
