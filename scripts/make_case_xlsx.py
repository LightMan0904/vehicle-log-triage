#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Create or append the six-field problem summary workbook (tester view).

Fields: 现象 / 影响 / 定位 / 疑似机制（待开发确认） / 处理与验证 / 复盘
(one case per row)

Input JSON:
{
  "sheet": "工作中印象深刻的问题",
  "cases": [
    {"现象": "...", "影响": "...", "定位": "...",
     "疑似机制（待开发确认）": "...", "处理与验证": "...", "复盘": "..."}
  ]
}

Note: this is a TESTER-side summary. The "疑似机制" column is written as a
hypothesis pending developer confirmation; it is not a code-level root cause.

Usage:
    python make_case_xlsx.py --write-template cases.json     # 生成空白模板
    python make_case_xlsx.py --out cases.xlsx --json cases.json
    python make_case_xlsx.py --out cases.xlsx --json cases.json --append

Requires: openpyxl  (pip install openpyxl)
"""
import argparse
import json
import sys
import unicodedata

FIELDS = ['现象', '影响', '定位', '疑似机制（待开发确认）', '处理与验证', '复盘']
WIDTHS = [24, 26, 44, 36, 34, 44]
TEMPLATE = {
    'sheet': '工作中印象深刻的问题',
    'cases': [{
        '现象': '• 时间/操作/预期 vs 实际（3~5 行，带 1~3 条日志原文）',
        '影响': '• 业务后果、风险等级、现场表现',
        '定位': '• 定界结论：哪一层/哪一方/证据是什么\n• 测试怎么缩小范围：先排除什么 → 再定界到什么 → 用了什么工具/对照',
        '疑似机制（待开发确认）': '• 测试已确认：…（现象/差异/失败点）\n• 待开发确认：…（代码层面为什么）',
        '处理与验证': '• 开发修复 + 测试回归验证/补用例；还建议补什么',
        '复盘': '• 做对什么、踩了什么坑、沉淀了什么方法/用例',
    }],
}


def text_units(s):
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in str(s))


def est_lines(text, width):
    usable = max(width * 1.05, 5)
    n = 0
    for para in str(text).split('\n'):
        n += max(1, int(-(-text_units(para) // usable)))
    return n


def main():
    ap = argparse.ArgumentParser(description='six-field problem summary workbook')
    ap.add_argument('--out', help='output .xlsx')
    ap.add_argument('--json', help='input cases JSON')
    ap.add_argument('--append', action='store_true', help='append to existing workbook/sheet')
    ap.add_argument('--write-template', action='store_true', help='write a template JSON and exit')
    args = ap.parse_args()

    if args.write_template:
        target = args.json or 'cases-template.json'
        with open(target, 'w', encoding='utf-8') as f:
            json.dump(TEMPLATE, f, ensure_ascii=False, indent=2)
        print('template written: %s' % target)
        return 0

    if not args.out or not args.json:
        ap.print_help()
        return 1

    try:
        from openpyxl import Workbook, load_workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        raise SystemExit('openpyxl is required:  pip install openpyxl')

    data = json.load(open(args.json, encoding='utf-8-sig'))
    sheet_name = data.get('sheet') or '工作中印象深刻的问题'
    cases = data.get('cases') or []

    header_font = Font(name='微软雅黑', size=10.5, bold=True, color='7F0000')
    body_font = Font(name='微软雅黑', size=9.5, color='000000')
    thin = Side(style='thin', color='C9C9C9')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill('solid', fgColor='FBE5E5')
    wrap = Alignment(wrap_text=True, vertical='top', horizontal='left')
    center = Alignment(wrap_text=True, vertical='center', horizontal='center')

    if args.append:
        wb = load_workbook(args.out)
        ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.create_sheet(sheet_name)
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = sheet_name

    if ws.max_row == 1 and ws.cell(row=1, column=1).value is None:
        for c, name in enumerate(FIELDS, start=1):
            cell = ws.cell(row=1, column=c, value=name)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center
            cell.border = border
        ws.row_dimensions[1].height = 30
    for c, w in enumerate(WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(c)].width = w

    for case in cases:
        r = ws.max_row + 1
        lines = 1
        for c, name in enumerate(FIELDS, start=1):
            cell = ws.cell(row=r, column=c, value=case.get(name, ''))
            cell.font = body_font
            cell.alignment = wrap
            cell.border = border
            lines = max(lines, est_lines(case.get(name, ''), WIDTHS[c - 1]))
        ws.row_dimensions[r].height = min(409, max(26, lines * 13.2 + 8))

    ws.freeze_panes = 'A2'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    wb.save(args.out)
    print('saved: %s  (sheet=%s, cases=%d)' % (args.out, sheet_name, len(cases)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
