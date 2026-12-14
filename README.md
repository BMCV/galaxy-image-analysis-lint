# galaxy-image-analysis-lint

[![Coverage](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/kostrykin/fff2bce97225bf905bae26d517a6c41c/raw/gialint.json)](https://github.com/BMCV/galaxy-image-analysis-lint/actions/workflows/testsuite.yml)
[![PyPI](https://img.shields.io/pypi/v/gialint)](http://pypi.org/p/gialint)

Example usage:
```bash
python -m gialint --tool_path ../galaxy-image-analysis/tools/
```

Run tests:
```bash
python -m unittest
```

Container requirements are checked when present: GIA401 requires both Docker and
Singularity images, and GIA402 requires each image to have an explicit tag other
than `latest`. Tags in URL paths may use an encoded colon (`%3A`). These checks
do not verify that a tag is immutable or that an image is available.
