"""Reproduce two illustrative charts. All inputs are synthetic, not research data.

Python 3.13 and reportlab 4.5.1:
    python plot_demo.py --input results.csv --output-dir .
"""
import argparse
import csv
from pathlib import Path
from reportlab import rl_config
from reportlab.graphics import renderPDF
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, String
from reportlab.lib import colors


def generate(input_path, output_dir):
    rl_config.invariant = True
    with Path(input_path).open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for field, title, label, upper in [('loss', 'Illustrative training loss', 'Loss (arbitrary units)', 1.4),
                                      ('accuracy', 'Illustrative validation accuracy', 'Accuracy (fraction)', 1.0)]:
        drawing = Drawing(700, 420)
        drawing.add(String(55, 388, 'SYNTHETIC EXAMPLE / FOR INTERFACE TESTING', fontName='Helvetica-Bold', fontSize=10, fillColor=colors.HexColor('#97552b')))
        drawing.add(String(55, 359, title, fontName='Helvetica-Bold', fontSize=21, fillColor=colors.HexColor('#24463c')))
        plot = LinePlot()
        plot.x, plot.y, plot.width, plot.height = 70, 85, 560, 230
        plot.data = [[(float(row['epoch']), float(row[prefix+'_'+field])) for row in rows] for prefix in ('baseline', 'trial')]
        plot.joinedLines = 1
        plot.lines[0].strokeColor = colors.HexColor('#8a9ca8')
        plot.lines[1].strokeColor = colors.HexColor('#24755d')
        plot.lines.strokeWidth = 2.5
        plot.xValueAxis.valueMin, plot.xValueAxis.valueMax, plot.xValueAxis.valueStep = 1, 8, 1
        plot.yValueAxis.valueMin, plot.yValueAxis.valueMax, plot.yValueAxis.valueStep = 0, upper, 0.2
        plot.xValueAxis.labels.fontName = plot.yValueAxis.labels.fontName = 'Helvetica'
        drawing.add(plot)
        drawing.add(String(340, 55, 'Epoch', textAnchor='middle', fontSize=11))
        drawing.add(String(70, 329, label, fontSize=10, fillColor=colors.HexColor('#53685e')))
        for x, name, color in [(440, 'Baseline', '#8a9ca8'), (550, 'Trial', '#24755d')]:
            drawing.add(Line(x, 335, x+22, 335, strokeColor=colors.HexColor(color), strokeWidth=2.5))
            drawing.add(String(x+28, 331, name, fontSize=10))
        drawing.add(String(55, 20, 'Invented values. These curves demonstrate editing and reproduction files, not scientific findings.', fontSize=9, fillColor=colors.HexColor('#53685e')))
        path = output_dir / f'{field}.pdf'
        renderPDF.drawToFile(drawing, str(path), title=title, author='Papertrail synthetic example')
        paths.append(path)
    return paths


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', default='results.csv')
    parser.add_argument('--output-dir', default='.')
    args = parser.parse_args()
    for path in generate(args.input, args.output_dir):
        print(path)
