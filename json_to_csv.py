import argparse
import csv
import json
import sys

DEFAULT_FIELDS = [
    'item_id', 'title', 'url', 'link_identifier', 'image_src', 'image_srcset', 'image_alt',
    'badge', 'price_now', 'price_was', 'price_range', 'heart_aria_label', 'add_aria_label', 'options_url',
    'data_attrs'
]


def load_json_file(path):
    text = open(path, 'r', encoding='utf-8').read().strip()
    # handle files that may include markdown code fences
    if text.startswith('```'):
        # remove leading ```... and trailing ```
        parts = text.split('\n', 1)
        # try to find closing fence
        if parts and parts[0].startswith('```'):
            # remove first line fence
            text2 = parts[1]
            if text2.rfind('```') != -1:
                text = text2[:text2.rfind('```')].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        print(f"Failed to parse JSON file '{path}': {e}")
        sys.exit(1)


def to_csv(json_path, csv_path, fields=None):
    data = load_json_file(json_path)
    if not isinstance(data, list):
        print("Expected a JSON array at top level")
        sys.exit(1)

    fields = fields or DEFAULT_FIELDS

    with open(csv_path, 'w', newline='', encoding='utf-8') as cf:
        writer = csv.DictWriter(cf, fieldnames=fields)
        writer.writeheader()
        for item in data:
            row = {}
            for f in fields:
                if f == 'data_attrs':
                    # serialize data_attrs dict if present
                    v = item.get('data_attrs')
                    if isinstance(v, dict):
                        row[f] = json.dumps(v, ensure_ascii=False)
                    else:
                        row[f] = v if v is not None else ''
                else:
                    val = item.get(f)
                    # if value is a list or dict, serialize to JSON
                    if isinstance(val, (dict, list)):
                        row[f] = json.dumps(val, ensure_ascii=False)
                    else:
                        row[f] = val if val is not None else ''
            writer.writerow(row)
    print(f"Wrote {len(data)} rows to {csv_path}")


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Convert scraper output JSON to CSV')
    p.add_argument('json', nargs='?', default='output.json', help='Path to JSON file')
    p.add_argument('csv', nargs='?', default='output.csv', help='Output CSV file path')
    args = p.parse_args()
    to_csv(args.json, args.csv)
