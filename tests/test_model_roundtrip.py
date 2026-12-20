"""An actual tiny local model; no external model downloads required."""
import os
import zipfile
from pathlib import Path
import pytest


@pytest.mark.ml
def test_train_merge_export_and_offline_inference(tmp_path, monkeypatch):
    torch = pytest.importorskip('torch')
    pytest.importorskip('peft')
    from tokenizers import Tokenizer
    from tokenizers.models import WordLevel
    from tokenizers.pre_tokenizers import Whitespace
    from transformers import GPT2Config, GPT2LMHeadModel, PreTrainedTokenizerFast
    from training import train, generate

    torch.set_num_threads(1)
    monkeypatch.setenv('HF_HUB_OFFLINE', '1')
    monkeypatch.setenv('HF_HUB_DISABLE_TELEMETRY', '1')
    monkeypatch.setattr(torch.cuda, 'is_available', lambda: False)
    base = tmp_path / 'base'
    words = ['<pad>', '<eos>', '<unk>', 'hello', 'world', 'training', 'local', 'model', 'data']
    raw = Tokenizer(WordLevel({word: i for i, word in enumerate(words)}, unk_token='<unk>'))
    raw.pre_tokenizer = Whitespace()
    tokenizer = PreTrainedTokenizerFast(tokenizer_object=raw, pad_token='<pad>', eos_token='<eos>', unk_token='<unk>')
    tokenizer.save_pretrained(base)
    model = GPT2LMHeadModel(GPT2Config(vocab_size=len(words), n_positions=64, n_ctx=64,
        n_embd=32, n_layer=1, n_head=2, bos_token_id=1, eos_token_id=1, pad_token_id=0))
    model.save_pretrained(base, safe_serialization=True)
    updates = []
    folder, archive, losses = train(['hello world training local model data ' * 5], str(base),
        1, 0.001, 32, True, lambda value, message: updates.append(value), output_dir=tmp_path / 'export')
    assert losses and all(torch.isfinite(torch.tensor(loss)) for loss in losses)
    assert (Path(folder) / 'model.safetensors').is_file()
    assert not (Path(folder) / 'adapter_config.json').exists()
    with zipfile.ZipFile(archive) as package:
        assert 'config.json' in package.namelist()
        assert 'tokenizer.json' in package.namelist()
        package.extractall(tmp_path / 'offline-copy')
    # Remove the original base to prove the merged export is self-contained.
    for file in base.iterdir():
        file.unlink()
    text = generate(tmp_path / 'offline-copy', 'hello world', max_new_tokens=4)
    assert isinstance(text, str)
    assert updates[-1] == 1
