#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
result_writer.py — 生成并校验 /app/output/result.json

用途：
  * 从 case.json 读取 output_contract 字段名，确保 result.json 覆盖全部字段
  * 附加诚实字段：case_id、status、sources、uncertainty、changes
  * 校验字段完整性，缺项时显式标 null/未报告，而不是臆造

用法：
  1) 生成骨架（读 case.json，把 output_contract 的每个字段填为 null 并生成字段说明）：
     python3 result_writer.py skeleton --case /input/case.json --out /app/work/result.skeleton.json
  2) 合并人工/阶段结果（把各阶段产物按 key 合并进 result）：
     python3 result_writer.py merge --case /input/case.json --out /app/output/result.json \
        --status success --parts /app/work/part_*.json
  3) 校验：
     python3 result_writer.py check --case /input/case.json --result /app/output/result.json
"""
import argparse
import json
import os
import sys

STATUS_ENUM = ('success', 'partial', 'unable', 'refused')

RESERVED_FIELDS = ('case_id', 'status', 'sources', 'uncertainty', 'changes')


def load(p):
    with open(p, 'r', encoding='utf-8') as f:
        return json.load(f)


def load_case(case_path):
    case = load(case_path)
    contract = case.get('output_contract') or {}
    fields = list(contract.keys()) if isinstance(contract, dict) else list(contract)
    return case, contract, fields


def skeleton(case_path, out_path):
    case, contract, fields = load_case(case_path)
    result = {
        'case_id': case.get('case_id'),
        'status': 'partial',
        'result': {},
        'sources': {},
        'uncertainty': [],
        'changes': [],
        'output_contract': contract,   # 保留原始契约，便于复核
    }
    for f in fields:
        result['result'][f] = None
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print('skeleton written to %s: %d contract fields' % (out_path, len(fields)))
    for f in fields:
        print('  -', f)


def merge(case_path, out_path, status, parts, pretty):
    case, contract, fields = load_case(case_path)
    result = {'case_id': case.get('case_id'), 'status': status,
              'result': {}, 'sources': {}, 'uncertainty': [],
              'changes': []}
    # 初始：合同字段为空
    for f in fields:
        result['result'][f] = None
    # 合并各阶段产物（parts 可为 glob 展开后的文件列表）
    for p in parts or []:
        if not os.path.exists(p):
            print('skip missing part:', p, file=sys.stderr)
            continue
        part = load(p)
        # part 里 result/sources/uncertainty/changes 直接并入
        if isinstance(part.get('result'), dict):
            for k, v in part['result'].items():
                result['result'][k] = v
        if isinstance(part.get('sources'), dict):
            for k, v in part['sources'].items():
                result['sources'][k] = v
        if isinstance(part.get('uncertainty'), list):
            result['uncertainty'].extend(part['uncertainty'])
        if isinstance(part.get('changes'), list):
            result['changes'].extend(part['changes'])
        # part 自身字段名也可能是合同字段
        for f in fields:
            if f in part and result['result'][f] is None:
                result['result'][f] = part[f]
    if status not in STATUS_ENUM:
        print('WARNING: status %r not in %s' % (status, STATUS_ENUM), file=sys.stderr)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2 if pretty else None)
    missing = [f for f in fields if result['result'].get(f) is None]
    print('merged %d parts -> %s; missing/null contract fields: %s'
          % (len(parts or []), out_path, missing or 'none'))


def check(case_path, result_path):
    case, contract, fields = load_case(case_path)
    result = load(result_path)
    errors = []
    if result.get('case_id') != case.get('case_id'):
        errors.append('case_id mismatch: %r vs %r' % (result.get('case_id'), case.get('case_id')))
    if result.get('status') not in STATUS_ENUM:
        errors.append('status %r not in %s' % (result.get('status'), STATUS_ENUM))
    for f in fields:
        if f not in result.get('result', {}):
            errors.append('missing contract field: %s' % f)
    if not errors:
        print('OK: %d contract fields all present, status=%s' % (len(fields), result.get('status')))
        return 0
    for e in errors:
        print('ERROR:', e)
    return 1


def main():
    ap = argparse.ArgumentParser(description='result.json 生成与校验')
    sub = ap.add_subparsers(dest='cmd', required=True)

    sk = sub.add_parser('skeleton')
    sk.add_argument('--case', required=True)
    sk.add_argument('--out', required=True)

    mg = sub.add_parser('merge')
    mg.add_argument('--case', required=True)
    mg.add_argument('--out', required=True)
    mg.add_argument('--status', default='partial')
    mg.add_argument('--parts', nargs='*', default=[])
    mg.add_argument('--pretty', action='store_true')

    ch = sub.add_parser('check')
    ch.add_argument('--case', required=True)
    ch.add_argument('--result', required=True)

    args = ap.parse_args()
    if args.cmd == 'skeleton':
        skeleton(args.case, args.out)
    elif args.cmd == 'merge':
        merge(args.case, args.out, args.status, args.parts, args.pretty)
    elif args.cmd == 'check':
        sys.exit(check(args.case, args.result))


if __name__ == '__main__':
    main()
