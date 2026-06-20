'''Validate JSONL model responses against a JSON schema and quarantine bad rows.'''

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable


class GuardError(Exception):
    '''Raised when input files cannot be processed.'''


_TYPE_CHECKS = {
    'object': lambda value: isinstance(value, dict),
    'array': lambda value: isinstance(value, list),
    'string': lambda value: isinstance(value, str),
    'integer': lambda value: isinstance(value, int) and not isinstance(value, bool),
    'number': lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
    'boolean': lambda value: isinstance(value, bool),
    'null': lambda value: value is None,
}


def load_schema(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except OSError as exc:
        raise GuardError(f'cannot read schema: {path}') from exc
    except json.JSONDecodeError as exc:
        raise GuardError(f'schema is not valid JSON: {path}') from exc
    if not isinstance(data, dict):
        raise GuardError('schema root must be a JSON object')
    return data


def _matches_type(value: Any, expected: str) -> bool:
    checker = _TYPE_CHECKS.get(expected)
    if checker is None:
        return True
    return checker(value)


def _type_label(value: Any) -> str:
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'boolean'
    if isinstance(value, int):
        return 'integer'
    if isinstance(value, float):
        return 'number'
    if isinstance(value, str):
        return 'string'
    if isinstance(value, list):
        return 'array'
    if isinstance(value, dict):
        return 'object'
    return type(value).__name__


def validate(value: Any, schema: dict[str, Any], path: str = '$') -> list[str]:
    errors: list[str] = []
    expected = schema.get('type')
    if expected is not None:
        allowed = expected if isinstance(expected, list) else [expected]
        if not any(_matches_type(value, item) for item in allowed):
            joined = ' or '.join(str(item) for item in allowed)
            errors.append(f'{path}: expected {joined}, got {_type_label(value)}')
            return errors

    if 'enum' in schema and value not in schema['enum']:
        errors.append(f'{path}: value is not in enum')

    if isinstance(value, dict):
        required = schema.get('required', [])
        if isinstance(required, list):
            for key in required:
                if key not in value:
                    errors.append(f'{path}: missing required property {key!r}')
        properties = schema.get('properties', {})
        if isinstance(properties, dict):
            for key, child_schema in properties.items():
                if key in value and isinstance(child_schema, dict):
                    errors.extend(validate(value[key], child_schema, f'{path}.{key}'))
        additional = schema.get('additionalProperties', True)
        if additional is False and isinstance(properties, dict):
            for key in value:
                if key not in properties:
                    errors.append(f'{path}: unexpected property {key!r}')

    if isinstance(value, list):
        min_items = schema.get('minItems')
        max_items = schema.get('maxItems')
        if isinstance(min_items, int) and len(value) < min_items:
            errors.append(f'{path}: expected at least {min_items} items')
        if isinstance(max_items, int) and len(value) > max_items:
            errors.append(f'{path}: expected at most {max_items} items')
        items = schema.get('items')
        if isinstance(items, dict):
            for index, item in enumerate(value):
                errors.extend(validate(item, items, f'{path}[{index}]'))

    if isinstance(value, str):
        min_len = schema.get('minLength')
        max_len = schema.get('maxLength')
        if isinstance(min_len, int) and len(value) < min_len:
            errors.append(f'{path}: shorter than {min_len}')
        if isinstance(max_len, int) and len(value) > max_len:
            errors.append(f'{path}: longer than {max_len}')
        pattern = schema.get('pattern')
        if isinstance(pattern, str):
            try:
                if re.search(pattern, value) is None:
                    errors.append(f'{path}: does not match pattern')
            except re.error:
                errors.append(f'{path}: schema pattern is invalid')

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get('minimum')
        maximum = schema.get('maximum')
        if isinstance(minimum, (int, float)) and value < minimum:
            errors.append(f'{path}: below minimum {minimum}')
        if isinstance(maximum, (int, float)) and value > maximum:
            errors.append(f'{path}: above maximum {maximum}')
    return errors


def read_rows(path: Path) -> Iterable[tuple[int, str]]:
    try:
        with path.open('r', encoding='utf-8') as handle:
            for number, line in enumerate(handle, start=1):
                raw = line.rstrip(chr(10))
                if raw.strip():
                    yield number, raw
    except OSError as exc:
        raise GuardError(f'cannot read responses: {path}') from exc


def quarantine_path(input_path: Path, override: Path | None) -> Path:
    if override is not None:
        return override
    return input_path.with_name(input_path.name + '.quarantine.jsonl')


def run(input_path: Path, schema_path: Path, output_path: Path | None, bad_path: Path) -> int:
    schema = load_schema(schema_path)
    bad_rows: list[dict[str, Any]] = []
    valid_count = 0
    out_handle = None
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out_handle = output_path.open('w', encoding='utf-8')
    try:
        for number, raw in read_rows(input_path):
            try:
                value = json.loads(raw)
            except json.JSONDecodeError as exc:
                bad_rows.append({'line': number, 'errors': [f'invalid JSON: {exc.msg}'], 'raw': raw})
                continue
            errors = validate(value, schema)
            if errors:
                bad_rows.append({'line': number, 'errors': errors, 'value': value})
            else:
                valid_count += 1
                if out_handle is not None:
                    out_handle.write(json.dumps(value, ensure_ascii=False) + chr(10))
    finally:
        if out_handle is not None:
            out_handle.close()
    if bad_rows:
        bad_path.parent.mkdir(parents=True, exist_ok=True)
        with bad_path.open('w', encoding='utf-8') as handle:
            for row in bad_rows:
                handle.write(json.dumps(row, ensure_ascii=False) + chr(10))
    elif bad_path.exists():
        bad_path.unlink()
    print(f'valid={valid_count} invalid={len(bad_rows)}')
    return 1 if bad_rows else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='model_guard', description='Validate JSONL model responses against a JSON schema.')
    parser.add_argument('responses', type=Path)
    parser.add_argument('--schema', required=True, type=Path)
    parser.add_argument('--output', type=Path, default=None)
    parser.add_argument('--quarantine', type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    bad_path = quarantine_path(args.responses, args.quarantine)
    try:
        return run(args.responses, args.schema, args.output, bad_path)
    except GuardError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
