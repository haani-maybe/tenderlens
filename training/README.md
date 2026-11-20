# Relevance fine-tune (QLoRA)

`relevance_qlora.py` is the source; `relevance_qlora.ipynb` is generated from it (`node make_notebook.js`).
Written but **not yet run on a GPU**; library versions (unsloth, trl) change often, so expect to adjust a cell.

## Before you run it
1. Gemini key in `.env`; ingest several hundred more tenders (`node n8n/ingest_batch.js`).
2. From `backend/` (via Docker, see `backend/eval/README.md` section 4): `export-train-pairs`, `silver-label`,
   `silver-check` + hand-check 300, `build-sft` -> `backend/sft/train.jsonl` and `val.jsonl`.

## Run (free GPU)
- **Kaggle** (recommended, 30 GPU h/week): New Notebook > File > Import Notebook > `relevance_qlora.ipynb`.
  Settings: Accelerator = GPU T4, Internet = On. Add Data > upload `train.jsonl` + `val.jsonl` as a dataset.
- **Colab**: open the .ipynb, Runtime > Change runtime type > T4 GPU, drag both .jsonl files into the Files panel.
- Run all cells (about 20-40 min for ~2,000 pairs on a T4). Download `tenderlens-relevance-gguf.zip`.

## Serve with Ollama (on your machine, or the VPS)
```
unzip tenderlens-relevance-gguf.zip -d tenderlens-relevance-gguf
cd tenderlens-relevance-gguf
ollama create tenderlens-relevance -f Modelfile      # Modelfile is written by the export; check its FROM line names the .gguf
ollama run tenderlens-relevance                      # smoke test
```
Then evaluate it on your hand labels (the real test, never seen in training):
`python -m eval.cli eval-classifier --labels pairs.csv --backend ollama --model tenderlens-relevance`
(set `OLLAMA_URL=http://host.docker.internal:11434` in `.env` when the backend runs in Docker).
