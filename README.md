# model-json-guard

Validate JSONL model responses against a JSON schema and quarantine rows that fail. Valid rows are copied to an optional output file; invalid rows are written with line numbers and error paths.

python -m model_guard responses.jsonl --schema examples/schema.json

Exit codes: 0 when every row is valid, 1 when any row is quarantined, 2 for input or schema errors.

Run the unit tests with:

python -m unittest discover -s tests -v
