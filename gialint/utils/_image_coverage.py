import ast
import logging
from contextlib import contextmanager
from itertools import islice
from pathlib import Path

import numpy as np
from giatools.io import (
    CorruptFileError,
    UnsupportedFileError,
    imreadraw,
    peek_num_images_in_file,
)
from ome_zarr.io import parse_url
from ome_zarr.reader import (
    Labels,
    Multiscales,
    Reader,
)

IMAGE_FORMATS = frozenset((
    'tif', 'tiff', 'ome.tiff', 'zarr', 'ome.zarr', 'ome_zarr', 'png', 'jpg', 'jpeg',
))

_VALIDATOR_EXPRESSIONS = {
    name: ast.dump(ast.parse(expression, mode='eval'), include_attributes=False)
    for name, expression in {
        'is_single_channel': 'getattr(value.metadata, "channels", None) in (None, \'\') '
                             'or int(value.metadata.channels) < 2',
        'is_single_frame': 'getattr(value.metadata, "frames", None) in (None, \'\') '
                           'or int(value.metadata.frames) < 2',
        'is_2d': 'getattr(value.metadata, "depth", None) in (None, \'\') '
                 'or int(value.metadata.depth) < 2',
        'is_3d': 'getattr(value.metadata, "depth", None) in (None, \'\') '
                 'or int(value.metadata.depth) >= 2',
        'is_binary': 'getattr(value.metadata, "num_unique_values", None) in (None, \'\') '
                     'or int(value.metadata.num_unique_values) <= 2',
    }.items()
}


class _OmeZarrVersionWarningFilter(logging.Filter):

    def filter(self, record):
        return not (
            record.name == 'ome_zarr.io'
            and record.levelno == logging.WARNING
            and record.getMessage() == 'version mismatch: detected: FormatV04, requested: FormatV05'
        )


@contextmanager
def _ignore_omezarr_v04_warning():
    logger = logging.getLogger('ome_zarr.io')
    warning_filter = _OmeZarrVersionWarningFilter()
    logger.addFilter(warning_filter)
    try:
        yield
    finally:
        logger.removeFilter(warning_filter)


def _has_validator(param, name):
    if param.find(f'./expand[@macro="validators/{name}"]') is not None:
        return True
    for validator in param.findall('./validator[@type="expression"]'):
        try:
            expression = ast.dump(ast.parse((validator.text or '').strip(), mode='eval'), include_attributes=False)
        except SyntaxError:
            continue
        if expression == _VALIDATOR_EXPRESSIONS[name]:
            return True
    return False


def _name(node):
    return node.get('name') or node.get('argument', '').removeprefix('--').replace('-', '_')


def _test_values(param, test):
    # Follow the input's containers in each test, including all repeat instances.
    ancestors = list(param.iterancestors())
    ancestors = ancestors[:next(i for i, node in enumerate(ancestors) if node.tag == 'inputs')]
    scopes = [test]
    for node in reversed(ancestors):
        if node.tag == 'when':
            conditional = node.getparent()
            selector = conditional.find('./param')
            if selector is None:
                return
            selected = selector.find('./option[@selected="true"]')
            if selected is None:
                selected = selector.find('./option[@selected="True"]')
            if selected is None:
                selected = selector.find('./option')
            default = selected.get('value') if selected is not None else selector.get('value')
            scopes = [
                scope for scope in scopes
                if next(
                    (p.get('value') for p in scope.findall('./param') if _name(p) == _name(selector)),
                    default,
                ) == node.get('value')
            ]
        elif node.tag in ('section', 'conditional', 'repeat'):
            scopes = [
                child for scope in scopes for child in scope.findall(f'./{node.tag}')
                if _name(child) == _name(node)
            ]
    for scope in scopes:
        for test_param in scope.findall('./param'):
            if _name(test_param) == _name(param):
                if test_param.get('value'):
                    yield from (value.strip() for value in test_param.get('value').split(',') if value.strip())
                for element in test_param.findall('.//element[@value]'):
                    yield element.get('value')


