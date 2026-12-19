# galaxy-image-analysis-lint

[![Coverage](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/kostrykin/fff2bce97225bf905bae26d517a6c41c/raw/gialint.json)](https://github.com/BMCV/galaxy-image-analysis-lint/actions/workflows/testsuite.yml)
[![PyPI](https://img.shields.io/pypi/v/gialint)](http://pypi.org/p/gialint)

Install giatools from Bioconda or from GitHub before installing gialint, since
giatools is not published on PyPI:

```bash
python -m pip install 'git+https://github.com/BMCV/giatools.git@0.7.3'
python -m pip install gialint
```

Example usage:
```bash
python -m gialint --tool_path ../galaxy-image-analysis/tools/
```

GIA110–GIA114 check each image input for test coverage unless its corresponding
validator is present. Tests must reference local files in the tool's `test-data`
directory. Images and their axes are read using giatools. Its OME-Zarr backend
requires Python 3.11 or later; on Python 3.10, OME-Zarr images cannot establish
coverage. Unknown axes, unsupported formats, and unreadable files cannot
establish coverage; inspection failures are included in the diagnostic. Tests
expecting failure do not count as coverage.

Run tests:
```bash
python -m unittest
```
