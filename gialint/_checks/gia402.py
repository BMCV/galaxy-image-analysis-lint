import re
from urllib.parse import (
    unquote,
    urlsplit,
)

_TAG = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\Z')


def _has_pinned_tag(image):
    if '://' in image:
        try:
            image = urlsplit(image).path
        except ValueError:
            return False
    name, separator, tag = unquote(image.rsplit('/', 1)[-1]).rpartition(':')
    return bool(
        separator and name and not re.search(r'[\s:@]', name)
        and _TAG.fullmatch(tag) and tag.lower() != 'latest'
    )


def check(tool_xml_root, tool_path):
    for container in tool_xml_root.findall('./requirements/container'):
        if not _has_pinned_tag((container.text or '').strip()):
            yield container.sourceline
