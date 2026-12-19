import ast
import itertools
import json
from pathlib import Path

import numpy as np
import tensorstore
import tifffile
from PIL import (
    Image,
    ImageSequence,
)

IMAGE_FORMATS = frozenset((
    'image', 'tif', 'tiff', 'ome.tiff', 'zarr', 'ome.zarr', 'ome_zarr',
    'png', 'jpg', 'jpeg', 'bmp', 'gif', 'im', 'pcd', 'pcx', 'ppm', 'psd',
    'xbm', 'xpm', 'rgb', 'pbm', 'pgm', 'eps', 'rast', 'pdf', 'dcm',
    'czi', 'lif', 'obf', 'nd2', 'oib', 'nrrd', 'vms', 'mrxs', 'svslide',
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


def _zarr_chunks(array):
    chunks = array.chunk_layout.read_chunk.shape
    ranges = (range(0, length, chunk) for length, chunk in zip(array.shape, chunks))
    for start in itertools.product(*ranges):
        yield array[tuple(slice(pos, pos + chunk) for pos, chunk in zip(start, chunks))].read().result()


def _covers(path, validator):
    if path.is_dir():
        version3 = (path / 'zarr.json').is_file()
        with (path / ('zarr.json' if version3 else '.zattrs')).open() as stream:
            attributes = json.load(stream)
        if version3:
            attributes = attributes['attributes']
        multiscales = attributes['ome']['multiscales'] if 'ome' in attributes else attributes['multiscales']
        scale = multiscales[0]
        axes = ''.join(axis['name'] if isinstance(axis, dict) else axis for axis in scale['axes'])
        dataset = (path / scale['datasets'][0]['path']).resolve()
        array = tensorstore.open({
            'driver': 'zarr3' if version3 else 'zarr',
            'kvstore': {'driver': 'file', 'path': str(dataset) + '/'},
        }, open=True).result()
        sizes, ambiguous = _axis_sizes(array.shape, axes)
    elif path.suffix.lower() in ('.tif', '.tiff'):
        with tifffile.TiffFile(path) as image:
            if validator == 'is_binary':
                return _non_binary(page.asarray() for series in image.series for page in series.pages)
            for series in image.series:
                sizes, ambiguous = _axis_sizes(series.shape, series.axes)
                if _matches(sizes, ambiguous, validator):
                    return True
            return False
    else:
        with Image.open(path) as image:
            sizes = {'C': len(image.getbands()), 'T': getattr(image, 'n_frames', 1), 'Z': 1}
            if validator == 'is_binary':
                return _non_binary(np.asarray(frame) for frame in ImageSequence.Iterator(image))
            return _matches(sizes, False, validator)
    if validator == 'is_binary':
        return _non_binary(_zarr_chunks(array))
    return _matches(sizes, ambiguous, validator)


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
                except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, RuntimeError) as exc:
                    errors.append(f'{value}: {exc}')
            if covered:
                break
        if not covered:
            if errors:
                yield {'line': param.sourceline, 'details': 'Could not inspect test images:\n' + '\n'.join(errors)}
            else:
                yield param.sourceline
