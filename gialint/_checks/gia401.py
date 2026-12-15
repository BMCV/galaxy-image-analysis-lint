def check(tool_xml_root, tool_path):
    requirements = tool_xml_root.find('./requirements')
    if requirements is None:
        return

    containers = requirements.findall('./container')
    if not containers:
        return

    image_types = {
        container.get('type')
        for container in containers
        if (container.text or '').strip()
    }
    if not {'docker', 'singularity'}.issubset(image_types):
        yield requirements.sourceline
