"""Literal, offline rendering of reviewed templates; never deploys or overwrites."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile

TOKEN = re.compile(r'@@([A-Z][A-Z0-9_]*)@@')


def render(templates, settings, output):
    templates, output = Path(templates), Path(output)
    values = {
        'OPTIONAL_WEB_PORTS': '',
        'TUNARR_INGRESS': '',
        'MEDIA_NETWORKS': '  jellystat-db:\n    internal: true\n',
        'TDARR_EXTRA_MOUNTS': '',
        'FLARESOLVERR_VOLUME': '    driver: local\n',
        **settings.get('values', {}),
    }
    remove_completed = values.setdefault('ARR_REMOVE_COMPLETED_DOWNLOADS', True)
    if not isinstance(remove_completed, bool):
        raise ValueError('ARR_REMOVE_COMPLETED_DOWNLOADS must be a boolean')
    primary_mount = values.setdefault('PRIMARY_STAGING_MOUNT', '')
    values.setdefault('PRIMARY_STAGING_UUID', '')
    values['PRIMARY_STAGING_HOST'] = primary_mount or values.get('STAGING_MOUNT', '/mnt/staging')
    values['PRIMARY_STAGING_CONTAINER'] = '/staging-ssd' if primary_mount else '/staging'
    for token, read_only in (('PRIMARY_STAGING_BIND', False), ('PRIMARY_STAGING_BIND_RO', True)):
        values[token] = ''
        if primary_mount:
            values[token] = ('      - type: bind\n'
                             '        source: ' + json.dumps(primary_mount) + '\n'
                             '        target: /staging-ssd' +
                             ('\n        read_only: true' if read_only else ''))
    comments = settings.get('comments', {})
    if 'INDEXER_POLICY' in values and not isinstance(json.loads(values['INDEXER_POLICY']), list):
        raise ValueError('indexer policy must be a JSON array')
    files = {p.relative_to(templates).as_posix(): p for p in templates.rglob('*') if p.is_file()}
    compose_root = 'opt/home-network/torrent-services'
    compose_fragments = [f'{compose_root}/compose.{group}.yaml'
                         for group in ('core', 'support', 'optional')]
    if any(p.is_symlink() for p in templates.rglob('*')):
        raise ValueError('symlinks are not templates')
    if set(comments) - set(files):
        raise ValueError('comment metadata must name an existing template')
    rendered = {}
    fragment = f'{compose_root}/compose.tunarr.yaml'
    include_tunarr = settings.get('include_tunarr', False)
    if not isinstance(include_tunarr, bool):
        raise ValueError('include_tunarr must be a boolean')
    values.setdefault('TUNARR_PORTS', '')
    values.setdefault('TUNARR_EXTRA_MOUNTS', '')
    for relative, path in files.items():
        if relative == fragment and not include_tunarr:
            continue
        text = path.read_text()
        missing = set(TOKEN.findall(text)) - set(values)
        if missing:
            raise ValueError('missing settings: ' + ', '.join(sorted(missing)))
        text = TOKEN.sub(lambda m: str(values[m.group(1)]), text)
        # Site-specific commentary can be restored without maintaining a second
        # implementation. The public example contains no household annotations.
        lines = text.splitlines(keepends=True)
        for index, line in comments.get(relative, []):
            if not isinstance(index, int) or index < 0 or index > len(lines):
                raise ValueError('invalid annotation position')
            if not isinstance(line, str) or '\r' in line or len(line.splitlines()) != 1:
                raise ValueError('annotation must be exactly one comment line')
            prefixes = ('#', ';') if relative.endswith('qBittorrent.conf') else ('#',)
            if not line.lstrip().startswith(prefixes):
                raise ValueError('annotations may only contain comment lines')
            lines.insert(index, line)
        rendered[relative] = (''.join(lines), path.stat().st_mode & 0o777)
    if any(part in rendered for part in compose_fragments) or fragment in rendered:
        if not all(part in rendered for part in compose_fragments):
            raise ValueError('media Compose fragments are incomplete')
        sections = [rendered.pop(part)[0] for part in compose_fragments]
        if fragment in rendered:
            sections.insert(1, rendered.pop(fragment)[0])
        rendered[f'{compose_root}/compose.yaml'] = ('\n'.join(sections), 0o644)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix='.render-', dir=output.parent))
    try:
        for relative, (text, mode) in rendered.items():
            target = temporary / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
            target.chmod(mode)
        temporary.rename(output)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--settings', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    render(Path(__file__).parent / 'templates', json.loads(args.settings.read_text()), args.output)


if __name__ == '__main__':
    main()


def valid_image_reference(value):
    """Require an explicit update channel or a captured recovery digest."""
    return isinstance(value, str) and re.fullmatch(
        r'[a-z0-9][a-z0-9._/-]*(?::[A-Za-z0-9_][A-Za-z0-9_.-]*|@sha256:[a-f0-9]{64})', value
    ) is not None