def _axis_sizes(shape, axes):
    axes = axes.upper().replace('S', 'C')
    if len(axes) != len(shape) or 'X' not in axes or 'Y' not in axes:
        raise ValueError(f'unknown image axes {axes!r} for shape {shape}')
    return {
        axis: max((size for size, name in zip(shape, axes) if name == axis), default=1)
        for axis in 'CTZ'
    }, any(size > 1 and axis not in 'CTZYX' for size, axis in zip(shape, axes))


def _non_binary(chunks):
    values = np.array([])
    for chunk in chunks:
        chunk_values = np.unique(chunk)
        if chunk_values.size > 2:
            return True
        values = np.unique(np.concatenate((values, chunk_values))) if values.size else chunk_values
        if values.size > 2:
            return True
    return False


def _chunks(data):
    if hasattr(data, 'to_delayed'):
        for chunk in data.to_delayed().flat:
            yield chunk.compute()
    else:
        yield data


def _is_labels_container(path, position):
    with _ignore_omezarr_v04_warning():
        location = parse_url(str(path))
        if location is None:
            return False
        node = next(islice(Reader(location)(), position, None), None)
    return (
        node is not None
        and not node.data
        and node.load(Labels) is not None
        and node.load(Multiscales) is None
    )


def _covers(path, validator):
    with _ignore_omezarr_v04_warning():
        count = peek_num_images_in_file(path)
    if count == 0:
        raise ValueError(f'No images found in {path}')

    def images():
        found = False
        for position in range(count):
            try:
                with _ignore_omezarr_v04_warning():
                    data, axes, _ = imreadraw(path, position=position)
            except CorruptFileError as exc:
                if (
                    (str(exc) or exc.filepath) == 'OME-Zarr node is missing axes information.'
                    and _is_labels_container(path, position)
                ):
                    continue
                raise
            found = True
            yield data, axes
        if not found:
            raise ValueError(f'No images found in {path}')

    if validator == 'is_binary':
        return _non_binary(chunk for data, _ in images() for chunk in _chunks(data))
    for data, axes in images():
        sizes, ambiguous = _axis_sizes(data.shape, axes)
        if _matches(sizes, ambiguous, validator):
            return True
    return False


def _matches(sizes, ambiguous, validator):
    if validator == 'is_single_channel':
        return sizes['C'] > 1
    if validator == 'is_single_frame':
        return sizes['T'] > 1
    if validator == 'is_2d':
        return sizes['Z'] > 1
    if validator == 'is_3d':
        return sizes['Z'] == 1 and not ambiguous
    raise ValueError(f'unknown validator {validator}')


def check_coverage(tool_xml_root, tool_path, validator):
    for param in tool_xml_root.findall('.//inputs//param[@type="data"]'):
        formats = {item.strip().lower() for item in param.get('format', '').split(',')}
        if not formats.intersection(IMAGE_FORMATS) or _has_validator(param, validator):
            continue
        errors = []
        covered = False
        for test in tool_xml_root.findall('./tests/test'):
            if test.get('expect_failure', 'false').lower() == 'true' or test.get('expect_exit_code', '0') != '0':
                continue
            for value in _test_values(param, test):
                path = Path(tool_path, 'test-data', value) if tool_path is not None else None
                try:
                    if path is None:
                        raise ValueError('tool directory is unavailable')
                    if _covers(path, validator):
                        covered = True
                        break
                except UnsupportedFileError:
                    pass  # files that cannot be read, cannot be used to determine the coverage
                except (
                    OSError, ValueError, KeyError, TypeError, IndexError, EOFError, RuntimeError, CorruptFileError,
                ) as exc:
                    errors.append(f'{value}: {repr(exc)}')
            if covered:
                break
        if not covered:
            if errors:
                yield {'line': param.sourceline, 'details': 'Could not inspect test images:\n' + '\n'.join(errors)}
            else:
                yield param.sourceline
