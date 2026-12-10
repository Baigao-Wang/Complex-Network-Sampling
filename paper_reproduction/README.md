# Reproducing the manuscript results

Run the commands below from this directory. The scripts were verified with Python 3.11.5. The plot scripts use Times New Roman from the operating system.

## Figures 2–5

Install the dependencies with "pip install numpy==2.4.6 matplotlib==3.11.2 pandas==3.0.6". Then run:

    python tools/plot_synthetic_metric_grids.py
    python tools/plot_realworld_curve_matrix.py

The source inputs are the saved sampling summaries in "data/" and the plotting payload "tools/realworld_curve_data.json", which contains the means and standard deviations of Figure 5. The scripts redraw the existing results and write PDFs to "figures/".

## Table IV

Install the required versions with "pip install numpy==2.4.6 scikit-learn==1.9.1 joblib==1.6.0 scipy==1.17.1". Then run:

    python tools/evaluate_fixed_original_10.py --run-dir data/classification --output table_iv

The four feature CSVs supply the training and independent test sets for the two settings. The included "classification_summary.csv" contains the two all-feature baseline rows used by the evaluator. The expected numbers of correct predictions for Evaluations I–IV are 149, 150, 150, and 150 out of 150, respectively.

The input feature CSVs were generated using "tools/run_classification_control.py --profile paper --seed 20261014" with the versions in the included manifest (including NetworkX 3.6.1). The generator also runs a PSO comparison of its own. Use the separate evaluator above to obtain the ten-feature results reported in Table IV.
