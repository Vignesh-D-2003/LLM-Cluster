"""Isolated, real API + worker + tiny local model for browser tests."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from server.processes import terminate_tree


def tiny_model(path):
    from tokenizers import Tokenizer
    from tokenizers.models import WordLevel
    from tokenizers.pre_tokenizers import Whitespace
    from transformers import GPT2Config, GPT2LMHeadModel, PreTrainedTokenizerFast
    import torch
    torch.set_num_threads(1)
    words = ['<pad>', '<eos>', '<unk>', 'hello', 'world', 'local', 'model', 'knowledge', 'studio', 'training']
    tokenizer = Tokenizer(WordLevel({word: i for i, word in enumerate(words)}, unk_token='<unk>'))
    tokenizer.pre_tokenizer = Whitespace()
    fast = PreTrainedTokenizerFast(tokenizer_object=tokenizer, pad_token='<pad>', eos_token='<eos>', unk_token='<unk>')
    fast.save_pretrained(path)
    GPT2LMHeadModel(GPT2Config(vocab_size=len(words), n_positions=64, n_ctx=64,
        n_embd=32, n_layer=1, n_head=2, eos_token_id=1, bos_token_id=1,
        pad_token_id=0)).save_pretrained(path, safe_serialization=True)


def main():
    processes = []
    stop = False
    stop_file = ROOT / 'frontend' / 'test-results' / 'e2e-stop'
    stop_file.unlink(missing_ok=True)

    def shutdown(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    with tempfile.TemporaryDirectory(prefix='studio-e2e-') as directory:
        data = Path(directory)
        tiny_model(data / 'base')
        env = {**os.environ, 'STUDIO_DATA': str(data),
               'STUDIO_PASSWORD': 'e2e-only-password-12345',
               'STUDIO_ORIGIN': 'http://127.0.0.1:8099', 'STUDIO_SECURE_COOKIE': 'false',
               'STUDIO_MODELS': str(data / 'base'), 'STUDIO_STATIC': str(ROOT / 'frontend' / 'dist'),
               'HF_HUB_OFFLINE': '1', 'HF_HUB_DISABLE_TELEMETRY': '1', 'OMP_NUM_THREADS': '1'}
        try:
            processes.append(subprocess.Popen([sys.executable, '-m', 'server.worker'], env=env, start_new_session=os.name != 'nt'))
            processes.append(subprocess.Popen([sys.executable, '-m', 'uvicorn', 'server.api:app', '--host', '127.0.0.1', '--port', '8099', '--no-access-log'], env=env, start_new_session=os.name != 'nt'))
            while not stop and not stop_file.exists() and all(p.poll() is None for p in processes):
                time.sleep(0.5)
        finally:
            for process in reversed(processes):
                terminate_tree(process)
            stop_file.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
