from dataclasses import replace
import json

import numpy as np
import pandas as pd
import pytest
from scipy.sparse import vstack

from experiments.c04 import model, policy, synthetic
from experiments.c04.checkpoint import Checkpoints
from experiments.c04.identity import audit, interpretation
from experiments.c04.readiness import GIB, PROPOSED_LIMITS


def frame(rows):
    coarse, fine, feature = map(list, zip(*rows))
    columns = dict.fromkeys(model.numeric_schema(), 0.0)
    columns[model.numeric_schema()[0]] = feature
    columns.update(src_port_bucket="high", dst_port_bucket="low", attempted_category=999,
                   y_stage1_attack=(np.asarray(coarse) != policy.BENIGN).astype(int),
                   y_stage2_family=coarse, y_stage2_fine=fine)
    return pd.DataFrame(columns)


def row(coarse, feature, fine=None):
    return coarse, fine or coarse, feature


def setup_inputs(root, reads, infeasible_group=False):
    train = [row(policy.BENIGN, 0)] * 160
    for i, family in enumerate(policy.FAMILIES, 1):
        train += [row(family, i)] * 20
    # Keep a contradictory pair with identical model inputs.
    train += [row(policy.FAMILIES[3], 0), row(policy.HOLDOUT, 999, policy.FINE[0])]
    val = [row(policy.BENIGN, 0)] * 400 + [row(policy.BENIGN, 1)]
    for i, family in enumerate(policy.FAMILIES, 1):
        val += [row(family, i)] * 101
    val += [row(policy.HOLDOUT, 2.1, policy.FINE[1])] * 5
    test = [row(policy.BENIGN, 0)] * 9 + [row(policy.FAMILIES[1], 2)]
    test += [row(policy.HOLDOUT, 3, policy.FINE[0])] * 2
    test += [row(policy.HOLDOUT, 3, policy.FINE[1])] * 3
    corpus = frame(train + val + test)
    corpus.index = [f"synthetic-{i}" for i in range(len(corpus))]
    train, val, test = np.split(np.arange(len(corpus)), [len(train), len(train) + len(val)])
    # Manufacture different post-seal test populations, including a missing fine subgroup.
    group_train = np.r_[train[:-1], test[-5:-3]]
    group_val = val[1:] if not infeasible_group else np.delete(val[1:], 399)
    group_test = np.r_[train[-1:] if infeasible_group else train[:0], test[:-5], test[-3:],
                       val[:1], val[400:401] if infeasible_group else val[:0]]
    if not infeasible_group:
        group_train = np.r_[group_train, train[-1:]]
    assert len(np.concatenate([group_train, group_val, group_test])) == len(corpus)
    paths = {}

    def block(name, role, positions):
        saved = corpus.iloc[positions]
        ids = tuple(saved.index)

        def read():
            reads.append((name, role))
            if role == "test":
                assert (root / "paired" / "pretest-seal" / "receipt.json").is_file()
            return saved

        return synthetic.Block(ids, model.block_hash(saved, ids), read)

    for name, splits in zip(synthetic.CONSTRUCTIONS, ((train, val, test), (group_train, group_val, group_test))):
        paths[name] = {split: [block(name, split, group) for group in np.array_split(positions, 2)]
                       for split, positions in zip(("train", "val", "test"), splits)}
    return paths


