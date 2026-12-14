def check(tool_xml_root, tool_path):
    containers = tool_xml_root.findall('./requirements/container')
    if not containers:
        return

    image_types = {
        container.get('type')
        for container in containers
        if (container.text or '').strip()
    }
    if not {'docker', 'singularity'}.issubset(image_types):
        yield tool_xml_root.sourceline
