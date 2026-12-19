import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import tifffile
import zarr
from galaxy.util import xml_macros
from giatools.io import (
    CorruptFileError,
    imreadraw,
)
from lxml import etree
from PIL import Image

import gialint


class ImageCoverageTest(unittest.TestCase):

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.path = Path(self.tempdir.name)
        self.data = self.path / 'test-data'
        self.data.mkdir()
        tifffile.imwrite(
            self.data / 'multi.tiff', np.arange(2 * 3 * 4 * 5 * 6, dtype=np.uint16).reshape(2, 3, 4, 5, 6),
            metadata={'axes': 'TCZYX'}, photometric='minisblack',
        )
        tifffile.imwrite(
            self.data / 'binary.tiff', np.array([[0, 1], [1, 0]], dtype=np.uint8),
            metadata={'axes': 'YX'},
        )
        Image.fromarray(np.full((4, 5, 3), 7, dtype=np.uint8)).save(self.data / 'rgb.png')
        self.create_zarr('image.zarr', np.arange(24, dtype=np.uint8).reshape(2, 3, 4), 'zyx', (1, 2, 2), 2)

    def create_zarr(self, name, data, axes, chunks, version):
        root = zarr.open_group(str(self.data / name), mode='w', zarr_format=version)
        multiscales = [{
            'version': '0.4' if version == 2 else '0.5',
            'axes': [{'name': a, 'type': 'space'} for a in axes],
            'datasets': [{
                'path': '0',
                'coordinateTransformations': [{'type': 'scale', 'scale': [1.0] * len(axes)}],
            }],
        }]
        if version == 2:
            root.attrs['multiscales'] = multiscales
        else:
            root.attrs['ome'] = {'version': '0.5', 'multiscales': multiscales}
        root.create_array('0', data=data, chunks=chunks)

    def check(self, code, inputs, tests='', path=True):
        tool = etree.fromstring(f'<tool>\n<inputs>{inputs}</inputs>\n<tests>{tests}</tests>\n</tool>')
        return list(gialint.check(code, tool, self.path if path else None))

    def test_registered_coverage_codes(self):
        codes = set(gialint.list_codes())
        self.assertTrue({'GIA111', 'GIA112', 'GIA113', 'GIA114', 'GIA115'} <= codes)
        self.assertNotIn('GIA110', codes)

    def test_only_supported_image_formats_are_checked(self):
        codes = ('GIA111', 'GIA112', 'GIA113', 'GIA114', 'GIA115')
        supported = ('tif', 'tiff', 'ome.tiff', 'zarr', 'ome.zarr', 'ome_zarr', 'png', 'jpg', 'jpeg')
        unsupported = ('image', 'dcm', 'gif', 'bmp', 'czi', 'pdf', 'tabular')
        for code in codes:
            for image_format in supported:
                with self.subTest(code=code, image_format=image_format):
                    inputs = f'<param name="i" type="data" format="{image_format}"/>'
                    self.assertEqual(len(self.check(code, inputs)), 1)
            for image_format in unsupported:
                with self.subTest(code=code, image_format=image_format):
                    inputs = f'<param name="i" type="data" format="{image_format}"/>'
                    self.assertEqual(self.check(code, inputs), [])
            inputs = '<param name="i" type="data" format="dcm, TIFF"/>'
            self.assertEqual(len(self.check(code, inputs)), 1)

    def test_jpeg_is_read_and_unsupported_formats_are_not_inspected(self):
        Image.fromarray(np.full((4, 5, 3), 7, dtype=np.uint8)).save(self.data / 'rgb.jpg')
        tests = '<test><param name="i" value="rgb.jpg"/></test>'
        inputs = '<param name="i" type="data" format="jpeg"/>'
        self.assertEqual(self.check('GIA111', inputs, tests), [])
        inputs = '<param name="i" type="data" format="dcm"/>'
        with patch('gialint.utils._image_coverage.peek_num_images_in_file') as reader:
            self.assertEqual(self.check('GIA111', inputs, tests), [])
            reader.assert_not_called()

    def test_jpeg_compressed_svs_is_read(self):
        image = np.arange(16 * 16 * 3, dtype=np.uint8).reshape(16, 16, 3)
        Image.fromarray(image).save(self.data / 'image.svs', format='TIFF', compression='jpeg')
        inputs = '<param name="i" type="data" format="svs,tiff"/>'
        tests = '<test><param name="i" value="image.svs"/></test>'
        for code, expected in (('GIA111', 0), ('GIA112', 1), ('GIA113', 1), ('GIA114', 0), ('GIA115', 0)):
            with self.subTest(code=code):
                results = self.check(code, inputs, tests)
                self.assertEqual(len(results), expected)
                self.assertTrue(all(isinstance(result, int) for result in results))

    def test_legacy_omezarr_warning_is_silent(self):
        self.create_zarr('legacy.zarr', np.zeros((2, 3, 4), dtype=np.uint8), 'zyx', (1, 2, 2), 2)
        root = zarr.open_group(str(self.data / 'legacy.zarr'), mode='r+')
        root.attrs['version'] = '0.4'
        inputs = '<param name="i" type="data" format="zarr"/>'
        tests = '<test><param name="i" value="legacy.zarr"/></test>'
        with self.assertNoLogs('ome_zarr.io', level='WARNING'):
            results = self.check('GIA111', inputs, tests)
        self.assertEqual(len(results), 1)
        self.assertTrue(all(isinstance(result, int) for result in results))

    def test_omezarr_labels_container_is_not_an_image(self):
        cases = (
            ('yx', (3, 4), (2, 2), {'GIA111': 1, 'GIA112': 1, 'GIA113': 1, 'GIA114': 0, 'GIA115': 0}),
            ('zyx', (2, 3, 4), (1, 2, 2), {'GIA111': 1, 'GIA112': 1, 'GIA113': 0, 'GIA114': 1, 'GIA115': 0}),
        )
        inputs = '<param name="i" type="data" format="zarr"/>'
        for version in (2, 3):
            for axes, shape, chunks, expectations in cases:
                name = f'{axes}{version}.zarr'
                self.create_zarr(name, np.arange(np.prod(shape), dtype=np.uint8).reshape(shape), axes, chunks, version)
                root = zarr.open_group(str(self.data / name), mode='r+')
                labels = root.create_group('labels')
                if version == 2:
                    labels.attrs['labels'] = []
                else:
                    labels.attrs['ome'] = {'version': '0.5', 'labels': []}
                tests = f'<test><param name="i" value="{name}"/></test>'
                for code, expected in expectations.items():
                    with self.subTest(version=version, axes=axes, code=code):
                        results = self.check(code, inputs, tests)
                        self.assertEqual(len(results), expected)
                        self.assertTrue(all(isinstance(result, int) for result in results))

    def test_empty_corrupt_image_error_reports_detail(self):
        inputs = '<param name="i" type="data" format="tiff"/>'
        tests = '<test><param name="i" value="binary.tiff"/></test>'
        with patch('gialint.utils._image_coverage.imreadraw', side_effect=CorruptFileError('missing axes')):
            results = self.check('GIA111', inputs, tests)
        self.assertIn('binary.tiff: missing axes', results[0]['details'])

    def test_omezarr_images_after_labels_container_are_inspected(self):
        labels = zarr.open_group(str(self.data / 'image.zarr'), mode='r+').create_group('labels')
        labels.attrs['labels'] = ['second']
        label = labels.create_group('second')
        label.attrs['multiscales'] = [{
            'version': '0.4',
            'axes': [{'name': axis, 'type': 'space'} for axis in 'tzyx'],
            'datasets': [{
                'path': '0', 'coordinateTransformations': [{'type': 'scale', 'scale': [1.0] * 4}],
            }],
        }]
        label.create_array('0', data=np.zeros((2, 2, 3, 4), dtype=np.uint8))
        inputs = '<param name="i" type="data" format="zarr"/>'
        tests = '<test><param name="i" value="image.zarr"/></test>'
        self.assertEqual(self.check('GIA112', inputs, tests), [])

    def test_omezarr_labels_only_and_corrupt_image_report_errors(self):
        inputs = '<param name="i" type="data" format="zarr"/>'
        root = zarr.open_group(str(self.data / 'labels.zarr'), mode='w', zarr_format=2)
        root.attrs['labels'] = []
        tests = '<test><param name="i" value="labels.zarr"/></test>'
        self.assertIn('No images found', self.check('GIA111', inputs, tests)[0]['details'])
        tests = '<test><param name="i" value="image.zarr"/></test>'
        with patch(
            'gialint.utils._image_coverage.imreadraw',
            side_effect=CorruptFileError('OME-Zarr node is missing axes information.'),
        ):
            results = self.check('GIA111', inputs, tests)
        self.assertIn('OME-Zarr node is missing axes information.', results[0]['details'])

    def test_require_coverage_for_each_image_parameter(self):
        for code in ('GIA111', 'GIA112', 'GIA113', 'GIA114', 'GIA115'):
            with self.subTest(code=code):
                results = self.check(
                    code, '<param name="a" type="data" format="tiff"/>'
                    '<param name="b" type="data" format="tiff"/>'
                    '<param name="table" type="data" format="tabular"/>',
                    '<test><param name="a" value="multi.tiff"/></test>',
                )
                # The multi-dimensional TIFF is not 2-D, so both need a 2-D test.
                self.assertEqual(len(results), 2 if code == 'GIA114' else 1)

    def test_image_properties(self):
        cases = {
            'GIA111': ('multi.tiff', 'rgb.png', 'binary.tiff', 'image.zarr'),
            'GIA112': ('multi.tiff', None, 'binary.tiff', 'rgb.png'),
            'GIA113': ('multi.tiff', 'image.zarr', 'binary.tiff', 'rgb.png'),
            'GIA114': ('binary.tiff', 'rgb.png', 'multi.tiff', 'image.zarr'),
            'GIA115': ('multi.tiff', 'image.zarr', 'binary.tiff', 'rgb.png'),
        }
        inputs = '<param name="image" type="data" format="tiff,png,zarr"/>'
        for code, (first, second, third, fourth) in cases.items():
            for value, expected in ((first, 0), (second, 0), (third, 1), (fourth, 1)):
                if value is not None:
                    with self.subTest(code=code, image=value):
                        tests = f'<test><param name="image" value="{value}"/></test>'
                        self.assertEqual(len(self.check(code, inputs, tests)), expected)

    def test_expanded_and_unexpanded_validators(self):
        cases = {
            'GIA111': ('is_single_channel', 'channels', '&lt; 2'),
            'GIA112': ('is_single_frame', 'frames', '&lt; 2'),
            'GIA113': ('is_2d', 'depth', '&lt; 2'),
            'GIA114': ('is_3d', 'depth', '&gt;= 2'),
            'GIA115': ('is_binary', 'num_unique_values', '&lt;= 2'),
        }
        for code, (name, field, comparison) in cases.items():
            for validator in (
                f'<expand macro="validators/{name}"/>',
                f'<validator type="expression">getattr(value.metadata, "{field}", None) in (None, \'\') '
                f'or int(value.metadata.{field}) {comparison}</validator>',
            ):
                with self.subTest(code=code, validator=validator):
                    inputs = f'<param name="i" type="data" format="tiff">{validator}</param>'
                    self.assertEqual(self.check(code, inputs), [])
            unrelated = f'<validator type="expression">int(value.metadata.{field}) {comparison}</validator>'
            self.assertEqual(len(self.check(code, f'<param name="i" type="data" format="tiff">{unrelated}</param>')), 1)

    def test_macro_expansion(self):
        (self.path / 'macros.xml').write_text('''<macros>
          <xml name="validators/is_2d"><validator type="expression"><![CDATA[
          getattr(value.metadata, "depth", None) in (None, '') or int(value.metadata.depth) &lt; 2
          ]]></validator></xml></macros>'''.replace('&lt;', '<'))
        (self.path / 'tool.xml').write_text('''<tool><macros><import>macros.xml</import></macros>
          <inputs><param name="i" type="data" format="tiff"><expand macro="validators/is_2d"/></param></inputs>
          </tool>''')
        root = xml_macros.load(str(self.path / 'tool.xml')).getroot()
        self.assertEqual(list(gialint.check('GIA113', root, self.path)), [])

    def test_invalid_validator_expression_does_not_exempt_input(self):
        inputs = '<param name="i" type="data" format="tiff"><validator type="expression">int(</validator></param>'
        self.assertEqual(len(self.check('GIA111', inputs)), 1)

    def test_conditional_and_repeated_parameters(self):
        inputs = '''<conditional name="choice"><param name="kind" type="select">
          <option value="one" selected="true"/><option value="two"/></param>
          <when value="one"><param name="image" type="data" format="tiff"/></when>
          <when value="two"><param name="image" type="data" format="tiff"/></when>
          </conditional><repeat name="r"><param name="image" type="data" format="tiff"/></repeat>'''
        tests = '''<test><conditional name="choice"><param name="kind" value="one"/>
          <param name="image" value="multi.tiff"/></conditional>
          <repeat name="r"><param name="image" value="binary.tiff"/></repeat>
          <repeat name="r"><param name="image" value="multi.tiff"/></repeat></test>'''
        self.assertEqual(len(self.check('GIA111', inputs, tests)), 1)

    def test_conditional_defaults_and_missing_selector(self):
        selectors = (
            '<param name="kind" type="select"><option value="one" selected="True"/></param>',
            '<param name="kind" type="select"><option value="one"/></param>',
            '<param name="kind" type="select" value="one"/>',
        )
        tests = '<test><conditional name="choice"><param name="image" value="multi.tiff"/></conditional></test>'
        for selector in selectors:
            with self.subTest(selector=selector):
                inputs = (
                    f'<conditional name="choice">{selector}<when value="one">'
                    '<param name="image" type="data" format="tiff"/></when></conditional>'
                )
                self.assertEqual(self.check('GIA111', inputs, tests), [])
        inputs = ('<conditional name="choice"><when value="one">'
                  '<param name="image" type="data" format="tiff"/></when></conditional>')
        self.assertEqual(len(self.check('GIA111', inputs, tests)), 1)

    def test_collection_elements_count_as_test_inputs(self):
        inputs = '<param name="i" type="data" format="tiff"/>'
        tests = '''<test><param name="i"><collection>
          <element name="first" value="binary.tiff"/><element name="second" value="multi.tiff"/>
          </collection></param></test>'''
        self.assertEqual(self.check('GIA111', inputs, tests), [])

    def test_failed_tests_do_not_count(self):
        inputs = '<param name="i" type="data" format="tiff"/>'
        tests = '''<test expect_failure="true"><param name="i" value="multi.tiff"/></test>
          <test expect_exit_code="1"><param name="i" value="multi.tiff"/></test>'''
        self.assertEqual(len(self.check('GIA111', inputs, tests)), 1)

    def test_unreadable_images_report_details(self):
        inputs = '<param name="i" type="data" format="tiff"/>'
        results = self.check('GIA111', inputs, '<test><param name="i" value="missing.tiff"/></test>')
        self.assertIn('missing.tiff', results[0]['details'])
        results = self.check('GIA111', inputs, '<test><param name="i" value="missing.tiff"/></test>', path=False)
        self.assertIn('tool directory is unavailable', results[0]['details'])

    def test_empty_images_and_unknown_axes_report_details(self):
        inputs = '<param name="i" type="data" format="tiff"/>'
        tests = '<test><param name="i" value="binary.tiff"/></test>'
        with patch('gialint.utils._image_coverage.peek_num_images_in_file', return_value=0):
            results = self.check('GIA111', inputs, tests)
        self.assertIn('No images found', results[0]['details'])
        with patch('gialint.utils._image_coverage.imreadraw', return_value=(np.zeros((2, 2)), 'QYX', None)):
            results = self.check('GIA111', inputs, tests)
        self.assertIn('unknown image axes', results[0]['details'])

    def test_giatools_reads_all_image_series(self):
        path = self.data / 'series.tiff'
        with tifffile.TiffWriter(path) as writer:
            writer.write(np.zeros((4, 5), dtype=np.uint8), metadata={'axes': 'YX'})
            writer.write(np.zeros((4, 5, 3), dtype=np.uint8), metadata={'axes': 'YXS'}, photometric='rgb')
        inputs = '<param name="i" type="data" format="tiff"/>'
        tests = '<test><param name="i" value="series.tiff"/></test>'
        with patch('gialint.utils._image_coverage.imreadraw', wraps=imreadraw) as reader:
            self.assertEqual(self.check('GIA111', inputs, tests), [])
            self.assertEqual([call.kwargs['position'] for call in reader.call_args_list], [0, 1])

    def test_giatools_corrupt_image_error_is_reported(self):
        tifffile.imwrite(
            self.data / 'invalid_axes.tiff', np.zeros((3, 5, 6), dtype=np.uint8),
            metadata={'axes': 'AYX'}, photometric='minisblack',
        )
        inputs = '<param name="i" type="data" format="tiff"/>'
        tests = '<test><param name="i" value="invalid_axes.tiff"/></test>'
        results = self.check('GIA113', inputs, tests)
        self.assertIn('unsupported axes', results[0]['details'])

    def test_unknown_tiff_axis_does_not_prove_2d(self):
        tifffile.imwrite(
            self.data / 'unknown.tiff', np.zeros((3, 5, 6), dtype=np.uint8),
            metadata={'axes': 'QYX'}, photometric='minisblack',
        )
        inputs = '<param name="i" type="data" format="tiff"/>'
        tests = '<test><param name="i" value="unknown.tiff"/></test>'
        self.assertEqual(len(self.check('GIA113', inputs, tests)), 1)
        self.assertEqual(len(self.check('GIA114', inputs, tests)), 1)

    def test_non_binary_values_can_span_zarr_chunks(self):
        self.create_zarr('chunks.zarr', np.array([[0, 0, 1, 1, 2, 2]], dtype=np.uint8), 'yx', (1, 2), 3)
        inputs = '<param name="i" type="data" format="zarr"/>'
        tests = '<test><param name="i" value="chunks.zarr"/></test>'
        self.assertEqual(self.check('GIA115', inputs, tests), [])
        tool = etree.fromstring(f'<tool><inputs>{inputs}</inputs><tests>{tests}</tests></tool>')
        self.assertEqual(list(gialint.check('GIA115', tool, self.path / '..' / self.path.name)), [])

    def test_nan_values_are_not_counted_repeatedly(self):
        image = np.array([[[np.nan, 0], [0, np.nan]], [[np.nan, 0], [0, np.nan]]], dtype=np.float32)
        tifffile.imwrite(self.data / 'nan.tiff', image, metadata={'axes': 'TYX'}, photometric='minisblack')
        inputs = '<param name="i" type="data" format="tiff"/>'
        tests = '<test><param name="i" value="nan.tiff"/></test>'
        self.assertEqual(len(self.check('GIA115', inputs, tests)), 1)
