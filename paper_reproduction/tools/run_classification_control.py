"""分类实验修订版：独立测试 + 平均度匹配 + 20维/PSO对照。

在 VS Code 中直接运行本文件，默认只做小规模流程检查。
正式配置：python run_classification_control.py --profile paper

paper: 每个设置训练300张图(N=100,200,...,10000，每模型100张)，
       独立测试150张图(N=100,200,...,5000，每模型50张，原III的规模)。
smoke: 小规模调试，输出带 debug_only 标识，不能作为论文结果。

两个设置各自训练、各自选特征；同一设置的两种特征方案共用测试图。
标准化只在训练折内拟合；PSO不能接触测试集；没有Test I测试成绩。
所有20个特征均精确计算，运行中断后可用同一命令继续利用特征缓存。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import platform
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import joblib
import networkx as nx
import numpy as np
from scipy.stats import kurtosis, skew
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

MODELS = ("ER", "BA", "WS")
SETTINGS = ("original_parameters", "matched_mean_degree")
FEATURE_NAMES = tuple(
    f"{descriptor}_{stat}"
    for descriptor in ("degree", "clustering", "average_neighbor_degree", "egonet_edges")
    for stat in ("mean", "std", "skewness", "kurtosis")
) + ("average_path_length_lcc", "degree_assortativity", "degree_entropy", "betweenness_mean")


@dataclass(frozen=True)
class Config:
    profile: str
    seed: int
    train_sizes: tuple[int, ...]
    test_sizes: tuple[int, ...]
    folds: int
    particles: int
    iterations: int
    w: float = 0.7
    c1: float = 1.5
    c2: float = 1.5
    min_features: int = 3


def make_config(profile: str, seed: int) -> Config:
    if not 0 <= seed < 2**32:
        raise ValueError("seed must be between 0 and 2**32-1")
    if profile == "paper":
        return Config(profile, seed, tuple(range(100, 10001, 100)),
                      tuple(range(100, 5001, 100)), 5, 24, 40)
    if profile == "smoke":
        sizes = (30, 40, 50, 60, 70, 80)
        return Config(profile, seed, sizes, sizes, 3, 8, 4)
    raise ValueError(profile)


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False),
                         encoding="utf-8")
    temporary.replace(path)


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError("Cannot export an empty table")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def four_stats(values) -> list[float]:
    x = np.asarray(values, dtype=float)
    if x.size == 0 or not np.isfinite(x).all():
        raise ValueError("Empty or non-finite node feature")
    if np.unique(x).size < 2:
        s, k = 0.0, 0.0
    else:
        s = float(skew(x, bias=False))
        k = float(kurtosis(x, bias=False, fisher=False))
    # 与原Python代码一致：总体标准差，偏差校正偏度，Pearson峰度。
    return [float(x.mean()), float(x.std(ddof=0)), s, k]


def path_features(graph: nx.Graph) -> tuple[float, float]:
    """精确计算LCC平均路径和全图平均归一化中介中心性。

    对无向、无权简单图，每个可达点对对全部中间节点的中介贡献之和
    恰为 d(s,t)-1；因此可以由精确最短路径计算均值，避免重复求所有
    节点的中介值。已与nx.betweenness_centrality(normalized=True)核对。
    不可达点对贡献为零；归一化分母使用全图n，与NetworkX一致。
    """
    n = len(graph)
    lcc = max(nx.connected_components(graph), key=len)
    path_sum = 0
    between_sum = 0
    for source, distances in nx.all_pairs_shortest_path_length(graph):
        between_sum += sum(distance - 1 for target, distance in distances.items()
                           if target != source)
        if source in lcc:
            path_sum += sum(distances.values())
    size = len(lcc)
    apl = path_sum / (size * (size - 1)) if size > 1 else 0.0
    bc = between_sum / (n * (n - 1) * (n - 2)) if n > 2 else 0.0
    return float(apl), float(bc)


def extract_features(graph: nx.Graph) -> np.ndarray:
    """20维，顺序及统计约定与仓库Python候选特征一致；不静默吞错。"""
    if graph.is_directed() or nx.number_of_selfloops(graph) or graph.is_multigraph():
        raise ValueError("This experiment requires simple undirected unweighted graphs")
    nodes = list(graph)
    deg = np.array([graph.degree(u) for u in nodes], dtype=float)
    triangles = nx.triangles(graph)
    clustering = np.array([2.0 * triangles[u] / (graph.degree(u) * (graph.degree(u) - 1))
                           if graph.degree(u) >= 2 else 0.0 for u in nodes])
    neighbor_dict = nx.average_neighbor_degree(graph)
    neighbor = np.array([neighbor_dict[u] for u in nodes])
    # egonet中的边 = 与中心相连的边 + 邻居之间的边(即中心参与的三角形)。
    ego = np.array([graph.degree(u) + triangles[u] for u in nodes])
    apl, bc = path_features(graph)
    if graph.number_of_edges() == 0:
        assort = 0.0
    else:
        endpoint_degrees = {graph.degree(u) for u in nodes if graph.degree(u) > 0}
        assort = float(nx.degree_assortativity_coefficient(graph)) if len(endpoint_degrees) > 1 else 0.0
    if not math.isfinite(assort):
        raise ValueError("Unexpected non-finite degree assortativity")
    counts = np.unique(deg, return_counts=True)[1]
    probabilities = counts / len(deg)
    entropy = float(-(probabilities * np.log2(probabilities)).sum())
    features = np.array(four_stats(deg) + four_stats(clustering) + four_stats(neighbor)
                        + four_stats(ego) + [apl, assort, entropy, bc])
    if features.shape != (20,) or not np.isfinite(features).all():
        raise ValueError("Invalid feature vector")
    return features


def graph_parameters(setting: str, model: str, n: int) -> dict:
    if setting not in SETTINGS or model not in MODELS or n <= 6:
        raise ValueError((setting, model, n))
    if model == "ER":
        return {"p": 0.1 if setting == "original_parameters" else 6.0 / (n - 1)}
    if model == "BA":
        return {"m": 3}
    return {"k": 6, "p": 0.1}


def graph_seed(cfg: Config, setting: str, split: str, model: str, size_index: int) -> int:
    # 不同设置/划分/模型/规模使用不同整数种子；恢复运行仍能重建同一张图。
    if split not in ("train", "test"):
        raise ValueError(split)
    suffix = (SETTINGS.index(setting) * 2 + (split == "test")) * 30000
    suffix += MODELS.index(model) * 10000 + size_index
    return int(cfg.seed * 1000000 + suffix)


def generate_graph(model: str, n: int, parameters: dict, seed: int) -> nx.Graph:
    if model == "ER":
        return nx.erdos_renyi_graph(n, parameters["p"], seed=seed)
    if model == "BA":
        return nx.barabasi_albert_graph(n, parameters["m"], seed=seed)
    return nx.watts_strogatz_graph(n, parameters["k"], parameters["p"], seed=seed)


def build_dataset(cfg: Config, setting: str, split: str, directory: Path):
    sizes = cfg.train_sizes if split == "train" else cfg.test_sizes
    rows = []
    cache = directory / "cache" / split
    cache.mkdir(parents=True, exist_ok=True)
    for model in MODELS:
        for index, n in enumerate(sizes):
            seed = graph_seed(cfg, setting, split, model, index)
            parameters = graph_parameters(setting, model, n)
            record_id = f"{setting}_{split}_{model}_{n}_{seed}"
            destination = cache / f"{model}_{n}.json"
            print(f"  {setting} {split} {model} N={n}", flush=True)
            if destination.exists():
                row = json.loads(destination.read_text(encoding="utf-8"))
                if row["record_id"] != record_id or row["parameters"] != json.dumps(parameters, sort_keys=True):
                    raise ValueError(f"Cache mismatch: {destination}")
            else:
                graph = generate_graph(model, n, parameters, seed)
                features = extract_features(graph)
                row = {
                    "record_id": record_id, "setting": setting, "split": split,
                    "model": model, "n": n, "graph_seed": seed,
                    "parameters": json.dumps(parameters, sort_keys=True),
                    "edges": graph.number_of_edges(),
                    "actual_mean_degree": 2 * graph.number_of_edges() / n,
                    "lcc_nodes": len(max(nx.connected_components(graph), key=len)),
                }
                row.update(dict(zip(FEATURE_NAMES, features.tolist())))
                write_json(destination, row)
            rows.append(row)
    write_csv(directory / f"{split}_features.csv", rows)
    X = np.array([[row[name] for name in FEATURE_NAMES] for row in rows])
    y = np.array([row["model"] for row in rows])
    if not np.isfinite(X).all():
        raise ValueError("Dataset contains invalid features")
    return X, y, rows


def classifier():
    # 每个CV训练折单独拟合Scaler；最终模型只在全部训练数据上拟合。
    return make_pipeline(StandardScaler(), SVC(kernel="rbf", C=1.0, gamma="scale"))


def cv_accuracy(X, y, mask, folds) -> float:
    if not np.any(mask):
        raise ValueError("No features selected")
    return float(cross_val_score(classifier(), X[:, mask], y, cv=folds,
                                 scoring="accuracy", n_jobs=1, error_score="raise").mean())


def select_features(X_train, y_train, cfg: Config, setting: str, directory: Path):
    """连续全局最优PSO，位置>0.5选中；目标仅用训练集CV误差。"""
    cv_seed = (cfg.seed + SETTINGS.index(setting)) % (2**32)
    folds = list(StratifiedKFold(n_splits=cfg.folds, shuffle=True,
                                random_state=cv_seed).split(X_train, y_train))
    rng = np.random.default_rng(np.random.SeedSequence([cfg.seed, SETTINGS.index(setting), 91]))
    position = rng.uniform(0, 1, (cfg.particles, 20))
    position[0] = 0.75  # 将完整20维候选作为一个可用基线。
    velocity = np.zeros_like(position)
    pbest = position.copy()
    pbest_key = [(float("-inf"), -21)] * cfg.particles
    best_key = (float("-inf"), -21)
    best_position = None
    scores = {}
    history = []
    for iteration in range(cfg.iterations + 1):
        for i in range(cfg.particles):
            mask = position[i] > 0.5
            count = int(mask.sum())
            if count < cfg.min_features:
                key = (-1.0, -count)
            else:
                mask_key = tuple(bool(v) for v in mask)
                if mask_key not in scores:
                    scores[mask_key] = cv_accuracy(X_train, y_train, mask, folds)
                # 相同CV准确率时优先更少特征；不使用测试集打破并列。
                key = (scores[mask_key], -count)
            if key > pbest_key[i]:
                pbest_key[i] = key
                pbest[i] = position[i].copy()
            if key > best_key:
                best_key = key
                best_position = position[i].copy()
        history.append({"iteration": iteration, "training_cv_accuracy": best_key[0],
                        "feature_count": -best_key[1]})
        print(f"  PSO {iteration}/{cfg.iterations}: internal CV={best_key[0]:.4f}, "
              f"features={-best_key[1]}", flush=True)
        if iteration < cfg.iterations:
            r1, r2 = rng.random(position.shape), rng.random(position.shape)
            velocity = (cfg.w * velocity + cfg.c1 * r1 * (pbest - position)
                        + cfg.c2 * r2 * (best_position - position))
            position = np.clip(position + velocity, 0.0, 1.0)
    mask = best_position > 0.5
    result = {
        "selected_indices_zero_based": np.flatnonzero(mask).tolist(),
        "selected_features": [name for name, keep in zip(FEATURE_NAMES, mask) if keep],
        "feature_count": int(mask.sum()),
        "training_cv_accuracy_for_selection_only": best_key[0],
        "cv_seed": cv_seed,
        "folds": [{"train_indices": tr.tolist(), "validation_indices": va.tolist()}
                  for tr, va in folds],
        "objective": "minimize mean training-CV error; equal accuracy: fewer features",
        "position_update": "continuous PSO; clip positions to [0,1]; threshold >0.5",
        "unique_masks_evaluated": len(scores),
    }
    write_json(directory / "feature_selection.json", result)
    write_csv(directory / "pso_training_history.csv", history)
    return mask, result


def fit_models(X_train, y_train, selected_mask):
    models = {}
    for name, mask in (("all_20", np.ones(20, dtype=bool)), ("pso_selected", selected_mask)):
        fitted = classifier().fit(X_train[:, mask], y_train)
        models[name] = (mask.copy(), fitted)
    return models


def evaluate_models(models, X_test, y_test, records, setting, cfg, directory):
    summary, per_class, predictions = [], [], []
    prediction_columns = {}
    for name, (mask, fitted) in models.items():
        predicted = fitted.predict(X_test[:, mask])
        prediction_columns[name] = predicted
        correct = int(np.count_nonzero(predicted == y_test))
        summary.append({
            "profile": cfg.profile,
            "result_type": "debug_only" if cfg.profile == "smoke" else "independent_test",
            "setting": setting, "features": name, "feature_count": int(mask.sum()),
            "train_n": 3 * len(cfg.train_sizes), "test_n": len(y_test), "correct": correct,
            "accuracy": correct / len(y_test), "accuracy_percent": 100 * correct / len(y_test),
        })
        cm = confusion_matrix(y_test, predicted, labels=list(MODELS))
        write_csv(directory / f"confusion_{name}.csv", [
            {"true_class": label, **{f"pred_{v}": int(cm[i, j]) for j, v in enumerate(MODELS)}}
            for i, label in enumerate(MODELS)
        ])
        for label in MODELS:
            keep = y_test == label
            per_class.append({"setting": setting, "features": name, "class": label,
                              "test_n": int(keep.sum()),
                              "correct": int(np.count_nonzero(predicted[keep] == y_test[keep])),
                              "accuracy": float(np.mean(predicted[keep] == y_test[keep]))})
    for i, record in enumerate(records):
        predictions.append({
            "record_id": record["record_id"], "n": record["n"], "true_class": y_test[i],
            "graph_seed": record["graph_seed"], "actual_mean_degree": record["actual_mean_degree"],
            "pred_all_20": prediction_columns["all_20"][i],
            "pred_pso_selected": prediction_columns["pso_selected"][i],
        })
    write_csv(directory / "predictions.csv", predictions)
    write_csv(directory / "per_class_accuracy.csv", per_class)
    return summary


def run(cfg: Config, output_root: Path) -> Path:
    versions = {name: importlib.metadata.version(name)
                for name in ("numpy", "scipy", "scikit-learn", "networkx", "joblib")}
    versions["python"] = platform.python_version()
    manifest = {
        "config": asdict(cfg), "versions": versions,
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "settings": {
            "original_parameters": "ER p=0.1; BA m=3; WS k=6,p=0.1",
            "matched_mean_degree": "ER p=6/(N-1); BA m=3; WS k=6,p=0.1",
        },
        "feature_order": FEATURE_NAMES,
        "feature_conventions": "std ddof=0; skew bias=False; kurtosis fisher=False,bias=False; "
                               "constant skew/kurtosis=0; undefined regular-graph assortativity=0; "
                               "path length on LCC; normalized betweenness mean on full graph; entropy log2",
        "test_protocol": "Fresh graph seeds; models and feature selection frozen before loading test data. "
                         "All-20 and PSO use identical train/test graphs within each setting. "
                         "Both settings independently train and select features. No aggregate across settings.",
        "training_size_choice": "paper profile follows manuscript Table 3 (100 sizes), "
                                "not downloaded config.py (50 sizes)",
    }
    fingerprint = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:12]
    output = output_root / cfg.profile / f"seed_{cfg.seed}_{fingerprint}"
    output.mkdir(parents=True, exist_ok=True)
    manifest_file = output / "manifest.json"
    if manifest_file.exists():
        old = json.loads(manifest_file.read_text(encoding="utf-8"))
        if old.get("status") == "complete":
            print(f"This exact run is already complete. Results: {output}")
            return output
    manifest["status"] = "running"
    write_json(manifest_file, manifest)
    summary = []
    for setting in SETTINGS:
        directory = output / setting
        directory.mkdir(exist_ok=True)
        print(f"\nSETTING: {setting}", flush=True)
        X_train, y_train, train_records = build_dataset(cfg, setting, "train", directory)
        selected_mask, selection = select_features(X_train, y_train, cfg, setting, directory)
        fitted_models = fit_models(X_train, y_train, selected_mask)
        joblib.dump({"models": fitted_models, "feature_selection": selection}, directory / "frozen_models.joblib")
        print("  Models frozen. Generating/loading independent test graphs.", flush=True)
        X_test, y_test, test_records = build_dataset(cfg, setting, "test", directory)
        if {r["graph_seed"] for r in train_records} & {r["graph_seed"] for r in test_records}:
            raise AssertionError("Train/test graph seeds overlap")
        summary.extend(evaluate_models(fitted_models, X_test, y_test, test_records, setting, cfg, directory))
    write_csv(output / "classification_summary.csv", summary)
    manifest["status"] = "complete"
    write_json(manifest_file, manifest)
    print("\nCompleted: " + str(output / "classification_summary.csv"))
    if cfg.profile == "smoke":
        print("DEBUG ONLY: these small-graph scores are not paper results.")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", choices=("smoke", "paper"), default="smoke")
    parser.add_argument("--seed", type=int, default=20261014)
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).resolve().parent / "results_classification_control")
    args = parser.parse_args()
    cfg = make_config(args.profile, args.seed)
    print(f"Profile={cfg.profile}; train={3*len(cfg.train_sizes)}; test={3*len(cfg.test_sizes)} per setting.")
    if cfg.profile == "paper":
        print("Exact features on graphs up to N=10000 can be slow. Progress is cached after each graph.")
    try:
        run(cfg, args.output.resolve())
    except KeyboardInterrupt:
        print("\nInterrupted. Finished graph features are cached; rerun the same command to resume.")
        raise SystemExit(130)


if __name__ == "__main__":
    main()
