import os
import re
import uuid
import io
from pathlib import Path

from flask import Flask, request, jsonify, render_template, session
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from pypdf import PdfReader
from transformers import pipeline

# Local extractive QA model — picks an answer span from supplied context.
# Cannot produce text outside the provided context => no hallucination beyond dataset.
print("Loading local QA model (first run downloads ~260MB)…")
QA_MODEL = pipeline(
    "question-answering",
    model="distilbert-base-cased-distilled-squad",
    tokenizer="distilbert-base-cased-distilled-squad",
)
print("Model ready.")

BASE_DIR = Path(__file__).parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.secret_key = "local-chatbot-secret-key-change-me"
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 MB

# In-memory store: session_id -> {"chunks": [...], "vectorizer": ..., "matrix": ..., "filename": ...}
STORE = {}

ALLOWED_EXT = {".txt", ".csv", ".pdf", ".md", ".json"}


def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        reader = PdfReader(str(path))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == ".csv":
        df = pd.read_csv(path)
        # Turn each row into a sentence: "col1: v1 | col2: v2 ..."
        lines = []
        for _, row in df.iterrows():
            parts = [f"{c}: {row[c]}" for c in df.columns if pd.notna(row[c])]
            lines.append(" | ".join(parts))
        return "\n".join(lines)
    return path.read_text(encoding="utf-8", errors="ignore")


def chunk_text(text: str, size: int = 500, overlap: int = 80):
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    # Split first by line, then aggregate to target size
    raw_lines = [l.strip() for l in text.split("\n") if l.strip()]
    if len(raw_lines) <= 1:
        # Word-based chunking
        words = text.split()
        chunks = []
        step = max(1, size - overlap)
        for i in range(0, len(words), step):
            chunks.append(" ".join(words[i : i + size]))
        return chunks
    # Line-based chunking for structured (CSV) content
    chunks, buf = [], ""
    for line in raw_lines:
        if len(buf) + len(line) + 1 > size and buf:
            chunks.append(buf)
            buf = line
        else:
            buf = (buf + " " + line).strip()
    if buf:
        chunks.append(buf)
    return chunks


def get_sid() -> str:
    if "sid" not in session:
        session["sid"] = uuid.uuid4().hex
    return session["sid"]


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Empty filename"}), 400
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        return jsonify({"error": f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_EXT))}"}), 400

    sid = get_sid()
    safe_name = f"{sid}_{Path(f.filename).name}"
    path = UPLOAD_DIR / safe_name
    f.save(path)

    try:
        text = extract_text(path)
    except Exception as e:
        return jsonify({"error": f"Failed to read file: {e}"}), 400

    chunks = chunk_text(text)
    if not chunks:
        return jsonify({"error": "No readable content found in the file."}), 400

    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=20000)
    matrix = vectorizer.fit_transform(chunks)

    STORE[sid] = {
        "chunks": chunks,
        "vectorizer": vectorizer,
        "matrix": matrix,
        "filename": f.filename,
    }
    return jsonify({
        "ok": True,
        "filename": f.filename,
        "chunks": len(chunks),
        "preview": (text[:400] + ("…" if len(text) > 400 else "")),
    })


def answer_from_chunks(query: str, store_entry, top_k: int = 4, min_sim: float = 0.05,
                       min_qa_score: float = 0.05):
    vec = store_entry["vectorizer"].transform([query])
    sims = cosine_similarity(vec, store_entry["matrix"])[0]
    order = np.argsort(-sims)[:top_k]
    top = [(int(i), float(sims[i])) for i in order if sims[i] >= min_sim]
    if not top:
        return {
            "answer": "I couldn't find anything relevant in the uploaded dataset for that question.",
            "sources": [],
            "grounded": False,
        }

    # Concatenate top chunks as context for the QA model.
    context = "\n\n".join(store_entry["chunks"][i] for i, _ in top)
    # distilbert-squad has a 512-token window; truncate context defensively.
    context = context[:3500]

    try:
        qa = QA_MODEL(question=query, context=context, handle_impossible_answer=True)
    except Exception as e:
        qa = {"answer": "", "score": 0.0, "error": str(e)}

    answer_text = (qa.get("answer") or "").strip()
    qa_score = float(qa.get("score") or 0.0)

    if not answer_text or qa_score < min_qa_score:
        return {
            "answer": "I couldn't confidently find that in the uploaded dataset.",
            "sources": [
                {"rank": r + 1, "score": round(s, 3), "text": store_entry["chunks"][i][:600]}
                for r, (i, s) in enumerate(top)
            ],
            "grounded": False,
            "confidence": round(qa_score, 3),
        }

    return {
        "answer": answer_text,
        "sources": [
            {"rank": r + 1, "score": round(s, 3), "text": store_entry["chunks"][i][:600]}
            for r, (i, s) in enumerate(top)
        ],
        "grounded": True,
        "confidence": round(qa_score, 3),
    }


@app.route("/chat", methods=["POST"])
def chat():
    sid = get_sid()
    if sid not in STORE:
        return jsonify({"error": "Please upload a dataset first."}), 400
    data = request.get_json(silent=True) or {}
    query = (data.get("message") or "").strip()
    if not query:
        return jsonify({"error": "Empty message"}), 400
    result = answer_from_chunks(query, STORE[sid])
    return jsonify(result)


@app.route("/reset", methods=["POST"])
def reset():
    sid = get_sid()
    STORE.pop(sid, None)
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
