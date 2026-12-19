# Local Model Studio

Install Python 3.11 or 3.12 and run from this directory:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open http://127.0.0.1:8501. CUDA is detected automatically; otherwise training uses CPU. Start with the default small model. Image OCR requires Tesseract installed on PATH. Scanned PDFs require external OCR first; legacy DOC files must be converted to DOCX.

Upload files, extract and review the text, then train. The initial base-model download requires internet unless you provide cached files or a local model directory. Training data stays local. Only supported causal models with safetensors weights and without custom remote code are accepted.

Download the model ZIP or copy the generated artifacts directory. The ZIP contains merged weights, configuration, tokenizer, and training metadata. Extract it and select the folder in the offline tab, or run:

```powershell
.\.venv\Scripts\python.exe offline.py artifacts\MODEL_ID --prompt "Explain a topic"
```

For another offline computer, install the Python dependencies before disconnecting, then copy this app and the model directory. The export is a Transformers model package, not an executable or GGUF/Ollama file. Offline generation loads only local model files.

This initial version performs LoRA continued text training, not foundation-model training from scratch. Images contribute OCR text, not visual understanding. Document training does not guarantee factual recall or instruction following. Evaluate on unseen prompts; training loss is not an accuracy score. Retrieval-based document question answering would be a separate feature.

Training is synchronous, single-user, batch size one, and uses float32 weights without quantization. Larger models may exceed memory. Dataset tokenization and ZIP downloads use RAM. Exports persist under artifacts and require room for both weights and ZIP. There is no job cancellation, checkpoint resume, automatic evaluation, or GGUF conversion yet. Respect model licenses and review private data before training or sharing weights.

Run dataset tests with `py -m unittest discover -s tests`. For a full smoke test, train on a short text document, export, and generate from the extracted directory with networking disabled. Full training and OCR require installed dependencies and should be validated on your intended hardware.
