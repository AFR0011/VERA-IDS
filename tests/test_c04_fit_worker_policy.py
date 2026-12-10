"""Execution-only RF thread counts under the frozen C04 estimator profile."""

import json
import sys

import joblib
import numpy as np
import pytest

from experiments.c03.producer.plan import digest
from experiments.c04 import model, synthetic
from experiments.c04.campaign import runner, spec
from test_c04_campaign import FabricatedPartitions, create_store, synthetic_definition


@pytest.mark.parametrize("invalid", [1, 9, True, 4.0, None, "8"])
def test_fit_worker_policy_rejects_invalid_counts(invalid):
    with pytest.raises(ValueError, match="Invalid C04 fit worker policy"):
        synthetic.fit_worker_count({"execution_policy": {"fit_workers": invalid}})


@pytest.mark.parametrize(("args", "count"), [([], 4), (["--fit-workers", "8"], 8)])
def test_plan_binds_worker_count_without_changing_frozen_parameters(args, count, monkeypatch, capsys):
    base = {"rf_parameters": [model.make_rf(stage).get_params() for stage in (1, 2)]}
    monkeypatch.setattr(runner, "plan_and_imports", lambda: (base.copy(), {}))
    monkeypatch.setattr(sys, "argv", ["runner", "plan", *args])

    assert runner.main() == 0
    proposed = json.loads(capsys.readouterr().out)
    assert proposed["plan"] == base | {"execution_policy": {"fit_workers": count}}
    assert proposed["plan_sha256"] == digest(proposed["plan"])
    approval = {"status": "APPROVED", "scope": spec.SCOPE, "run_id": "new-run",
                "plan_sha256": proposed["plan_sha256"], "actions": spec.APPROVAL_ACTIONS,
                "decision_reference": "synthetic"}
    runner.validate_approval(approval, "new-run", proposed["plan"])
    with pytest.raises(ValueError, match="incompatible"):
        runner.validate_approval(approval, "new-run", base)


@pytest.mark.parametrize("stage", [1, 2])
def test_four_and_eight_workers_preserve_frozen_forest_and_predictions(stage, tmp_path):
    adapter = FabricatedPartitions()
    definition = synthetic_definition(spec.manifest(spec.freeze()), adapter)
    holdout = "Scan/Recon"
    train = adapter.data["train"]
    val = adapter.data["val"]
    prep, support = model.fit_transform([train], holdout=holdout)
    val_matrix = model.estimator_matrix(prep.apply(val))
    expected_params = definition["rf_parameters"][stage - 1]
    fits = {}
    for count in (2, 4, 8):
        plan = definition.copy()
        runner.set_fit_policy(plan, count)
        store = create_store(tmp_path / str(count), plan)
        path = store.path("model")
        events = []
        synthetic._fit(store, prep, [train], stage, support, path, lambda *event: events.append(event), holdout=holdout)
        fitted = synthetic._load_fit(store, path, stage)
        assert fitted.get_params() == expected_params and len(fitted.estimators_) == 300
        assert joblib.load(path)["fit"].get("fit_workers", 2) == count
        assert events[0][1].get("fit_workers", 2) == count
        fits[count] = fitted

    reference = fits[2]
    for count in (4, 8):
        candidate = fits[count]
        np.testing.assert_array_equal(model.ordered_probabilities(reference, val_matrix),
                                      model.ordered_probabilities(candidate, val_matrix))
        for left, right in zip(reference.estimators_, candidate.estimators_, strict=True):
            assert left.random_state == right.random_state
            left_state, right_state = left.tree_.__getstate__(), right.tree_.__getstate__()
            assert left_state["max_depth"] == right_state["max_depth"]
            assert left_state["node_count"] == right_state["node_count"]
            np.testing.assert_array_equal(left_state["nodes"], right_state["nodes"])
            np.testing.assert_array_equal(left_state["values"], right_state["values"])
