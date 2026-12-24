import os
import sys

from groq import Groq as GroqClient

from src.config import ROUTER_MODEL
from src.generation.prompts import ROUTER_SYSTEM_PROMPT
from src.utils.exception import OrgMindException
from src.utils.logger import logging


def route_query(query: str):
    try:
        client = GroqClient(api_key=os.getenv("GROQ_API_KEY"))
        response = client.chat.completions.create(
            model=ROUTER_MODEL,
            messages=[
                {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
                {"role": "user", "content": query},
            ],
            temperature=0,
            max_tokens=128,
            reasoning_effort="low",
        )
        route = response.choices[0].message.content.strip().lower()
        if route not in {"specific", "broad"}:
            raise ValueError(f"Router returned an invalid route: {route}")
        logging.info("Query routed as: %s", route)
        return route
    except Exception as exc:
        if isinstance(exc, OrgMindException):
            raise
        raise OrgMindException(str(exc), sys)
