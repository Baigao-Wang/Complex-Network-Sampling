"""Plot saved real-network results: metric rows and network columns.

Run: python tools/plot_realworld_curve_matrix.py

Data are the original CSV means and sample standard deviations of valid trials.
Nothing is resampled, clipped, or smoothed. The PDF is sized at approximately
the final REVTeX two-column width; an EPS production copy is also written.
"""
import argparse
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.textpath import TextPath
from matplotlib.font_manager import FontProperties
import numpy as np

PROJECT = Path(__file__).resolve().parents[1]
WIDTH = 510*72/72.27
FONT_FAMILY, FONT_SIZE = 'Times New Roman', 9.5
# Compact rows; only the bottom row displays horizontal tick labels.
PANEL_HEIGHT_PT = 54
ROW_GAP_PT = 10
PANEL_BOTTOM_PT = 44
TITLE_GAP_PT = 9
TOP_PADDING_PT = 7
HEIGHT = PANEL_BOTTOM_PT + 5*PANEL_HEIGHT_PT + 4*ROW_GAP_PT + TITLE_GAP_PT + TOP_PADDING_PT
# Match the physical legend/footer dimensions used by synthetic Figs. 2-4.
XLABEL_Y_PT = 25
LEGEND_Y_PT = 15
LEGEND_COLUMN_SPACING = 10.0
LEGEND_HANDLE_LENGTH = 2.3
LEGEND_HANDLE_TEXT_PAD = .4
METHODS = ['Random', 'BFS', 'RMSC']
COLORS = ['#003153', '#FF0000', '#20B982']
MARKERS = ['s', 'o', '^']
NETWORKS = ['Euroroad', 'USgrid', 'Netscience', 'Yeast', 'Facebook']
METRICS = ['degree distribution', 'clustering coefficient', 'degree centrality',
           'closeness centrality', 'betweenness centrality']
Y_LABEL_GROUPS = [('KS distance', 0, 1), ('Spearman correlations', 2, 4)]
# Rows follow METRICS; columns follow NETWORKS. Restore the independent
# scales from the original five network PDFs, extending b1, b4, and e5 to
# include the requested ticks. Euroroad closeness retains its current limits.
YLIMS = [
    [(-.10, 1.00), (-.10, .90), (-.10, 1.00), (-.10, .90), (-.10, .75)],
    [(-.01, .20), (-.025, .225), (-.10, 1.00), (-.02, .20), (-.05, .60)],
    [(.10, 1.10), (.10, 1.10), (.25, 1.10), (.20, 1.10), (.775, 1.025)],
    [(-.30, 1.10), (-.10, 1.10), (-.10, 1.10), (.10, 1.10), (-.40, 1.20)],
    [(-.10, 1.10), (0., 1.10), (.25, 1.10), (.10, 1.10), (.50, 1.10)],
]
# Use at most three major ticks on each axis, with one decimal place.
YTICKS = [
    [[0, .5, 1], [0, .4, .8], [0, .5, 1], [0, .4, .8], [0, .3, .6]],
    [[0, .10, .20], [0, .10, .20], [0, .5, 1], [0, .10, .20], [0, .3, .6]],
    [[.2, .6, 1], [.2, .6, 1], [.4, .7, 1], [.2, .6, 1], [.8, .9, 1]],
    [[0, .5, 1], [0, .5, 1], [0, .5, 1], [.2, .6, 1], [-.4, .4, 1.2]],
    [[0, .5, 1], [0, .5, 1], [.4, .7, 1], [.2, .6, 1], [.5, .8, 1.1]],
]
XTICKS = [.1, .5, .9]


