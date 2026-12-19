from pathlib import Path
import streamlit as st
from ingestion import extract_text
from training import train, generate

st.set_page_config(page_title='Local Model Studio', page_icon='🧠', layout='wide')
st.title('Local Model Studio')
st.caption('Documents → text dataset → LoRA fine-tuning → offline model')
prepare, training_tab, offline_tab = st.tabs(['1 · Prepare data', '2 · Train & export', '3 · Run offline'])

with prepare:
    st.subheader('Build your dataset')
    st.write('Import text, PDF, DOCX, CSV, or images. Images contribute OCR text; this version trains a text model.')
    files = st.file_uploader('Training files', accept_multiple_files=True,
        type=['txt', 'md', 'csv', 'pdf', 'docx', 'png', 'jpg', 'jpeg', 'webp', 'tiff'])
    st.caption('Images require Tesseract installed locally. Scanned PDFs need OCR before import. Legacy .doc files must be converted to .docx.')
    if st.button('Extract text', disabled=not files):
        sections = []
        for file in files:
            try:
                text = extract_text(file.name, file.getvalue()).strip()
                if text:
                    sections.append(text)
                    st.success(f'{file.name}: {len(text):,} characters')
                else:
                    st.warning(f'{file.name}: no text found; scanned PDFs require OCR.')
            except Exception as exc:
                st.error(f'{file.name}: {exc}')
        st.session_state['dataset'] = '\n\n'.join(sections)
    dataset = st.text_area('Review and edit extracted text', key='dataset', height=320)
    st.caption(f'{len(dataset):,} characters. Review OCR errors and remove material you do not want the model to learn.')
    st.download_button('Download dataset', dataset, file_name='dataset.txt')

with training_tab:
    st.subheader('Fine-tune an existing model')
    st.info('Start small until your hardware is known. CPU training works but can be slow. Fine-tuning on documents teaches text patterns; it does not guarantee accurate answers about their contents.')
    base = st.text_input('Hugging Face model ID or local model folder', value='HuggingFaceTB/SmolLM2-135M')
    local_only = st.checkbox('Use only local or cached base model files', value=False)
    st.caption('The first load downloads the base model unless local-only mode is enabled. Dataset processing and training stay on this machine. Model access and redistribution are subject to its license.')
    left, middle, right = st.columns(3)
    epochs = left.number_input('Epochs', min_value=1, max_value=20, value=1)
    rate = middle.number_input('Learning rate', min_value=0.000001, max_value=0.01, value=0.0002, format='%.6f')
    block = right.selectbox('Sequence length', [128, 256, 512], index=1)
    if st.button('Train model', type='primary', disabled=not dataset.strip()):
        st.session_state.pop('trained', None)
        bar = st.progress(0.0)
        try:
            result = train([dataset], base.strip(), int(epochs), rate, block, local_only,
                           lambda value, message: bar.progress(value, text=message))
            st.session_state['trained'] = result
        except Exception as exc:
            st.error(f'Training failed: {exc}')
            st.caption('For memory errors, use a smaller model or shorter sequence length. Check model access and local cache when downloads fail.')
    if 'trained' in st.session_state:
        folder, archive, losses = st.session_state['trained']
        st.success('Model exported with merged weights and tokenizer.')
        st.code(folder)
        st.line_chart({'Training loss': losses})
        st.caption('Training loss is not an accuracy score. Test the exported model on examples it did not train on. Large ZIP downloads may need substantial RAM; you can also copy the model directory directly.')
        with Path(archive).open('rb') as file:
            st.download_button('Download offline model ZIP', file, file_name='offline-model.zip', mime='application/zip')

with offline_tab:
    st.subheader('Run a local model')
    st.write('Extract the exported ZIP and select its folder. All model loading here uses local files only.')
    default_folder = st.session_state.get('trained', ('',))[0]
    folder = st.text_input('Extracted model folder', value=default_folder)
    prompt = st.text_area('Prompt', value='Explain the following topic:')
    tokens = st.slider('Maximum new tokens', 16, 512, 128)
    if st.button('Generate', disabled=not folder.strip() or not prompt.strip()):
        try:
            with st.spinner('Loading local model and generating…'):
                st.write(generate(folder, prompt, tokens))
        except Exception as exc:
            st.error(f'Generation failed: {exc}')
