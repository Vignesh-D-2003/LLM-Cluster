import json
import sys
import time
import traceback
from server import store


def execute(identity):
    with store.db() as c:
        row = c.execute('SELECT * FROM jobs WHERE id=?', (identity,)).fetchone()
    if not row or row['status'] != 'running' or row['cancel']:
        return
    config = json.loads(row['config'])
    result = {}

    def progress(value, message):
        with store.db() as c:
            c.execute('UPDATE jobs SET progress=?,message=?,updated=? WHERE id=?',
                      (value, message, time.time(), identity))

    def metric(step, loss):
        with store.db() as c:
            c.execute('INSERT INTO metrics VALUES(?,?,?)', (identity, step, loss))

    if row['kind'] == 'extract':
        from ingestion import extract_text
        path = store.DATA / 'uploads' / config['document_id']
        text = extract_text(config['name'], path.read_bytes()).strip()
        if not text:
            raise ValueError('No text found. Scanned PDFs need OCR before import.')
        if len(text) > 2_000_000:
            raise ValueError('Extracted text exceeds 2 million characters. Split the document.')
        result = {'characters': len(text)}
    elif row['kind'] == 'train':
        from training import train
        folder, archive, losses = train(
            [d['text'] for d in config['documents']], config['base_model'],
            config['epochs'], config['learning_rate'], config['block_size'],
            config['offline'], progress, output_dir=store.DATA / 'models' / identity,
            metric=metric)
        result = {'model_id': identity, 'base_model': config['base_model'],
                  'steps': len(losses), 'final_loss': losses[-1],
                  'documents': [{'id': d['id'], 'revision': d['revision']} for d in config['documents']]}
    elif row['kind'] == 'generate':
        from training import generate
        result = {'text': generate(store.DATA / 'models' / config['model_id'],
                                  config['prompt'], config['max_new_tokens'])}
    else:
        raise ValueError('Unknown job type.')
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        current = c.execute('SELECT cancel,status FROM jobs WHERE id=?', (identity,)).fetchone()
        if current['cancel'] or current['status'] != 'running':
            return
        if row['kind'] == 'extract':
            c.execute("UPDATE documents SET text=?,state='ready',revision=revision+1 WHERE id=?",
                      (text, config['document_id']))
        c.execute("UPDATE jobs SET status='succeeded',progress=1,result=?,message='Completed',updated=? WHERE id=?",
                  (json.dumps(result), time.time(), identity))


if __name__ == '__main__':
    try:
        execute(sys.argv[1])
    except Exception as exc:
        traceback.print_exc()
        from server.worker import fail_job
        message = str(exc)[:500] if isinstance(exc, ValueError) else 'Processing failed. Check dependencies, available memory, model access, and the server job log.'
        fail_job(sys.argv[1], 'failed', message)
        sys.exit(1)
