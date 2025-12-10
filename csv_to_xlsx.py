import argparse
import csv
from openpyxl import Workbook


def convert(csv_path, xlsx_path):
    wb = Workbook()
    ws = wb.active
    with open(csv_path, 'r', encoding='utf-8', newline='') as cf:
        reader = csv.reader(cf)
        for r, row in enumerate(reader, start=1):
            ws.append(row)
    wb.save(xlsx_path)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Convert CSV to XLSX')
    p.add_argument('csv', nargs='?', default='output.csv', help='Input CSV file')
    p.add_argument('xlsx', nargs='?', default='output.xlsx', help='Output XLSX file')
    args = p.parse_args()
    convert(args.csv, args.xlsx)
    print(f'Wrote {args.xlsx}')
