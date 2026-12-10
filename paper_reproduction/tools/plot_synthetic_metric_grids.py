r"""Cached synthetic curves: separate degree/clustering KS 3x2 figures and centralities 3x6.
All figures use a uniform 9.5 pt font at their intended print width.
Legends are below the plots; standard y axes label only 0.1, 0.5, 0.9.
All KS panels have the same height. The clustering panels at average degree 10
use y limits [0,0.6] and label y=0.2,0.4,0.6. No 0.5 reference lines are drawn.
Spearman panels share one average-degree label per row and omit panel letters.
The five original sampling ratios, saved means and standard deviations,
solid curves and white-filled marker shapes are preserved.
No simulations or threshold estimates are performed.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd


PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "data/metric_summary.csv"
OUTPUT = PROJECT / "figures"
RATIOS = np.array([0.1, 0.3, 0.5, 0.7, 0.9])
METHODS = {
    "random": {"label": "Random", "color": "#003153", "marker": "s"},
    "bfs": {"label": "BFS", "color": "#FF0000", "marker": "o"},
    "rmsc": {"label": "RMSC", "color": "#20B982", "marker": "^"},
}
FAMILIES = {
    "KS": {
        "KS_Degree": "Degree distribution",
        "KS_Clustering": "Clustering coefficient",
    },
    "Spearman": {
        "Spearman_Degree": "Degree centrality",
        "Spearman_Closeness": "Closeness centrality",
        "Spearman_Betweenness": "Betweenness centrality",
    },
}
METRICS = {key: label for family in FAMILIES.values() for key, label in family.items()}


def load_data(path):
    if not path.is_file():
        raise FileNotFoundError(f"Saved CSV not found: {path}")
    data = pd.read_csv(path)
    keys = ["GraphType", "AvgDegreeTarget", "Method", "TargetRatio"]
    missing = set(keys + [metric + suffix for metric in METRICS
                          for suffix in ("_Mean", "_Std")]) - set(data.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")
    if data.duplicated(keys).any():
        raise ValueError("Duplicate experimental conditions in the source")
    actual = set(data[keys[:3]].itertuples(index=False, name=None))
    expected = set(itertools.product(("ER", "BA"), (10, 20, 30), METHODS))
    if actual != expected:
        raise ValueError("Missing or unexpected network/method groups")
    selected = data.loc[np.isclose(data["TargetRatio"].to_numpy(float)[:, None],
                                   RATIOS[None, :], rtol=0, atol=1e-9).any(axis=1)].copy()
    for identity, group in selected.groupby(keys[:3]):
        x = np.sort(group["TargetRatio"].to_numpy(float))
        if len(x) != 5 or not np.allclose(x, RATIOS, rtol=0, atol=1e-9):
            raise ValueError(f"Expected exactly five retained sampling points: {identity}")
    for metric in METRICS:
        values = selected[metric + "_Mean"].to_numpy(float)
        lower = 0 if metric.startswith("KS_") else -1
        if not np.isfinite(values).all() or np.any((values < lower) | (values > 1)):
            raise ValueError(f"Invalid raw values: {metric}")
        errors = selected[metric + "_Std"].to_numpy(float)
        if not np.isfinite(errors).all() or np.any(errors < 0):
            raise ValueError(f"Invalid saved standard deviations: {metric}")
    return selected


def out_of_window_counts(data):
    return {metric: int(((data[metric + "_Mean"] < .1) |
                         (data[metric + "_Mean"] > .9)).sum())
            for metric in METRICS}


def y_limits(data, y_window):
    if y_window == "strict":
        return (0.1, 0.9)
    values = data[[metric + "_Mean" for metric in METRICS]].to_numpy(float)
    # Both families share one complete viewing range. Leave marker clearance
    # at actual extrema; tick labels still omit 0.0 and 1.0.
    return min(0.0, float(values.min()) - 0.02), max(1.0, float(values.max())) + 0.02


def set_style():
    plt.rcParams.update({
        "font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"],
        "mathtext.fontset": "stix", "font.size": 9.5,
        "pdf.fonttype": 42, "ps.fonttype": 42,
        "axes.unicode_minus": True, "figure.facecolor": "white", "axes.facecolor": "white",
    })


FONT_SIZE = 9.5
# Layout dimensions in points; keep panels and printed fonts at their current size.
ROW_GAP_PT = 14
PANEL_BOTTOM_PT = 35
XLABEL_Y_PT = 15
LEGEND_Y_PT = 5
LEGEND_COLUMN_SPACING = 1.45
LEGEND_HANDLE_LENGTH = 2.3
LEGEND_HANDLE_TEXT_PAD = .4
# Extra canvas below the last legend row; all internal positions stay fixed.
EXPORT_BOTTOM_PADDING_PT = 4.0
FIGURE_AUDITS = {}


def build_figure(data, family, limits, metric_key=None):
    metrics = list(FAMILIES[family].items())
    if family == "KS":
        assert metric_key in FAMILIES[family]
        metrics = [(metric_key, FAMILIES[family][metric_key])]
        width = 246*72/72.27
        columns, rows = 2, 3
        positions = [32, 145]
        panel_width, panel_height = 94, 48
        row_tops = [PANEL_BOTTOM_PT + panel_height + (rows-1-r)*(panel_height+ROW_GAP_PT)
                    for r in range(rows)]
        panel_heights = [panel_height] * rows
        title_y, network_y = [], [row_tops[0]+7]
        height = network_y[0]+12
        ticks = RATIOS
    else:
        width = 510*72/72.27
        columns, rows = 6, 3
        positions = [32 + 79 * c for c in range(columns)]
        panel_width, panel_height = 69, 54
        row_tops = [PANEL_BOTTOM_PT + panel_height + (rows-1-r)*(panel_height+ROW_GAP_PT)
                    for r in range(rows)]
        panel_heights = [panel_height] * rows
        title_y, network_y = [row_tops[0]+31] * 3, [row_tops[0]+15] * 3
        height = row_tops[0]+48
        ticks = np.array([.1, .5, .9])
    xlabel_y, legend_y = XLABEL_Y_PT, LEGEND_Y_PT
    fig = plt.figure(figsize=(width/72, height/72))
    axes = [[fig.add_axes([positions[col]/width,
                           (row_tops[row]-panel_heights[row])/height,
                           panel_width/width, panel_heights[row]/height])
             for col in range(columns)] for row in range(rows)]
    center = (positions[0]+positions[-1]+panel_width)/2
    def figure_text(x, y, text, **kwargs):
        return fig.text(x/width, y/height, text, fontsize=FONT_SIZE,
                        ha="center", va="baseline", **kwargs)
    handles = [Line2D([], [], color=style["color"], linestyle="-", linewidth=1.0,
                     marker=style["marker"], markerfacecolor="white", markersize=4.5,
                     label=style["label"]) for style in METHODS.values()]
    legend = fig.legend(handles=handles, loc="center", bbox_to_anchor=(center/width,legend_y/height),
               ncol=3, frameon=False, fontsize=FONT_SIZE,
               handlelength=LEGEND_HANDLE_LENGTH,
               columnspacing=10.0 if family == "Spearman" else LEGEND_COLUMN_SPACING,
               handletextpad=LEGEND_HANDLE_TEXT_PAD, borderaxespad=0, borderpad=0)
    audits = []
    for mi, (metric, metric_label) in enumerate(metrics):
        c0 = 0 if family == "KS" else mi*2
        r0 = 0
        if family != "KS":
            figure_text((positions[c0]+positions[c0+1]+panel_width)/2,
                        title_y[mi],metric_label)
        for ni, network in enumerate(("ER", "BA")):
            col = c0+ni
            figure_text(positions[col]+panel_width/2,network_y[mi],f"{network} networks")
            for di, degree in enumerate((10, 20, 30)):
                row = r0+di
                ax = axes[row][col]
                ax.set_xlim(.07,.93)  # Clearance for unchanged hollow endpoint markers.
                clustering_first_row = family == "KS" and metric == "KS_Clustering" and degree == 10
                panel_limits = (0.0, 0.6) if clustering_first_row else limits
                y_ticks = np.array([.2, .4, .6]) if clustering_first_row else np.array([.1, .5, .9])
                if clustering_first_row and network == "ER":
                    y_ticks = np.array([.0, .2, .4, .6])
                ax.set_ylim(*panel_limits)
                ax.set_xticks(ticks)
                ax.set_yticks(y_ticks)
                ax.tick_params(axis="both",direction="in",top=True,right=True,
                               labeltop=False,labelright=False,labelsize=FONT_SIZE,
                               length=2.5,width=.6,pad=2)
                ax.tick_params(axis="y",labelleft=(col == 0))
                for spine in ax.spines.values():
                    spine.set_linewidth(.6)
                ax.grid(False)
                subset=data.loc[(data["GraphType"]==network)&(data["AvgDegreeTarget"]==degree)]
                for method,style in METHODS.items():
                    group=subset.loc[subset["Method"]==method].sort_values("TargetRatio")
                    x=group["TargetRatio"].to_numpy(float)
                    mean=group[metric+"_Mean"].to_numpy(float)
                    std=group[metric+"_Std"].to_numpy(float)
                    if clustering_first_row:
                        assert (mean-std).min() >= panel_limits[0]
                        assert (mean+std).max() <= panel_limits[1]
                    bars=ax.errorbar(x,mean,yerr=std,ecolor=style["color"],
                                     elinewidth=.5,capsize=1.6,capthick=.5,barsabove=False,
                                     color=style["color"],linestyle="-",linewidth=.9,zorder=2,
                                     label=f"{network}|{degree}|{metric}|{method}")
                    points,=ax.plot(x,mean,linestyle="none",zorder=3,
                                   marker=style["marker"],markersize=3.5,markerfacecolor="white",
                                   markeredgecolor=style["color"],markeredgewidth=.75,
                                   label="_method_markers")
                    assert np.array_equal(points.get_xdata(),x)
                    assert np.array_equal(points.get_ydata(),mean)
                    for j,segment in enumerate(bars.lines[2][0].get_segments()):
                        assert np.array_equal(segment[:,0],[x[j],x[j]])
                        assert np.array_equal(segment[:,1],[mean[j]-std[j],mean[j]+std[j]])
                    audits.append(dict(metric=metric,network=network,degree=degree,method=method,
                                       row=row,column=col,means=mean.tolist(),std=std.tolist(),
                                       y_limits=list(panel_limits),y_ticks=y_ticks.tolist(),
                                       unchanged_data=True))
                # if family == "KS":
                #     ax.text(0,1.04,f"({chr(97+row*columns+col)})",transform=ax.transAxes,
                #             va="bottom",fontsize=FONT_SIZE)
                #     ax.text(.97,.95,rf"$\langle k\rangle={degree}$",transform=ax.transAxes,
                #             va="top",ha="right",fontsize=FONT_SIZE)
    if family == "KS":
        for row, degree in enumerate((10, 20, 30)):
            if metric_key == "KS_Degree":
                col, x, y, ha, va = 0, .04, .08, "left", "bottom"
            else:
                col, x, y, ha, va = 1, .96, .94, "right", "top"
            axes[row][col].text(x, y, rf"$\langle k\rangle={degree}$",
                             transform=axes[row][col].transAxes, fontsize=FONT_SIZE,
                             ha=ha, va=va)
    if family == "Spearman":
        for row, degree in enumerate((10, 20, 30)):
            axes[row][0].text(.04,.96,rf"$\langle k\rangle={degree}$",
                             transform=axes[row][0].transAxes,fontsize=FONT_SIZE,
                             ha="left",va="top")
    xlabel = figure_text(center,xlabel_y,"Sampling ratio")
    fig.text(9/width,(row_tops[0]+row_tops[-1]-panel_height)/2/height,
             "KS distance" if family=="KS" else "Spearman coefficient",rotation=90,
             ha="center",va="center",fontsize=FONT_SIZE)
    fig.canvas.draw()
    renderer=fig.canvas.get_renderer()
    legend_bounds = legend.get_window_extent(renderer)
    xlabel_bounds = xlabel.get_window_extent(renderer)
    if legend_bounds.x0 < 0 or legend_bounds.x1 > fig.bbox.width:
        raise ValueError("Legend is wider than the figure. Reduce LEGEND_COLUMN_SPACING or LEGEND_HANDLE_LENGTH.")
    assert legend_bounds.y0 >= 0 and legend_bounds.y1 < xlabel_bounds.y0, "Legend/title overlap"
    for row_index in range(1, rows):
        for col in range(columns):
            previous_ticks = [t.get_window_extent(renderer) for t in axes[row_index-1][col].get_xticklabels() if t.get_visible()]
            current_panel_top = axes[row_index][col].get_window_extent(renderer).y1
            assert all(box.y0 > current_panel_top for box in previous_ticks), "Row gap is too small"
    from matplotlib.text import Text
    for label in fig.findobj(Text):
        if label.get_visible() and label.get_text():
            assert label.get_fontsize()==FONT_SIZE
            bounds=label.get_window_extent(renderer)
            assert bounds.x0>=0 and bounds.y0>=0 and bounds.x1<=fig.bbox.width and bounds.y1<=fig.bbox.height, label.get_text()
    for row in axes:
        for ax in row:
            for labels in [ax.get_xticklabels(),ax.get_yticklabels()]:
                boxes=[label.get_window_extent(renderer) for label in labels if label.get_visible() and label.get_text()]
                for i,a in enumerate(boxes):
                    for b in boxes[i+1:]:assert not a.overlaps(b), 'Tick labels overlap'
            boxes=[t.get_window_extent(renderer) for t in ax.texts]
            for i, a in enumerate(boxes):
                assert all(not a.overlaps(b) for b in boxes[i+1:]), 'Panel labels overlap'
    for row in range(1,rows):
        for col in range(columns):
            previous=[t.get_window_extent(renderer) for t in axes[row-1][col].get_xticklabels() if t.get_visible()]
            current=[t.get_window_extent(renderer) for t in axes[row][col].texts]
            assert all(not a.overlaps(b) for a in previous for b in current), 'Adjacent row text overlap'
    FIGURE_AUDITS[metric_key or family]=dict(font_size_pt=FONT_SIZE,figure_size_pt=[width,height],
                              layout=[rows,columns],axis_ticks=ticks.tolist(),legend="bottom",
                              legend_layout=dict(columnspacing=LEGEND_COLUMN_SPACING,handlelength=LEGEND_HANDLE_LENGTH,handletextpad=LEGEND_HANDLE_TEXT_PAD,
                                                 bottom_panel_y_pt=PANEL_BOTTOM_PT,xlabel_baseline_pt=XLABEL_Y_PT,legend_center_pt=LEGEND_Y_PT),
                              row_gap_pt=ROW_GAP_PT,
                              panel_heights_pt=panel_heights,reference_lines=False,
                              panel_letters=any(t.get_text().startswith("(") for row in axes for ax in row for t in ax.texts),
                              average_degree_labels=("inside first panel of each row, lower left" if metric_key == "KS_Degree"
                                                     else "inside second panel of each row, upper right" if family == "KS"
                                                     else "inside first panel of each row, upper left"),
                              series=audits,points=len(audits)*5)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--y-window", choices=("full", "strict"), default="full")
    args = parser.parse_args()
    if args.dpi < 72:
        parser.error("--dpi must be at least 72")
    try:
        data = load_data(args.data)
    except (FileNotFoundError, ValueError) as exc:
        parser.exit(2, f"ERROR: {exc}\n")
    outside = out_of_window_counts(data)
    limits = y_limits(data, args.y_window)
    print(f"Original values outside [0.1,0.9]: {sum(outside.values())} / 450", flush=True)
    print(f"Viewing mode: {args.y_window}; default y limits: {limits}; clustering at degree 10: [0,0.6], ticks 0.2,0.4,0.6. All KS panels have equal height; no reference lines.", flush=True)
    if args.y_window == "strict":
        print("WARNING: Those out-of-window points will be visually cropped; their values are NOT changed.", flush=True)
    set_style()
    args.output.mkdir(parents=True, exist_ok=True)
    suffix_tag = "_cropped" if args.y_window == "strict" else ""
    for family, metric_key, stem in (("KS", "KS_Degree", "synthetic_KS_degree_3x2"),
                                     ("KS", "KS_Clustering", "synthetic_KS_clustering_3x2"),
                                     ("Spearman", None, "synthetic_Spearman_3x6")):
        fig = build_figure(data, family, limits, metric_key)
        for extension in ("png", "pdf"):
            target = args.output / f"{stem}{suffix_tag}.{extension}"
            # Extend only the exported bottom edge, without moving any artist.
            from matplotlib.transforms import Bbox
            export_bbox = Bbox.from_extents(
                0, -EXPORT_BOTTOM_PADDING_PT / 72,
                fig.get_figwidth(), fig.get_figheight())
            fig.savefig(target, dpi=args.dpi, facecolor="white",
                        bbox_inches=export_bbox, pad_inches=0)
            print(f"Saved: {target}", flush=True)
        plt.close(fig)
    info = {
        "source": str(args.data.resolve()),
        "source_sha256": hashlib.sha256(args.data.read_bytes()).hexdigest(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "values": "Original saved means at the five selected TargetRatio values only",
        "selected_ratios": RATIOS.tolist(), "render_validation": FIGURE_AUDITS,
        "y_tick_labels": "Leftmost column only", "reference_line_legend": False,
        "y_viewing_mode": args.y_window, "y_limits": limits,
        "points_outside_strict_window": outside,
        "layout": {"KS_Degree": "3x2", "KS_Clustering": "3x2", "Spearman": "3x6"},
        "average_degrees": [10, 20, 30], "KS_order": "Separate degree and clustering figures; rows 10/20/30; ER then BA columns",
        "Spearman_order": "Each centrality occupies adjacent ER/BA columns; rows 10/20/30",
        "families": FAMILIES, "methods": METHODS, "method_line_style": "solid",
        "reference_line": None,
        "threshold_estimation": "None: five-point previews do not re-estimate Table 1 values",
        "error_bars": True, "error_bar_definition": "Saved mean +/- one standard deviation (*_Std)",
        "error_bar_style": {"elinewidth": 0.5, "capsize": 1.6, "capthick": 0.5},
        "marker_facecolor": "white", "curves": 90, "data_points": 450,
    }
    (args.output / f"plot_info{suffix_tag}.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print("Done. Replotted cached data only; no experiments or manuscript edits.")


if __name__ == "__main__":
    main()
