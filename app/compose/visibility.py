"""Personal scene eligibility, shared by composition and offline member routes."""


def scene_ids(layout, reading, pid):
    outputs = reading.get('outputs', {})

    def visible(instance):
        checks = instance.get('personalWhen')
        if not checks:
            return True
        for check in checks:
            source = instance.get('inputs', {}).get(check['input'], {}).get('personalSource')
            row = outputs.get(source, {}).get('rows', {}).get(pid, {})
            if not row or row.get('state'):
                continue
            value = row.get(check['field'])
            matches = (check['test'] == 'valid'
                       or check['test'] == 'positive' and type(value) in (int, float) and value > 0
                       or check['test'] == 'nonempty' and isinstance(value, (str, list, dict)) and bool(value))
            if matches:
                return True
        return False

    return [scene['id'] for scene in layout['scenes']
            if any(instance.get('module') and visible(instance) for instance in scene['modules'])]