def build(data_path, output_path):
    dataset = json.loads(data_path.read_text(encoding='utf-8'))
    assert [n['name'] for n in dataset['networks']] == NETWORKS
    for network in dataset['networks']:
        assert [m['name'] for m in network['metrics']] == METRICS
    plt.rcParams.update({
        'font.family': [FONT_FAMILY], 'font.size': FONT_SIZE,
        'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'none',
        'axes.linewidth': .55, 'axes.labelcolor': 'black',
        'text.color': 'black', 'xtick.color': 'black', 'ytick.color': 'black',
    })
    figure = plt.figure(figsize=(WIDTH/72, HEIGHT/72), facecolor='white')
    # Leave space for left-side tick labels in all five columns.
    positions = [44+95.8*ni for ni in range(5)]
    panel_width, panel_height = 74.8, PANEL_HEIGHT_PT
    row_tops = [PANEL_BOTTOM_PT + panel_height + (4-mi)*(panel_height+ROW_GAP_PT)
                for mi in range(5)]

    def text(x, y, value, align='left', vertical='baseline', rotation=0):
        return figure.text(x/WIDTH, y/HEIGHT, value, fontsize=FONT_SIZE,
                           fontfamily=FONT_FAMILY, ha=align, va=vertical,
                           rotation=rotation)

    handles = [Line2D([], [], color=color, linestyle='-', linewidth=1.0,
                     marker=marker, markersize=4.5, markerfacecolor='white',
                     markeredgewidth=1.0, label=method)
               for method, color, marker in zip(METHODS, COLORS, MARKERS)]
    legend = figure.legend(handles=handles, loc='center',
                  bbox_to_anchor=((positions[0]+positions[-1]+panel_width)/2/WIDTH, LEGEND_Y_PT/HEIGHT),
                  ncol=3, frameon=False, fontsize=FONT_SIZE, columnspacing=LEGEND_COLUMN_SPACING,
                  handlelength=LEGEND_HANDLE_LENGTH, handletextpad=LEGEND_HANDLE_TEXT_PAD, borderaxespad=0, borderpad=0)
    for ni, network in enumerate(dataset['networks']):
        text(positions[ni]+panel_width/2, row_tops[0]+TITLE_GAP_PT, network['name'], align='center')
    for label, first_row, last_row in Y_LABEL_GROUPS:
        center_y = (row_tops[first_row]+row_tops[last_row]-panel_height)/2
        text(10, center_y, label, align='center', vertical='center', rotation=90)

    audits = []
    count = 0
    for mi, metric_name in enumerate(METRICS):
        top = row_tops[mi]
        for ni, network in enumerate(dataset['networks']):
            metric = network['metrics'][mi]
            assert metric['name'] == metric_name
            x = np.asarray(metric['ratio'], dtype=float)
            assert np.allclose(x, np.arange(1, 11)/10, atol=1e-14, rtol=0)
            ax = figure.add_axes([positions[ni]/WIDTH, (top-panel_height)/HEIGHT,
                                  panel_width/WIDTH, panel_height/HEIGHT])
            ax.set_xlim(0, 1.04)
            ax.set_ylim(*YLIMS[mi][ni])
            ax.set_xticks(XTICKS)
            if mi == 4:
                ax.set_xticklabels([f'{value:.1f}' for value in XTICKS])
            else:
                ax.tick_params(labelbottom=False)
            yticks = YTICKS[mi][ni]
            ax.set_yticks(yticks)
            tick_labels = [f'{value:.1f}' for value in yticks]
            assert len(set(tick_labels)) == len(tick_labels)
            ax.set_yticklabels(tick_labels)
            assert len(ax.get_xticks()) <= 3 and len(ax.get_yticks()) <= 3
            ax.tick_params(axis='both', which='major', direction='in',
                           top=True, right=True, length=2.5, width=.5,
                           pad=2, labelsize=FONT_SIZE)
            ax.grid(False)
            for method, color, marker in zip(METHODS, COLORS, MARKERS):
                values = metric['methods'][method]
                mean, std = np.asarray(values['mean']), np.asarray(values['std'])
                assert len(mean) == len(std) == len(x) == 10
                assert np.all(np.isfinite(mean)) and np.all(np.isfinite(std)) and np.all(std >= 0)
                assert np.min(mean-std) >= YLIMS[mi][ni][0] and np.max(mean+std) <= YLIMS[mi][ni][1]
                bars = ax.errorbar(x, mean, yerr=std, fmt='none', ecolor=color,
                                  elinewidth=.5, capsize=1.6, capthick=.5, zorder=2)
                line, = ax.plot(x, mean, color=color, linestyle='-', linewidth=.9,
                                marker=marker, markersize=3.5,
                                markeredgewidth=.75, markerfacecolor='white', zorder=3)
                assert np.array_equal(line.get_xdata(), x)
                assert np.array_equal(line.get_ydata(), mean)
                # Include marker radius and half the outline width in edge clearance.
                marker_radius_pt = (line.get_markersize()+line.get_markeredgewidth())/2
                x0, x1 = ax.get_xlim()
                y0, y1 = ax.get_ylim()
                assert np.all((x-x0)/(x1-x0)*panel_width >= marker_radius_pt)
                assert np.all((x1-x)/(x1-x0)*panel_width >= marker_radius_pt)
                assert np.all((mean-y0)/(y1-y0)*panel_height >= marker_radius_pt)
                assert np.all((y1-mean)/(y1-y0)*panel_height >= marker_radius_pt)
                segments = bars.lines[2][0].get_segments()
                assert len(segments) == 10
                for i, segment in enumerate(segments):
                    assert np.array_equal(segment[:, 0], [x[i], x[i]])
                    assert np.array_equal(segment[:, 1], [mean[i]-std[i], mean[i]+std[i]])
                count += len(mean)
                audits.append({'row_index':mi, 'column_index':ni, 'row_label':metric_name,
                               'column_label':network['name'],
                               'network':network['name'], 'metric':metric_name,
                               'method':method, 'color':color, 'marker':marker,
                               'point_count':len(mean), 'plotted_values_unchanged':True,
                               'ylim':list(ax.get_ylim()), 'yticks':yticks,
                               'errorbar_endpoints_verified':True, 'errorbars_fit_axes':True,
                               'marker_outlines_fit_axes':True})
    assert count == 750 and len(figure.axes) == 25
    xlabel = text((positions[0]+positions[-1]+panel_width)/2, XLABEL_Y_PT, 'Sampling ratio', align='center')
    # Actual glyph height, rather than nominal font size, is the APS criterion.
    font = FontProperties(family=FONT_FAMILY, size=FONT_SIZE)
    glyph_height_mm = min(TextPath((0, 0), c, prop=font).get_extents().height
                          for c in '0125KS') * 25.4/72
    assert glyph_height_mm >= 2
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    # Every visible text item, including ticks and legend entries, uses one font and size.
    from matplotlib.text import Text
    for label in figure.findobj(Text):
        if label.get_visible() and label.get_text():
            assert label.get_fontsize() == FONT_SIZE
            assert label.get_fontfamily() == [FONT_FAMILY]
    for label in figure.texts:
        bounds = label.get_window_extent(renderer)
        assert bounds.x0 >= 0 and bounds.y0 >= 0
        assert bounds.x1 <= figure.bbox.width and bounds.y1 <= figure.bbox.height, ('Text outside canvas', label.get_text())
    legend_bounds = legend.get_window_extent(renderer)
    assert legend_bounds.y0 >= 0
    assert legend_bounds.y1 < xlabel.get_window_extent(renderer).y0
    # Check tick-label clearance after restoring labels to every column.
    for index, ax in enumerate(figure.axes):
        mi, ni = divmod(index, 5)
        visible = [t for t in ax.get_yticklabels() if t.get_visible() and t.get_text()]
        boxes = [t.get_window_extent(renderer) for t in visible]
        for lower, upper in zip(boxes, boxes[1:]):
            assert lower.y1 <= upper.y0, ('Overlapping y labels', mi, ni)
        if ni:
            previous = figure.axes[index-1].get_window_extent(renderer)
            assert all(box.x0 > previous.x1 for box in boxes), ('Column label overlap', mi, ni)
        if mi:
            above = figure.axes[index-5]
            above_boxes = [t.get_window_extent(renderer) for t in above.get_yticklabels()
                           if t.get_visible() and t.get_text()]
            assert max(box.y1 for box in boxes) < min(box.y0 for box in above_boxes), ('Row label overlap', mi, ni)
        boxes = [t.get_window_extent(renderer) for t in ax.get_xticklabels()
                 if t.get_visible() and t.get_text()]
        assert all(a.x1 < b.x0 for a, b in zip(boxes, boxes[1:])), ('Overlapping x labels', mi, ni)
        if mi < 4:
            below = figure.axes[index+5].get_window_extent(renderer)
            assert all(box.y0 > below.y1 for box in boxes), ('X labels overlap next row', mi, ni)
        else:
            assert all(box.y0 > xlabel.get_window_extent(renderer).y1 for box in boxes), ('X label overlap', ni)
    output_path.parent.mkdir(exist_ok=True, parents=True)
    figure.savefig(output_path, metadata={
        'Title':'Real-world network sampling: metric rows and network columns',
        'Subject':'Original saved CSV means and sample standard deviations; colors and markers match manuscript Figs. 2--4.',
    })
    figure.savefig(output_path.with_suffix('.eps'))
    figure.savefig(output_path.with_suffix('.png'), dpi=300)
    plt.close(figure)
    audit = {
        'panels':25, 'points':count,
        'orientation':{'rows':METRICS, 'columns':NETWORKS},
        'figure_size_pt':[WIDTH, HEIGHT], 'uniform_font_family':FONT_FAMILY,
        'uniform_font_pt':FONT_SIZE, 'smallest_font_pt':FONT_SIZE,
        'column_labels':NETWORKS,
        'y_label_groups':[{'label':label, 'rows':[first+1,last+1]} for label,first,last in Y_LABEL_GROUPS],
        'panel_letters':False, 'legend_position':'bottom inside figure',
        'panel_size_pt':[panel_width,panel_height],
        'row_gap_pt':ROW_GAP_PT, 'title_gap_pt':TITLE_GAP_PT,
        'xlabel_baseline_pt':XLABEL_Y_PT, 'legend_center_pt':LEGEND_Y_PT, 'legend_columnspacing':LEGEND_COLUMN_SPACING,
        'legend_handlelength':LEGEND_HANDLE_LENGTH, 'legend_handletextpad':LEGEND_HANDLE_TEXT_PAD, 'bottom_panel_y_pt':PANEL_BOTTOM_PT,
        'tick_label_clearance_verified':True, 'legend_clearance_verified':True,
        'y_limits_per_panel':YLIMS, 'y_ticks_per_panel':YTICKS,
        'y_tick_labels':'Three per panel in all five columns, each with one decimal place; no Euroroad closeness -0.2 label',
        'maximum_major_tick_count_per_axis':3,
        'x_tick_labels':XTICKS, 'x_tick_labels_visible_on':'Bottom row only',
        'x_limits_unchanged':[0,1.04], 'all_original_sampling_ratios_retained':True,
        'minimum_checked_capital_or_numeral_height_mm':glyph_height_mm,
        'curve_linewidth_pt':.9, 'errorbar_linewidth_pt':.5,
        'marker_size_pt':3.5, 'marker_size_mm':3.5*25.4/72,
        'data_sha256':hashlib.sha256(data_path.read_bytes()).hexdigest(), 'series':audits,
    }
    audit_path = output_path.parent.parent/'tools/realworld_curve_render_validation.json'
    audit_path.write_text(json.dumps(audit, indent=2), encoding='utf-8')
    print(f'Wrote {output_path}; all 750 means and error bars unchanged, axes and row/column mapping verified.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=PROJECT/'tools/realworld_curve_data.json')
    parser.add_argument('--output', type=Path, default=PROJECT/'figures/realworld_curve_matrix.pdf')
    args = parser.parse_args()
    build(args.data, args.output)
