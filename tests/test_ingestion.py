import unittest
from ingestion import extract_text, token_blocks

class Tokenizer:
    eos_token_id = 0
    pad_token_id = 0
    def encode(self, text, add_special_tokens=False):
        return [int(x) for x in text.split()]

class DatasetTests(unittest.TestCase):
    def test_utf8_bom(self):
        self.assertEqual(extract_text('notes.txt', b'\xef\xbb\xbfhello'), 'hello')
    def test_unsupported(self):
        with self.assertRaises(ValueError):
            extract_text('old.doc', b'')
    def test_eos_is_trained_padding_is_masked(self):
        row = token_blocks(Tokenizer(), ['1 2'], 5)[0]
        self.assertEqual(row['labels'], [1, 2, 0, -100, -100])
        self.assertEqual(row['attention_mask'], [1, 1, 1, 0, 0])
    def test_documents_remain_separate(self):
        rows = token_blocks(Tokenizer(), ['1 2', '3 4'], 4)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]['input_ids'], [3, 4, 0, 0])

if __name__ == '__main__':
    unittest.main()
