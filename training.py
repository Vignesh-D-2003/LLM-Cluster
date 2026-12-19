"""LoRA adaptation and a self-contained merged Transformers export."""
import json
import shutil
from pathlib import Path
from uuid import uuid4


def train(texts, base_model, epochs, learning_rate, block_size, offline, progress,
          output_dir=None, metric=None):
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, set_seed
    from ingestion import token_blocks

    set_seed(42)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    progress(0, f'Loading model on {device}…')
    tokenizer = AutoTokenizer.from_pretrained(base_model, local_files_only=offline,
                                              trust_remote_code=False)
    if tokenizer.pad_token_id is None:
        if tokenizer.eos_token_id is None:
            raise ValueError('Choose a tokenizer with an EOS or padding token.')
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        base_model, local_files_only=offline, trust_remote_code=False,
        use_safetensors=True)
    context = getattr(model.config, 'max_position_embeddings', block_size)
    block_size = min(block_size, context)
    model.config.pad_token_id = tokenizer.pad_token_id
    model.config.use_cache = False
    model = get_peft_model(model, LoraConfig(
        task_type='CAUSAL_LM', r=8, lora_alpha=16,
        lora_dropout=0.05, target_modules='all-linear', bias='none'))
    model.to(device)
    blocks = token_blocks(tokenizer, texts, block_size)
    if not blocks:
        raise ValueError('No usable training tokens were found.')
    loader = torch.utils.data.DataLoader(blocks, batch_size=1, shuffle=True,
        collate_fn=lambda rows: {key: torch.tensor([row[key] for row in rows])
                                for key in rows[0]})
    optimizer = torch.optim.AdamW(
        (p for p in model.parameters() if p.requires_grad), lr=learning_rate)
    total = epochs * len(loader)
    losses = []
    model.train()
    for epoch in range(epochs):
        for batch in loader:
            optimizer.zero_grad(set_to_none=True)
            loss = model(**{k: v.to(device) for k, v in batch.items()}).loss
            if not torch.isfinite(loss):
                raise ValueError('Training loss became non-finite. Lower the learning rate.')
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            losses.append(float(loss.detach().cpu()))
            if metric:
                metric(len(losses), losses[-1])
            progress(len(losses) / total,
                     f'Epoch {epoch + 1}/{epochs} · Step {len(losses)}/{total} · Loss {losses[-1]:.4f}')
    progress(1, 'Merging adapter and saving offline package…')
    output = Path(output_dir) if output_dir else Path('artifacts') / uuid4().hex
    output.mkdir(parents=True, exist_ok=False)
    merged = model.merge_and_unload().to('cpu')
    merged.config.use_cache = True
    merged.save_pretrained(output, safe_serialization=True)
    tokenizer.save_pretrained(output)
    (output / 'training.json').write_text(json.dumps({
        'base_model': base_model, 'epochs': epochs, 'learning_rate': learning_rate,
        'block_size': block_size, 'steps': total, 'final_training_loss': losses[-1],
        'device': device, 'method': 'LoRA merged into base weights',
    }, indent=2), encoding='utf-8')
    archive = shutil.make_archive(str(output), 'zip', output)
    return str(output.resolve()), archive, losses


def generate(model_dir, prompt, max_new_tokens=128):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    directory = Path(model_dir).resolve()
    if not directory.is_dir():
        raise ValueError('Select an extracted local model directory.')
    tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True,
                                              trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(directory, local_files_only=True,
        trust_remote_code=False, use_safetensors=True)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    model.to(device).eval()
    limit = getattr(model.config, 'max_position_embeddings', 2048)
    max_new_tokens = min(max_new_tokens, limit // 2)
    inputs = tokenizer(prompt, return_tensors='pt', truncation=True,
                       max_length=limit - max_new_tokens).to(device)
    with torch.inference_mode():
        output = model.generate(**inputs, max_new_tokens=max_new_tokens,
            do_sample=True, temperature=0.7, top_p=0.9,
            pad_token_id=(tokenizer.pad_token_id if tokenizer.pad_token_id is not None
                          else tokenizer.eos_token_id))
    return tokenizer.decode(output[0, inputs['input_ids'].shape[1]:], skip_special_tokens=True)
