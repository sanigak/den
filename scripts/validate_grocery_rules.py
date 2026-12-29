"""DOC: shopping_list#validation"""
import argparse
from collections import Counter
import csv
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'infonet'))
from myapp.grocery_rules import AISLES, rule_category


def main():
    parser = argparse.ArgumentParser(description='Score the local grocery classifier against a labeled master CSV.')
    parser.add_argument('master', type=Path)
    args = parser.parse_args()
    canonical, originals = Counter(), Counter()

    def score(counts, name, expected):
        result = rule_category(name)
        outcome = 'fallback' if result is None else 'correct' if result == expected else 'wrong'
        counts[outcome] += 1

    with args.master.open(encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        if not {'item', 'section', 'source_values'}.issubset(reader.fieldnames or []):
            parser.error('Expected item, section and source_values columns.')
        for row in reader:
            if not row['item'] or row['section'] not in AISLES:
                parser.error(f'Invalid item or aisle on row {reader.line_num}.')
            score(canonical, row['item'], row['section'])
            for original in row['source_values'].split(';'):
                if name := original.strip():
                    score(originals, name, row['section'])

    for label, counts in [('Canonical items', canonical), ('Source values', originals)]:
        print(f"{label}: {counts['correct']}/{counts.total()} correct, {counts['wrong']} wrong, "
              f"{counts['fallback']} sent to fallback")


if __name__ == '__main__':
    main()
