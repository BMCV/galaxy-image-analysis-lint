# galaxy-image-analysis-lint

[![Coverage](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/kostrykin/fff2bce97225bf905bae26d517a6c41c/raw/gialint.json)](https://github.com/BMCV/galaxy-image-analysis-lint/actions/workflows/testsuite.yml)
[![PyPI](https://img.shields.io/pypi/v/gialint)](http://pypi.org/p/gialint)

Install from PyPI (Python 3.11 or later):

```bash
python -m pip install gialint
```

Example usage:
```bash
python -m gialint --tool_path ../galaxy-image-analysis/tools/
```

See [codes.md](codes.md) for the lint codes and their descriptions.

Run tests:
```bash
python -m unittest
```
