"""Generate the clearly synthetic demo summary. No scientific measurements."""
import argparse
import csv
from pathlib import Path


def summarize(input_path, output_path):
    with Path(input_path).open(newline='') as stream:
        last = list(csv.DictReader(stream))[-1]
    with Path(output_path).open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['Model', 'Final loss', 'Final accuracy'])
        for model in ('baseline', 'trial'):
            writer.writerow([model.capitalize(), last[model + '_loss'], last[model + '_accuracy']])
    return Path(output_path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path('summary.csv'))
    args = parser.parse_args()
    summarize(args.input, args.output)
