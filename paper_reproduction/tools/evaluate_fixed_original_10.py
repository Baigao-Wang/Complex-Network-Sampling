"""Evaluate the original ten-feature subset using cached graph features only.

No graph-generation, graph-loading or feature-extraction code is imported.
The original paper run and its three-feature PSO outputs are left intact.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
from collections import Counter
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import confusion_matrix
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

FIXED_FEATURES = (
    "degree_mean", "degree_std", "degree_skewness",
    "average_neighbor_degree_mean", "average_neighbor_degree_std",
    "average_neighbor_degree_skewness", "average_neighbor_degree_kurtosis",
    "egonet_edges_mean", "egonet_edges_kurtosis", "degree_entropy",
)
SETTINGS = ("original_parameters", "matched_mean_degree")
MODELS = ("ER", "BA", "WS")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evaluate(run_dir: Path, output: Path):
    source = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert source["status"] == "complete" and source["config"]["profile"] == "paper"
    names = source["feature_order"]
    indices = [names.index(name) for name in FIXED_FEATURES]
    assert indices == [0, 1, 2, 8, 9, 10, 11, 12, 15, 18]
    versions = {k: importlib.metadata.version(k) for k in ("numpy", "scikit-learn", "joblib")}
    assert all(versions[k] == source["versions"][k] for k in versions)
    output.mkdir(parents=True, exist_ok=True)
    audit = {
        "protocol": "Fixed original ten features; no PSO rerun, graph generation, feature extraction or hyperparameter tuning.",
        "source_run_directory": str(run_dir),
        "source_manifest_sha256": sha(run_dir / "manifest.json"),
        "fixed_features": list(FIXED_FEATURES),
        "fixed_indices_zero_based": indices,
        "versions": versions,
        "svm": {"kernel": "rbf", "C": 1.0, "gamma": "scale"},
        "preprocessing": "StandardScaler fitted to training rows only, separately for each setting and feature set.",
        "test_reuse": "The same independently generated test graphs already used in the preceding comparison; fixed feature choice predates this reevaluation.",
        "source_files": {},
        "evaluation_script_sha256": sha(Path(__file__)),
    }
    baseline = {(r["setting"], r["features"]): r for r in read_csv(run_dir / "classification_summary.csv")}
    summary = []
    for setting in SETTINGS:
        directory = output / setting
        directory.mkdir(exist_ok=True)
        train_path, test_path = [run_dir / setting / f"{split}_features.csv" for split in ("train", "test")]
        hashes = {str(p): sha(p) for p in (train_path, test_path)}
        audit["source_files"].update(hashes)
        train, test = read_csv(train_path), read_csv(test_path)
        assert len(train) == 300 and len(test) == 150
        assert Counter(r["model"] for r in train) == dict.fromkeys(MODELS, 100)
        assert Counter(r["model"] for r in test) == dict.fromkeys(MODELS, 50)
        assert not ({r["graph_seed"] for r in train} & {r["graph_seed"] for r in test})
        for model in MODELS:
            assert sorted(int(r["n"]) for r in train if r["model"] == model) == list(range(100, 10001, 100))
            assert sorted(int(r["n"]) for r in test if r["model"] == model) == list(range(100, 5001, 100))
        y_train = np.array([r["model"] for r in train])
        y_test = np.array([r["model"] for r in test])
        fitted = {}
        for key, features in (("all_20", names), ("fixed_original_10", FIXED_FEATURES)):
            X_train = np.array([[float(r[f]) for f in features] for r in train])
            assert np.isfinite(X_train).all()
            model = make_pipeline(StandardScaler(), SVC(kernel="rbf", C=1.0, gamma="scale"))
            model.fit(X_train, y_train)
            scaler = model.named_steps["standardscaler"]
            assert scaler.n_samples_seen_ == 300
            assert np.allclose(scaler.mean_, X_train.mean(axis=0))
            fitted[key] = (tuple(features), model)
        # Freeze both fitted models before reading their test feature matrices.
        joblib.dump(fitted, directory / "frozen_models.joblib")
        predictions = []
        predicted_columns = {}
        per_class = []
        for key, (features, model) in fitted.items():
            X_test = np.array([[float(r[f]) for f in features] for r in test])
            assert np.isfinite(X_test).all()
            means_before = model.named_steps["standardscaler"].mean_.copy()
            predicted = model.predict(X_test)
            assert np.array_equal(means_before, model.named_steps["standardscaler"].mean_)
            correct = int(np.count_nonzero(predicted == y_test))
            if key == "all_20":
                assert correct == int(baseline[setting, key]["correct"]), "Baseline differs from the completed source run"
            summary.append({"profile": "paper", "setting": setting, "features": key,
                            "feature_count": len(features), "train_n": len(train), "test_n": len(test),
                            "correct": correct, "accuracy": correct / len(test),
                            "accuracy_percent": 100 * correct / len(test)})
            predicted_columns[key] = predicted
            cm = confusion_matrix(y_test, predicted, labels=list(MODELS))
            assert int(cm.trace()) == correct and int(cm.sum()) == 150
            write_csv(directory / f"confusion_{key}.csv", [
                {"true_class": label, **{f"pred_{v}": int(cm[i, j]) for j, v in enumerate(MODELS)}}
                for i, label in enumerate(MODELS)
            ])
            for label in MODELS:
                take = y_test == label
                per_class.append({"features": key, "class": label, "test_n": int(take.sum()),
                                  "correct": int(np.count_nonzero(predicted[take] == y_test[take]))})
            print(setting, key, f"{correct}/150", f"{100*correct/150:.2f}%", flush=True)
        for i, row in enumerate(test):
            predictions.append({"record_id": row["record_id"], "n": row["n"], "graph_seed": row["graph_seed"],
                                "true_class": row["model"], "pred_all_20": predicted_columns["all_20"][i],
                                "pred_fixed_original_10": predicted_columns["fixed_original_10"][i]})
        write_csv(directory / "predictions.csv", predictions)
        write_csv(directory / "per_class_counts.csv", per_class)
        assert hashes == {str(p): sha(p) for p in (train_path, test_path)}
    write_csv(output / "classification_summary.csv", summary)
    audit["status"] = "complete"
    (output / "evaluation_manifest.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Completed cached-only evaluation:", output, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    evaluate(args.run_dir.resolve(), args.output.resolve())
