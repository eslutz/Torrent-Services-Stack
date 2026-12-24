import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('renderer', Path(__file__).resolve().parents[1] / 'stack_renderer.py')
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)

class RendererTests(unittest.TestCase):
    def test_missing_parameter_and_path_escape_fail_without_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'templates'; source.mkdir()
            (source / 'compose.yaml').write_text('bind=@@ADDRESS@@\n')
            with self.assertRaises(ValueError):
                renderer.render(source, {'values': {}}, root / 'output')
            self.assertFalse((root / 'output').exists())
            with self.assertRaises(ValueError):
                renderer.render(source, {'values': {'ADDRESS': 'x'}, 'comments': {'../escape': []}}, root / 'output')

    def test_literal_replacement_does_not_evaluate_shell_or_gluetun_tokens(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'templates'; source.mkdir()
            (source / 'compose.yaml').write_text('@@PATH@@ {{PORT}} ${IMAGE}\n')
            renderer.render(source, {'values': {'PATH': '$(touch /bad)'}}, root / 'output')
            self.assertEqual((root / 'output/compose.yaml').read_text(), '$(touch /bad) {{PORT}} ${IMAGE}\n')

    def test_arr_completed_removal_policy_is_boolean_and_applied_on_both_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'templates'; source.mkdir()
            template = Path(__file__).resolve().parents[1] / 'templates/usr/local/libexec/home-network/wire-torrent-apps'
            relevant = [line for line in template.read_text().splitlines() if 'removeCompletedDownloads' in line]
            self.assertEqual(len(relevant), 2)
            (source / 'wire').write_text('\n'.join(relevant) + '\n')
            for name, values, expected in (
                ('default', {}, 'True'),
                ('enabled', {'ARR_REMOVE_COMPLETED_DOWNLOADS': True}, 'True'),
                ('disabled', {'ARR_REMOVE_COMPLETED_DOWNLOADS': False}, 'False'),
            ):
                renderer.render(source, {'values': values}, root / name)
                result = (root / name / 'wire').read_text()
                self.assertIn('client["removeCompletedDownloads"] = ' + expected, result)
                self.assertIn('"removeCompletedDownloads": ' + expected + ',', result)
            with self.assertRaises(ValueError):
                renderer.render(source, {'values': {'ARR_REMOVE_COMPLETED_DOWNLOADS': 'False'}}, root / 'invalid')
            self.assertFalse((root / 'invalid').exists())

    def test_existing_output_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'templates'; source.mkdir()
            (source / 'compose.yaml').write_text('new')
            out = root / 'output'; out.mkdir()
            (out / 'compose.yaml').write_text('original')
            with self.assertRaises(FileExistsError):
                renderer.render(source, {'values': {}}, out)
            self.assertEqual((out / 'compose.yaml').read_text(), 'original')

class AnnotationBoundaryTests(unittest.TestCase):
    def test_multiline_annotation_cannot_inject_executable_content(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);source=root/'templates';source.mkdir()
            (source/'helper').write_text('#!/bin/sh\necho safe\n')
            with self.assertRaises(ValueError):
                renderer.render(source,{'values':{},'comments':{'helper':[[1,'# comment\necho unsafe\n']]}},root/'output')
            self.assertFalse((root/'output').exists())

class ImageReferenceTests(unittest.TestCase):
    def test_channels_and_recovery_digests_are_valid_but_implicit_tags_are_not(self):
        for value in ('postgres:17', 'grafana/alloy:latest', 'portainer/portainer-ce:lts',
                      'example/app@sha256:' + 'a' * 64):
            self.assertTrue(renderer.valid_image_reference(value), value)
        for value in ('postgres', 'repo/app:', 'repo/app:latest;id', 'repo/app@sha256:short'):
            self.assertFalse(renderer.valid_image_reference(value), value)

class ComposeLayoutTests(unittest.TestCase):
    def test_rendered_profiles_and_optional_primary_mount(self):
        import json
        root = Path(__file__).resolve().parents[1]
        for bundled in (False, True):
            with self.subTest(bundled=bundled), tempfile.TemporaryDirectory() as tmp:
                settings = json.loads((root / 'settings.example.json').read_text())
                if bundled:
                    settings['include_tunarr'] = True
                else:
                    settings['values'].update(PRIMARY_STAGING_MOUNT='/mnt/fast',
                                              PRIMARY_STAGING_UUID='test-uuid')
                out = Path(tmp) / 'rendered'
                renderer.render(root / 'templates', settings, out)
                app = out / 'opt/home-network/torrent-services'
                self.assertEqual(list(app.glob('compose*.yaml')), [app / 'compose.yaml'])
                text = (app / 'compose.yaml').read_text()
                self.assertEqual(text.count('\n  tunarr:\n'), int(bundled))
                self.assertIn('\n  jellystat:\n', text)
                self.assertIn('127.0.0.1:8266:8266', text)
                self.assertEqual('target: /staging-ssd' in text, not bundled)
                config = (app / 'config/qbittorrent/qBittorrent.conf').read_text()
                stage = '/staging' if bundled else '/staging-ssd'
                self.assertIn('TorrentExportDirectory=' + stage + '/torrents', config)
