"""Example: python offline.py artifacts/MODEL_ID --prompt "Explain photosynthesis""" 
import os
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
import argparse
from training import generate

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run an exported model without network access.')
    parser.add_argument('model_dir')
    parser.add_argument('--prompt', required=True)
    parser.add_argument('--max-new-tokens', type=int, default=128)
    args = parser.parse_args()
    print(generate(args.model_dir, args.prompt, args.max_new_tokens))
