# Factory agent files -> the --agents JSON, with StructuredOutput added to each tool list.
import json, pathlib, sys
out = {}
for f in sys.argv[1:]:
    _, head, body = pathlib.Path(f).read_text().split('---\n', 2)
    m = dict(l.split(': ', 1) for l in head.strip().splitlines())
    out[m['name']] = {'description': m['description'], 'prompt': body, 'model': m['model'],
                      'tools': m['tools'].split(', ') + ['StructuredOutput']}
print(json.dumps(out))
