import json
import sys

from flask import Flask, Response, jsonify, render_template, request, send_from_directory

from src.config import DOCS_DIR
from src.pipeline import ask
from src.utils.exception import OrgMindException
from src.utils.logger import logging


app = Flask(__name__)


def document_list():
    if not DOCS_DIR.exists():
        return []

    documents = []
    for pdf_path in sorted(DOCS_DIR.glob("*.pdf"), key=lambda path: path.name.lower()):
        doc_name = pdf_path.stem
        if doc_name.lower().endswith(".docx"):
            doc_name = doc_name[:-5].strip()
        doc_name = doc_name.strip()
        documents.append({
            "doc_name": doc_name,
            "filename": pdf_path.name,
        })
    return documents


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/documents")
def api_documents():
    return jsonify(document_list())


@app.get("/docs/<path:filename>")
def serve_document(filename):
    allowed = {document["filename"] for document in document_list()}
    if filename not in allowed:
        return jsonify({"error": "Document not found"}), 404
    return send_from_directory(
        DOCS_DIR,
        filename,
        mimetype="application/pdf",
        as_attachment=False,
    )


def short_error_message(exc):
    logging.error("Chat request failed: %s", exc)
    message = "Unable to answer right now. Please try again."
    if isinstance(exc, OrgMindException):
        message = "Unable to answer right now. Please try again."
    return message


@app.post("/api/chat")
def api_chat():
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid request"}), 400

        question = payload.get("question")
        if not isinstance(question, str) or not question.strip():
            return jsonify({"error": "Question is required"}), 400
        question = question.strip()
        if len(question) > 500:
            return jsonify({"error": "Question must be 500 characters or fewer"}), 400

        history = payload.get("history", [])
        if not isinstance(history, list):
            return jsonify({"error": "History must be a list"}), 400

        cleaned_history = []
        for item in history[-6:]:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = item.get("content")
            if role not in ("user", "assistant"):
                continue
            if not isinstance(content, str):
                continue
            cleaned_history.append({"role": role, "content": content})

        stream, chunks = ask(question, chat_history=cleaned_history)

        filename_by_doc_name = {
            document["doc_name"]: document["filename"]
            for document in document_list()
        }
        sources = []
        seen_sources = set()
        for chunk in chunks:
            doc_name = chunk.get("doc_name") or "Unknown document"
            page = chunk.get("page")
            filename = filename_by_doc_name.get(doc_name)
            key = (doc_name, page, filename)
            if filename and key not in seen_sources:
                seen_sources.add(key)
                sources.append({
                    "doc_name": doc_name,
                    "page": page,
                    "filename": filename,
                })

        def event_stream():
            try:
                yield json.dumps({"type": "sources", "sources": sources}) + "\n"
                for text_piece in stream:
                    if not isinstance(text_piece, str):
                        continue
                    yield json.dumps({
                        "type": "token",
                        "text": text_piece,
                    }, ensure_ascii=False) + "\n"
                yield json.dumps({"type": "done"}) + "\n"
            except GeneratorExit:
                return
            except Exception as exc:
                logging.error("Streaming chat failed: %s", exc)
                yield json.dumps({
                    "type": "error",
                    "message": "Unable to answer right now. Please try again.",
                }) + "\n"

        return Response(
            event_stream(),
            mimetype="application/x-ndjson",
            headers={"X-Accel-Buffering": "no"},
        )
    except Exception as exc:
        return jsonify({"error": short_error_message(exc)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
