from ..utils import check_coverage


def check(tool_xml_root, tool_path):
    yield from check_coverage(tool_xml_root, tool_path, 'is_single_channel')
