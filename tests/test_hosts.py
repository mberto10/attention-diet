"""Cross-host packaging parity for Claude Code and Codex from one implementation."""
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from helpers import Homes, NOW, ROOT, common, example, pipeline
from test_presets import FixtureFeeds
import feed_server
import presets
import interfaces


class HostManifestTests(unittest.TestCase):
    def test_claude_and_codex_manifests_and_marketplaces_align(self):
        claude_plugin = json.loads((ROOT / '.claude-plugin/plugin.json').read_text())
        claude_market = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text())
        codex_plugin = json.loads((ROOT / '.codex-plugin/plugin.json').read_text())
        codex_market = json.loads((ROOT / '.agents/plugins/marketplace.json').read_text())

        self.assertEqual(claude_plugin['name'], 'attention-diet')
        self.assertEqual(codex_plugin['name'], 'attention-diet')
        self.assertEqual(claude_plugin['version'], codex_plugin['version'])
        self.assertEqual(codex_plugin['skills'], './skills/')
        self.assertIn('feed', codex_plugin['description'].lower())
        self.assertIn('feed', codex_plugin['interface']['longDescription'].lower())
        prompts = codex_plugin['interface']['defaultPrompt']
        self.assertTrue(1 <= len(prompts) <= 3, f'Codex supports 1..3 defaultPrompt entries, got {len(prompts)}')
        for prompt in prompts:
            self.assertLessEqual(len(prompt), 128, f'Codex defaultPrompt exceeds 128 chars: {prompt!r}')

        self.assertEqual(claude_market['plugins'][0]['name'], 'attention-diet')
        self.assertEqual(codex_market['name'], 'attention-diet')
        self.assertEqual(codex_market['plugins'][0]['name'], 'attention-diet')
        self.assertEqual(codex_market['plugins'][0]['source'], {'source': 'local', 'path': './'})
        self.assertEqual(codex_market['plugins'][0]['policy']['authentication'], 'ON_USE')

    def test_every_skill_ships_skill_md_and_codex_openai_yaml(self):
        skill_dirs = sorted(p for p in (ROOT / 'skills').iterdir() if p.is_dir())
        self.assertGreaterEqual(len(skill_dirs), 8)
        for skill_dir in skill_dirs:
            skill_md = (skill_dir / 'SKILL.md').read_text()
            self.assertIn(f'name: {skill_dir.name}', skill_md)
            openai_yaml = skill_dir / 'agents/openai.yaml'
            self.assertTrue(openai_yaml.is_file(), f'Missing {openai_yaml}')
            body = openai_yaml.read_text()
            for key in ('interface:', 'display_name:', 'short_description:', 'default_prompt:'):
                self.assertIn(key, body, f'Missing {key} in {openai_yaml}')
            self.assertIn(f'$attention-diet:{skill_dir.name}', body, f'Expected $attention-diet:{skill_dir.name} prompt in {openai_yaml}')

    def test_feed_template_handoffs_are_host_neutral(self):
        html = interfaces.template_text(ROOT / 'interfaces/feed/template.html')
        self.assertNotIn('into Claude', html)
        self.assertIn('your agent chat', html)

    def test_readme_documents_both_hosts_and_reopen_commands(self):
        readme = (ROOT / 'README.md').read_text()
        self.assertIn('## Install in Claude Code', readme)
        self.assertIn('## Install in Codex', readme)
        self.assertIn('codex plugin marketplace add', readme)
        self.assertIn('codex plugin add attention-diet@attention-diet', readme)
        self.assertIn('$attention-diet:setup', readme)
        self.assertIn('/attention-diet:setup', readme)
        self.assertIn('python3 scripts/start.py preview builder', readme)
        guide = (ROOT / 'docs/guide.md').read_text()
        self.assertIn('In Claude Code', guide)
        self.assertIn('In Codex', guide)
        self.assertIn('python3 scripts/start.py refresh builder', guide)
        self.assertIn('python3 scripts/start.py open builder', guide)

    def test_the_readers_docs_link_to_files_and_headings_that_exist(self):
        def anchors(path):
            headings = re.findall(r'^#+ (.+)$', path.read_text(), re.M)
            return {re.sub(r'[^\w\- ]', '', heading.lower()).replace(' ', '-') for heading in headings}
        for name in ('README.md', 'docs/guide.md', 'docs/reference.md'):
            page = ROOT / name
            for link in re.findall(r'\]\(([^)\s]+)\)|(?:href|src)="([^"]+)"', page.read_text()):
                target, _, anchor = (link[0] or link[1]).partition('#')
                if re.match('https?:', target):
                    continue
                with self.subTest(page=name, link=link[0] or link[1]):
                    file = (page.parent / target).resolve() if target else page
                    self.assertTrue(file.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(file))


class HostWorkflowTests(Homes):
    def test_isolated_preview_adopt_refresh_reopen_preserves_other_profiles(self):
        # Seed an existing profile in self.home / self.state to prove isolated runs leave it untouched
        self.install('contract', example('contracts/morning_attention.json'))
        before_files = sorted(p.relative_to(self.home) for p in self.home.rglob('*') if p.is_file())

        # Isolated profile for clean-host flow (same runtime used by Codex and Claude Code)
        with tempfile.TemporaryDirectory(prefix='attention-host-clean-') as tmp:
            env = {
                'ATTENTION_DIET_HOME': str(Path(tmp) / 'home'),
                'ATTENTION_DIET_STATE': str(Path(tmp) / 'state'),
            }
            with patch.dict(os.environ, env):
                # 1. Fictional Builder preview without credentials or network
                with presets.sandbox(), patch('pipeline.adapters.fetch', side_effect=AssertionError):
                    spec = presets.bundled()['builder']
                    presets.preview(spec)
                    preview_feed = feed_server.Feed('builder', 'builder-feed')
                    preview_feed.preview = spec['title']
                    self.assertTrue(preview_feed.data()['feed'])

                # 2. Adopt public feed, refresh via start.py refresh, reopen via start.py open
                spec = dict(presets.bundled()['builder'], sources=['github'])
                presets.install(spec)
                real_refresh = pipeline.refresh
                with patch('presets.pipeline.refresh', side_effect=lambda r, **kw: real_refresh(r, now=NOW, opener=FixtureFeeds(), **kw)):
                    buf = io.StringIO()
                    with patch('sys.argv', ['start.py', 'refresh', 'builder']), patch('sys.stdout', buf):
                        presets.main()
                    summary = json.loads(buf.getvalue())
                    self.assertGreater(summary['kept'], 0)

                with patch('sys.argv', ['start.py', 'open', 'builder', '--no-browser']), \
                        patch('presets.feed_server.serve') as serve:
                    presets.main()
                    serve.assert_called_once_with('builder', 'builder-feed', launch=False)

                # Saved timeline holds the adopted items
                reopened = feed_server.Feed('builder', 'builder-feed', clock=lambda: NOW)
                self.assertTrue(reopened.data()['feed'])

        # Existing profile is completely intact
        after_files = sorted(p.relative_to(self.home) for p in self.home.rglob('*') if p.is_file())
        self.assertEqual(before_files, after_files)

    def test_open_without_view_uses_run_view_when_target_is_server(self):
        self.install('contract', example('contracts/morning_attention.json'))
        self.install('view', example('views/feed.json'))
        run = dict(example('runs/morning.json'), view='feed')
        self.install('run', run)
        with patch('sys.argv', ['start.py', 'open', 'morning', '--no-browser']), \
                patch('presets.feed_server.serve') as serve:
            presets.main()
            serve.assert_called_once_with('morning', 'feed', launch=False)


if __name__ == '__main__':
    unittest.main()
