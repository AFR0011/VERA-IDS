"""Regression checks for checkpoint-preserving DOC successor recovery.

Uses generated data only. No benchmark arrays or sealed test outcomes are opened.
"""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

try:
    import torch
except ModuleNotFoundError as exc:
    if exc.name != "torch":
        raise
    raise unittest.SkipTest("DOC recovery tests require optional PyTorch") from exc

from experiments.literature import doc_pilot_fit as original
from experiments.literature import doc_recovery_fit as recovery
from experiments.literature import doc_pilot_io as rt


class TestDocRecovery(unittest.TestCase):
    def test_reference_copy_is_exact_and_preserves_state(self):
        with tempfile.TemporaryDirectory() as base:
            donor = Path(base) / 'donor'
            target = Path(base) / 'successor'
            donor.mkdir()
            source = donor / 'snapshot.pt'
            source.write_bytes(b'generated local checkpoint for the copy test')
            reference = {'path': 'snapshot.pt', 'sha256': rt.file_hash(source)}
            state = {
                'phase': 'fit', 'epoch': 38, 'cursor': 534528,
                'updates': 381250, 'bad_epochs': 0,
                'current_ref': reference, 'best_ref': reference,
                'history': [0.5] * 38,
            }
            imported = recovery.copy_initial_state(donor, target, state)
            self.assertEqual(imported, state)
            self.assertIsNot(imported, state)
            self.assertEqual((target / 'snapshot.pt').read_bytes(), source.read_bytes())
            imported['history'].append(42)
            self.assertEqual(len(state['history']), 38)
            source.write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError, 'drift'):
                recovery.copy_initial_state(donor, Path(base) / 'bad', state)

    def test_uninterrupted_and_successor_training_match(self):
        """Interrupt generated training after epoch 1, import, and compare to baseline."""
        rng = np.random.default_rng(731)
        x = rng.normal(size=(384, 46)).astype('float32')
        y = (np.arange(384) % 6).astype('int64')
        v = rng.normal(size=(128, 46)).astype('float32')
        vy = (np.arange(128) % 6).astype('int64')
        options = dict(
            binding={'generated_test': True}, device='cpu', fixture=True,
            epochs=3, checkpoint_updates=2, block_rows=128,
        )
        with tempfile.TemporaryDirectory() as base:
            base = Path(base)
            expected_model, expected, _ = original.fit_arrays(
                base / 'uninterrupted', x, y, v, vy, **options
            )
            commits = [0]

            def interrupt(event):
                if event == 'commit_published':
                    commits[0] += 1
                    if commits[0] == 4:
                        raise RuntimeError('deliberate synthetic interruption')

            donor = base / 'donor'
            with self.assertRaisesRegex(RuntimeError, 'synthetic interruption'):
                original.fit_arrays(donor, x, y, v, vy, hook=interrupt, **options)
            commit = sorted(donor.glob('commit-*.json'))[-1]
            record = json.loads(commit.read_text())
            payload = commit.with_name(commit.name.replace('commit-', 'payload-').replace('.json', '.pt'))
            self.assertEqual(rt.file_hash(payload), record['payload_sha256'])
            initial = torch.load(payload, map_location='cpu', weights_only=True)
            self.assertEqual((initial['epoch'], initial['cursor'], initial['phase']), (1, 0, 'fit'))
            successor = base / 'successor'
            imported = recovery.copy_initial_state(donor, successor, initial)
            actual_model, actual, _ = recovery.fit_arrays(
                successor, x, y, v, vy, initial_state=imported, **options
            )
            self.assertEqual(actual['epoch'], expected['epoch'])
            self.assertEqual(actual['updates'], expected['updates'])
            self.assertEqual(actual['history'], expected['history'])
            self.assertEqual(actual['best_epoch'], expected['best_epoch'])
            self.assertEqual(actual['bad_epochs'], expected['bad_epochs'])
            for key, weight in expected_model.state_dict().items():
                self.assertTrue(torch.equal(weight, actual_model.state_dict()[key]), key)


if __name__ == '__main__':
    unittest.main()