def test_fixed_fit_seal_recovery_and_complete_different_test_populations(tmp_path, monkeypatch):
    reads, progress = [], []
    inputs = setup_inputs(tmp_path, reads)
    first = synthetic.run(tmp_path, "paired", inputs, progress=lambda phase, state: progress.append((phase, state)))
    assert all(role != "test" for _, role in reads)
    assert all(item["status"] == "SELECTED" for item in first["selection"].values())
    assert [state["trees"] for phase, state in progress if phase == "fitted"] == [300] * 4
    assert [state["rows"] for phase, state in progress if phase == "fitted"] == [261, 101] * 2
    request = json.loads((tmp_path / "paired/request.json").read_bytes())
    params = request["definition"]["rf_parameters"]
    assert [(p["n_jobs"], p["random_state"], p["class_weight"]) for p in params] == [
        (2, 123, "balanced_subsample"), (2, 133, None)]
    assert all(p["bootstrap"] and p["max_depth"] is None and p["max_features"] == "sqrt" for p in params)

    reads.clear()
    with monkeypatch.context() as patch:
        def no_model(*args, **kwargs):
            pytest.fail("diagnostics cannot load or score a model")
        patch.setattr(synthetic.joblib, "load", no_model)
        diagnosed = synthetic.run(tmp_path, "paired", inputs, diagnostics=True)
    assert diagnosed["seal_sha256"] == first["seal_sha256"]
    assert any(role == "test" for _, role in reads)
    assert all("evaluation" not in item for item in diagnosed["postseal"].values())

    block = inputs["contiguous"]["test"][1]

    def corrupt_input():
        return block.read().iloc[::-1]

    inputs["contiguous"]["test"][1] = replace(block, read=corrupt_input)
    with pytest.raises(ValueError, match="source block drift"):
        synthetic.run(tmp_path, "paired", inputs, evaluate=True)
    assert (tmp_path / "paired/contiguous-test-0/receipt.json").is_file()
    assert not (tmp_path / "paired/contiguous-test-1").exists()
    inputs["contiguous"]["test"][1] = block
    reads.clear()
    scored = synthetic.run(tmp_path, "paired", inputs, evaluate=True)
    results = scored["postseal"]
    assert scored["seal_sha256"] == first["seal_sha256"]
    assert reads == [("contiguous", "test"), ("group_safe", "test"), ("group_safe", "test")]
    assert [item["evaluation"]["overall_rejection"]["denominator"] for item in results.values()] == [15, 14]
    assert results["group_safe"]["evaluation"]["descriptive_fine_label_udr"][policy.FINE[0]] == policy.rate(0, 0)
    assert [item["diagnostic"]["test_composition"]["botnet"] for item in diagnosed["postseal"].values()] == [
        {policy.FINE[0]: 2, policy.FINE[1]: 3}, {policy.FINE[0]: 0, policy.FINE[1]: 3}]
    prepared = json.loads((tmp_path / "paired/group_safe-prepare/payload").read_bytes())
    assert prepared["fine_composition"]["train"]["botnet"] == {policy.FINE[0]: 3, policy.FINE[1]: 0}
    assert prepared["fine_composition"]["val"]["botnet"] == {policy.FINE[0]: 0, policy.FINE[1]: 5}
    assert {"coarse": policy.HOLDOUT, "fine": policy.FINE[0], "rows": 0} in (
        prepared["fine_composition"]["val"]["by_family"])

    reads.clear()
    assert synthetic.run(tmp_path, "paired", inputs, evaluate=True) == scored
    assert reads == []
    (tmp_path / "paired/pretest-seal/payload").write_text("{}")
    with pytest.raises(ValueError, match="integrity"):
        synthetic.run(tmp_path, "paired", inputs, evaluate=True)
    assert reads == []


def test_infeasible_construction_prevents_scoring_its_test(tmp_path):
    reads = []
    inputs = setup_inputs(tmp_path, reads, infeasible_group=True)
    result = synthetic.run(tmp_path, "paired", inputs, evaluate=True)
    assert result["selection"]["group_safe"] == {"status": "INFEASIBLE", "operating_point": None}
    assert ("group_safe", "test") not in reads
    assert ("contiguous", "test") in reads


