# DataChat — Local RAG Chatbot

Minimal, fully-local chatbot that answers questions **only** from an uploaded dataset.
No external API. No model hallucination — answers are extracted from your file.

## How it works

1. Upload a `.csv`, `.pdf`, `.txt`, `.md`, or `.json` file.
2. The backend extracts text, splits it into overlapping chunks, and builds a TF-IDF
   (uni- + bi-gram) index.
3. On each question, the top-matching chunks are retrieved by cosine similarity.
4. The bot replies with the highest-ranked chunk verbatim and shows the supporting
   snippets with similarity scores. If nothing passes the threshold, it says so
   instead of inventing an answer.

## Run

```bash
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

## Files

- `app.py` — Flask backend, retrieval, file parsing
- `templates/index.html` — UI shell
- `static/style.css` — modern dark glassmorphic UI
- `static/app.js` — chat & upload logic
