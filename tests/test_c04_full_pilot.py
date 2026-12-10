import numpy as np
import pytest

from experiments.c04 import full_pilot as pilot
from experiments.c04.identity import audit
from experiments.c04.model import fit_transform
from experiments.c04.pilot_identity import bounded_identity_audit
from experiments.c04.pilot_inputs import assigned_codes, frames
from experiments.c04.policy import BENIGN, FAMILIES
from test_c04_pilot_lifecycle import frame, row


def test_assignment_must_cover_every_source_row():
    np.testing.assert_array_equal(assigned_codes(np.array([4, 2, 4]), np.array([2, 4]), np.array([0, 2])),
                                  [2, 0, 2])
    for missing in (0, 3, 5):
        with pytest.raises(ValueError, match="Unmapped"):
            assigned_codes(np.array([missing]), np.array([2, 4]), np.array([0, 2]))


def test_exact_diagnostic_prefilter_preserves_all_counts(tmp_path):
    train = frame([row(BENIGN, 0), *[row(name, i + 1) for i, name in enumerate(FAMILIES)]])
    prep, _ = fit_transform([train])
    roles = {"train": [train], "val": [frame([row(BENIGN, 3 + 1e-10)])],
             "test": [frame([row(BENIGN, 3), row(BENIGN, np.nan)])]}
    assert audit(roles.__getitem__, prep, tmp_path / "all.sqlite") == bounded_identity_audit(
        roles.__getitem__, prep, tmp_path / "filtered.sqlite", lambda: None)


def test_test_reader_requires_verified_seal_before_manifest_access(tmp_path):
    without_seal = frames(tmp_path, {}, "contiguous", "test", lambda: None)
    with pytest.raises(ValueError, match="paired seal"):
        next(without_seal)
    def corrupt_seal():
        raise ValueError("bad seal")
    with pytest.raises(ValueError, match="bad seal"):
        next(frames(tmp_path, {}, "group-safe", "test", lambda: None, seal=corrupt_seal))


def test_terminal_phase_without_supervision_is_never_adopted(tmp_path):
    class FakeStore:
        def path(self, stage):
            return tmp_path / stage
    (tmp_path / "materialize").mkdir()
    with pytest.raises(ValueError, match="resource receipt"):
        pilot.run_phase(tmp_path, FakeStore(), "materialize", lambda: None)