def test_preprocessor_full_reference_and_holdout_exclusion():
    numeric = model.numeric_schema()
    data = frame([row(policy.BENIGN, 0), *[row(f, i + 1) for i, f in enumerate(policy.FAMILIES)],
                  row(policy.HOLDOUT, 1e9, policy.FINE[0]), row(policy.HOLDOUT, -1e9, policy.FINE[1])])
    data.loc[:, numeric[1]] = [np.nan, 2, np.inf, -np.inf, 10, np.nan, 12, 13]
    data.loc[:, numeric[2]] = np.nan
    data.loc[:, numeric[3]] = np.linspace(0, 1e-9, 8)
    data["src_port_bucket"] = ["new", "low", "low", None, "high", "new", "only-holdout", "only-holdout"]
    blocks = [data.iloc[:3], data.iloc[3:6], data.iloc[6:]]
    prep, support = model.fit_transform(blocks)
    whole, _ = model.fit_transform([data.iloc[:6]])
    assert set(support) == {policy.BENIGN, *policy.FAMILIES}
    np.testing.assert_allclose(prep.means, whole.means, rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(prep.scales, whole.scales, rtol=1e-12, atol=1e-15)
    assert prep.vocabulary == (("high", "low", "new"), ("low",))
    assert prep.means[1:3] == (6, 0) and prep.scales[1:4] == (4, 1, 1)
    merged = vstack([prep.apply(block) for block in blocks])
    original, _ = model.raw_columns(data, numeric)
    normalized = (np.where(np.isfinite(original), original, whole.means) - whole.means) / whole.scales
    expected_categories = np.c_[np.eye(4)[[2, 1, 1, 3, 0, 2, 3, 3]], np.eye(2)[[0] * 8]]
    np.testing.assert_allclose(merged.toarray(), np.c_[normalized, expected_categories], atol=1e-15)
    for stage in (1, 2):
        x, y, witness = model.collect_training(blocks, prep, stage, support)
        assert x.format == "csc" and x.dtype == np.float32
        assert len(y) == 7 - stage and witness.shape[0] == len(y)
        assert np.array_equal(x.toarray(), model.estimator_matrix(prep.apply(data.iloc[stage-1:6])).toarray())
    labels = np.repeat(np.arange(5), [1, 2, 3, 4, 5])
    expected = 15 / np.arange(1, 6)
    np.testing.assert_allclose(model.stage2_weights(labels), (expected / expected.mean())[labels])
    with pytest.raises(ValueError, match="Missing Stage-2"):
        model.stage2_weights(labels[:-5])


def test_post_transform_identities_include_float32_only_and_preexisting_matches(tmp_path):
    fit = frame([row(policy.BENIGN, 0), *[row(f, i + 1) for i, f in enumerate(policy.FAMILIES)]])
    prep, _ = model.fit_transform([fit])
    train = frame([row(policy.BENIGN, 2.5), row(policy.FAMILIES[0], 3),
                   row(policy.HOLDOUT, 8, policy.FINE[0])])
    val = frame([row(policy.FAMILIES[0], np.inf), row(policy.BENIGN, 3 + 1e-9)])
    test = frame([row(policy.BENIGN, 3), row(policy.FAMILIES[0], np.nan),
                  row(policy.FAMILIES[1], 8)])
    train.loc[2, "src_port_bucket"] = "novel-a"
    test.loc[2, "src_port_bucket"] = "novel-b"
    frames = dict(train=[train], val=[val], test=[test])
    report = audit(frames.__getitem__, prep, tmp_path / "identity.sqlite")
    intermediate = report["csr_float64"]["complete"]
    actual = report["rf_csr_float32"]["complete"]
    assert intermediate["train:val"]["new_pairs"] == 1
    assert actual["train:val"]["new_pairs"] == 2
    assert actual["train:test"]["new_pairs"] == 2 and actual["train:test"]["shared_pairs"] == 3
    assert actual["val:test"]["new_pairs"] == 2
    assert report["rf_csr_float32"]["stage1_eligible_train"]["train:test"]["new_pairs"] == 1
    assert report["rf_csr_float32"]["stage2_eligible_train"]["train:test"]["new_pairs"] == 0
    assert interpretation(report) == "NEW_CROSS_SPLIT_MODEL_INPUT_IDENTITIES"


def test_readiness_limit_boundaries():
    limits = PROPOSED_LIMITS
    assert (limits.trees, limits.workers, limits.seconds) == (8, 2, 900)
    healthy = dict(elapsed=899.9, worker_tree_rss=4 * GIB, disk_free=10 * GIB, artifacts=5 * GIB)
    assert limits.check(**healthy) is None
    for overrides, reason in (
        ({"elapsed": 900}, "DEADLINE_REACHED"),
        ({"worker_tree_rss": 4 * GIB + 1}, "WORKER_TREE_RSS_EXCEEDED"),
        ({"disk_free": 10 * GIB - 1}, "OUTPUT_DISK_FLOOR"),
        ({"artifacts": 5 * GIB + 1}, "ARTIFACT_CAP_EXCEEDED"),
        ({"worker_tree_rss": float("nan")}, "INVALID_RESOURCE_TELEMETRY"),
        ({"at_start": True, "disk_free": 20 * GIB - 1}, "OUTPUT_DISK_FLOOR"),
        ({"at_start": True, "disk_free": 20 * GIB}, None),
    ):
        assert limits.check(**(healthy | overrides)) == reason


def test_interrupted_corrupt_or_drifted_checkpoints(tmp_path):
    store = Checkpoints(tmp_path, "synthetic", {"scope": "test"})
    with store.lock():
        store.open()
        original = store.request
        with pytest.raises(FileExistsError, match="owned"):
            with store.lock():
                pytest.fail("duplicate writer")

        def interrupted(path):
            path.write_bytes(b"unfinished")
            raise RuntimeError("synthetic interruption")

        with pytest.raises(RuntimeError, match="interruption"):
            store.stage("fit1", {}, interrupted)
        assert not (store.run / "fit1").exists()
        path, receipt = store.stage("fit1", {}, lambda out: out.write_bytes(b"completed"))
        assert store.stage("fit1", {}, interrupted) == (path, receipt)
        path.write_bytes(b"corrupted")
        with pytest.raises(ValueError, match="integrity"):
            store.stage("fit1", {}, interrupted)
    with pytest.raises(ValueError, match="drift"):
        Checkpoints(tmp_path, "synthetic", {"scope": "changed"}).open()
    store.request = {**original, "created": 0, "deadline": 900}
    with pytest.raises(ValueError, match="deadline"):
        store.stage("fit2", {}, interrupted)
