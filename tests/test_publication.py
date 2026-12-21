"""Run with the template's installed GitBook and plugins to inspect the actual release archive."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from machine_index import add_article_jsonld, check_public_ontology


class PublicContentTest(unittest.TestCase):
    def test_only_strict_unambiguous_json_is_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / '_ontology').mkdir()
            for name in ('index.json', 'graph.jsonld'):
                path = root / '_ontology' / name
                for raw in ('{"entities":[{"id":"hidden"}],"entities":[]}',
                            r'{"rows":[{"id":"hidden","\u0069d":"public"}]}',
                            '{"number":NaN}', '{"number":Infinity}', '{"number":-Infinity}'):
                    with self.subTest(name=name, raw=raw):
                        path.write_text(raw)
                        with self.assertRaisesRegex(ValueError, 'Invalid JSON in _ontology/' + name):
                            check_public_ontology(root, set())
                path.write_text('{}')

    def test_explicit_nonpublic_flags_are_blocked_at_any_depth(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / '_ontology').mkdir()
            for name in ('index.json', 'graph.jsonld'):
                path = root / '_ontology' / name
                for flags in ({'draft': True}, {'status': 'private'}, {'status': 'Draft'},
                              {'visibility': 'private'}, {'visibility': 'internal'}):
                    with self.subTest(name=name, flags=flags):
                        path.write_text(json.dumps({'records': [{'nested': flags}]}))
                        with self.assertRaisesRegex(ValueError, 'Non-public entry'):
                            check_public_ontology(root, set())
                path.write_text('{}')

    def test_ontology_checks_only_direct_references_to_excluded_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / '_ontology').mkdir()
            args = (root, {'en/wiki/a b.md'}, {'/en/wiki/a b.html'}, 'https://kb.example.org')
            for name in ('index.json', 'graph.jsonld'):
                path = root / '_ontology' / name
                for link in ({'source': 'en/wiki/./a b.md'}, {'url': '/en/wiki/a%20b.html#intro'},
                             {'url': 'https://kb.example.org/en/wiki/a%20b.html?ref=handbook'}):
                    with self.subTest(name=name, link=link):
                        path.write_text(json.dumps({'pages': {'en': link}}))
                        with self.assertRaisesRegex(ValueError, 'Non-public page'):
                            check_public_ontology(*args)
                path.write_text(json.dumps({'url': 'https://other.example.org/en/wiki/a%20b.html',
                                            'description': '/en/wiki/a b.html'}))
                check_public_ontology(*args)

    def test_direct_links_respect_site_origin_and_deployment_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / '_ontology').mkdir()
            index = root / '_ontology/index.json'
            args = (root, set(), {'/pricing/private.html'}, 'https://kb.example.org/docs/')
            for prefix in ('https://KB.EXAMPLE.ORG:443/docs/', '//kb.example.org/docs/', '/docs/', ''):
                with self.subTest(prefix=prefix):
                    index.write_text(json.dumps({'entities': [{'url': prefix + 'pricing/private.html'}]}))
                    with self.assertRaisesRegex(ValueError, 'Non-public page'):
                        check_public_ontology(*args)
            for prefix in ('https://kb.example.org/', '/', '/docs-extra/', 'https://kb.example.org:8443/docs/'):
                with self.subTest(prefix=prefix):
                    index.write_text(json.dumps({'entities': [{'url': prefix + 'pricing/private.html'}]}))
                    check_public_ontology(*args)

    def test_entity_identifiers_are_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / '_ontology').mkdir()
            index = root / '_ontology/index.json'
            identifiers = ('draft', 'visibility', 'status', 'entities', 'pages', 10086, '0010086', 9007199254740993)
            index.write_text(json.dumps({'entities': [{'id': key} for key in identifiers]}))
            check_public_ontology(root, set())

    def test_article_data_is_json_not_markup(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'topic.md'
            source.write_text('# Test </script><b>title</b>\n\nSummary.\n')
            page = add_article_jsonld('<head></head>', source, 'en', '',
                                      {'title': 'Test </script><b>title</b>', 'subject': '</script>'})
            self.assertEqual(page.count('</script>'), 1)
            data = json.loads(page.split('json">')[1].split('</script>')[0])
            self.assertEqual(data['headline'], 'Test </script><b>title</b>')
            self.assertEqual(data['about'], '</script>')
            self.assertNotIn('url', data)


@unittest.skipUnless(os.environ.get('GITBOOK'), 'Set GITBOOK to the GitBook CLI for release tests')
class SiteBuildTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name).resolve()
        for name in ('scripts', 'assets', 'tests/fixtures'):
            shutil.copytree(ROOT / name, self.site / name)
        for name in ('.bookignore', '.gitignore', 'Makefile', 'book.json', 'README.md', 'SUMMARY.md'):
            shutil.copyfile(ROOT / name, self.site / name)
        (self.site / 'node_modules').symlink_to((ROOT / 'node_modules').resolve(), target_is_directory=True)
        book = self.site / 'book.json'
        config = json.loads(book.read_text())
        config['pluginsConfig']['canonical-link']['baseURL'] = 'https://kb.example.org'
        book.write_text(json.dumps(config))

    def build(self):
        return subprocess.run(['make', 'package'], cwd=self.site, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)


class StarterTest(SiteBuildTest):
    def test_starter_has_eight_sections_without_example_articles(self):
        # Check the actual starter after Connector has selected its language.
        for name in ('seenical.json', 'LANGS.md'):
            shutil.copyfile(ROOT / name, self.site / name)
        for code, language in json.loads((ROOT / 'seenical.json').read_text())['languages'].items():
            self.assertRegex(code, r'^[a-zA-Z][a-zA-Z0-9-]*$')
            self.assertEqual(code, language['source_dir'])
            shutil.copytree(ROOT / code, self.site / code)
            fixtures = ROOT / 'tests/fixtures/zh-hans'
            for example in fixtures.rglob('*.md'):
                article = self.site / code / example.relative_to(fixtures)
                if article.is_file():
                    self.assertNotEqual(article.read_bytes(), example.read_bytes(), article)
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            home = archive.extractfile('_book/index.html').read().decode()
            for section in ('wiki', 'compare', 'pricing', 'qa', 'integrations', 'solutions', 'glossary', 'news'):
                self.assertIn(f'{section}/', home)
                self.assertIn(f'_book/{section}/index.html', archive.getnames())
            self.assertFalse(any(path.startswith('_book/tests/fixtures/') for path in archive.getnames()))


class ReleaseTest(SiteBuildTest):
    def setUp(self):
        super().setUp()
        # Publication cases use their own Chinese fixture, even on non-Chinese sites.
        (self.site / 'seenical.json').write_text(json.dumps({
            'template': 'seenical', 'repository_version': 1, 'kb_template_version': 1,
            'default_language': 'zh-hans', 'legacy_root_language': 'zh-hans',
            'languages': {'zh-hans': {'source_dir': 'zh-hans', 'public_path': '/'}},
        }))
        (self.site / 'LANGS.md').write_text('* [简体中文](zh-hans/)\n')
        self.edition = self.site / 'zh-hans'
        self.edition.mkdir()
        (self.edition / 'book.json').write_text('{"language":"zh-hans"}')
        (self.edition / 'README.md').write_text('# 首页\n')
        (self.edition / 'SUMMARY.md').write_text('# Summary\n\n* [首页](README.md)\n')
        for section in ('wiki', 'compare', 'pricing', 'qa', 'integrations', 'solutions', 'glossary', 'news'):
            (self.edition / section).mkdir()
        self.hidden = self.edition / 'pricing/private.md'
        self.hidden.write_text('---\r\nvisibility: "private" # hidden\r\nentity_id: internal-plan\r\n---\r\n# HiddenPrice')
        (self.edition / 'news/draft.md').write_text('---\ndraft: true\n---\n# HiddenNews')
        (self.edition / 'qa/pending.md').write_text('---\nstatus: draft\n---\n# HiddenAnswer')
        (self.edition / 'wiki/inherited.md').write_text(
            '---\nflags: &flags {visibility: private}\n<<: *flags\n---\n# InheritedPrivate')
        (self.site / 'build.log').write_text('PrivateLog')
        (self.site / '.env').write_text('SAMPLE=PrivateSettings')
        (self.site / '_ontology').mkdir()

    def add_navigation(self, text):
        with (self.edition / 'SUMMARY.md').open('a') as summary:
            summary.write(text)

    def add_wiki_navigation(self, count):
        (self.edition / 'wiki/README.md').write_text('# Wiki')
        self.add_navigation('* [Wiki](wiki/README.md)\n' + ''.join(
            f'  * [Doc {i}](wiki/doc{i}.md)\n' for i in range(count)))

    def test_local_skills_credentials_and_ignore_files_stay_out_of_the_site(self):
        private = [
            '.codex/skills/paige-writing-101/references/writing-config.json',
            '.codex/skills/paige-writing-101/scripts/prepare-materials.py',
            '.agents/skills/seenical-writing-101/references/material-source.json',
            '.claude/skills/paige-writing-101/references/output-config.json',
            'skills/seenical-writing-102/references/writing-config.json',
            'skills/paige-writing-103/scripts/update-navigation.py',
            'skills/seenical-api/scripts/seenical-request.sh',
            'skills-manifest.json', 'skills/skills-manifest.json', '.env', 'zh-hans/.env.local',
            'admin.token.1797416133000.txt', 'zh-hans/admin.token.1797416133001.txt',
            'seenical-api.token.1797416133000.txt', 'zh-hans/downloads/seenical-api.token.1797416133001.txt',
        ]
        for slug in ('paige-writing-101', 'seenical-writing-102', 'seenical-skills',
                     'seenical-api', 'seenical-console', 'seenical-product-onboarding'):
            for runtime in ('codex', 'claude', 'workbuddy', 'portable'):
                private.append(f'{slug}-{runtime}.zip')
                private.append(f'{slug}-{runtime} (1).zip')
        private.append('zh-hans/downloads/seenical-skills-codex.zip')
        private.append('zh-hans/downloads/seenical-skills-codex (12).zip')
        for name in private:
            path = self.site / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('LocalSkillMarker')
        (self.site / '.ignore').write_text('# LocalIgnoreMarker\n')
        public = ['skills/guide.txt', 'skills/examples.zip', 'seenical-api-docs.zip', 'admin-token-guide.txt',
                  'seenical-api-docs (1).zip', 'seenical-skills-codex-guide.zip']
        for name in public:
            (self.site / name).write_text('Public guide')
        subprocess.run(['git', 'init', '-q'], cwd=self.site, check=True)
        ignored = subprocess.check_output(['git', 'check-ignore', '--', *private, *public],
                                          cwd=self.site, text=True)
        self.assertEqual(set(ignored.splitlines()), set(private))
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            for name in public:
                self.assertEqual(archive.extractfile('_book/' + name).read(), b'Public guide')
            for member in archive:
                if member.isfile():
                    self.assertNotIn(Path(member.name).name, ('.ignore', '.gitignore', '.bookignore'))
                    self.assertNotIn(b'LocalSkillMarker', archive.extractfile(member).read(), member.name)

    def test_only_listed_pages_and_no_raw_sources_are_published(self):
        old = self.edition / 'wiki/z.md'
        old.write_text('# Old heading\n\nOld intro.\n')
        self.add_navigation('* [Custom title](wiki/z.md)\n')
        for name in ('wiki/private.md', 'wiki/broken.md', 'wiki/other.markdown', 'legacy.adoc',
                     'new/README.md', 'assets/note.md', '_manual/secret.mdown', 'notes.asciidoc'):
            path = self.edition / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(('---\n' if name.endswith('broken.md') else '---\nvisibility: public\n---\n')
                            + '# UnlistedMarker\n')
        (self.site / 'loose.md').write_text('UnlistedMarker')
        (self.site / 'assets/file.md').write_text('UnlistedMarker')
        (self.edition / 'assets/keep.txt').write_text('PublicAsset')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            files = {m.name: archive.extractfile(m).read() for m in archive if m.isfile()}
            self.assertFalse([p for p in files if p.lower().endswith(('.md', '.mdown', '.markdown', '.adoc', '.asciidoc'))])
            self.assertFalse(any(b'UnlistedMarker' in data for data in files.values()))
            self.assertNotIn('_book/wiki/index.html', files)
            self.assertNotIn('_book/new/index.html', files)
            self.assertNotIn('_book/wiki/private.html', files)
            self.assertIn(b'Custom title</strong><span>Old intro.', files['_book/index.html'])
            self.assertIn(b'"headline": "Old heading"', files['_book/wiki/z.html'])
            self.assertIn(b'[Custom title](https://kb.example.org/wiki/z.html)', files['_book/llms.txt'])
            self.assertEqual(files['_book/assets/keep.txt'], b'PublicAsset')
        self.assertEqual(old.read_text(), '# Old heading\n\nOld intro.\n')
        self.assertTrue((self.edition / 'wiki/broken.md').exists())

    def test_summary_hierarchy_controls_cross_directory_navigation_and_pagination(self):
        (self.edition / 'articles').mkdir()
        (self.edition / 'news/latest').mkdir()
        (self.edition / 'news/README.md').write_text('# News')
        (self.edition / 'news/latest/README.md').write_text('# Latest')
        settings = json.loads((self.site / 'seenical.json').read_text())
        settings['languages']['en'] = {'source_dir': 'en', 'public_path': '/en/'}
        (self.site / 'seenical.json').write_text(json.dumps(settings))
        (self.site / 'LANGS.md').write_text('* [简体中文](zh-hans/)\n* [English](en/)\n')
        english = self.site / 'en'
        for section in ('articles', 'news', 'news/latest'):
            (english / section).mkdir(parents=True)
            (english / section / 'README.md').write_text('# Section')
        (english / 'book.json').write_text('{"language":"en"}')
        (english / 'README.md').write_text('# Home')
        (english / 'articles/6.html').write_text('<p>Unrelated static page</p>')
        (english / 'news/latest/page-2.html').write_text('<p>Unrelated page</p>')
        (english / 'SUMMARY.md').write_text('* [News](news/README.md)\n  * [Latest](news/latest/README.md)\n'
                                            '* [Articles](articles/README.md)\n')
        self.add_navigation('* [Updates](news/README.md)\n  * [Recent](news/latest/README.md)\n')
        for i in reversed(range(7)):
            (self.edition / f'articles/{i}.md').write_text(f'# Article {i}')
            self.add_navigation(f'    * [Choice {i}](articles/{i}.md)\n')
        for file in self.edition.rglob('*.md'):
            os.utime(file, (1704067200, 1704067200))
        os.utime(self.edition / 'SUMMARY.md', (1735689600, 1735689600))
        os.utime(self.edition / 'articles/0.md', (1767225600, 1767225600))
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            self.assertNotIn('_book/articles/index.html', archive.getnames())
            listing = archive.extractfile('_book/news/latest/index.html').read().decode()
            self.assertEqual(re.findall(r'<strong>Choice (\d)</strong>', listing), list('654321'))
            self.assertIn('href="../../articles/6.html"', listing)
            pagination = archive.extractfile('_book/news/latest/page-2.html').read()
            self.assertIn(b'Choice 0</strong>', pagination)
            self.assertIn(b'hreflang="en" href="../../en/news/latest/"', pagination)
            page = archive.extractfile('_book/articles/6.html').read().decode()
            self.assertIn('href="../news/" aria-current="location">Updates', page)
            self.assertIn('hreflang="en" href="../en/news/latest/"', page)
            links = archive.extractfile('_book/llms.txt').read()
            self.assertNotIn(b'https://kb.example.org/articles/', links)
            sitemap = archive.extractfile('_book/sitemap.xml').read()
            self.assertIn(b'/news/latest/</loc><lastmod>2025-01-01', sitemap)
            self.assertIn(b'/news/latest/page-2.html</loc><lastmod>2026-01-01', sitemap)

    def test_console_encoded_links_and_literal_percent_filenames(self):
        (self.edition / 'wiki/中文 配置.md').write_text('# Old article')
        (self.edition / 'wiki/safe%20name.md').write_text('# Literal percent')
        (self.edition / 'wiki/encoded%20name.md').write_text('# One decode')
        (self.edition / 'wiki/hidden text.md').write_text('---\ndraft: true\n---\n# Not for publication')
        self.add_navigation('* [Encoded](wiki/%E4%B8%AD%E6%96%87%20%E9%85%8D%E7%BD%AE.md#start)\n'
                            '* [Encoded percent](wiki/encoded%2520name.md)\n'
                            '* [Literal](wiki/safe%20name.md)\n* [Hidden](wiki/hidden%20text.md)\n')
        summary = self.edition / 'SUMMARY.md'
        original = summary.read_bytes()
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(summary.read_bytes(), original)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            names = archive.getnames()
            self.assertIn('_book/wiki/中文 配置.html', names)
            self.assertIn('_book/wiki/safe%20name.html', names)
            self.assertIn('_book/wiki/encoded%20name.html', names)
            self.assertNotIn('_book/wiki/safe name.html', names)
            self.assertNotIn('_book/wiki/hidden text.html', names)
            self.assertIn(b'.html#start', archive.extractfile('_book/index.html').read())

    def test_summary_rejects_ambiguous_names_even_if_one_file_is_hidden(self):
        (self.edition / 'wiki/post%20one.md').write_text('# Wrong article')
        self.add_navigation('* [Selected](wiki/post%20one.md)\n')
        for prefix in ('', '---\nvisibility: private\n---\n'):
            with self.subTest(prefix=prefix):
                (self.edition / 'wiki/post one.md').write_text(prefix + '# Selected')
                result = self.build()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Ambiguous SUMMARY link: wiki/post%20one.md and wiki/post one.md', result.stdout)
                self.assertFalse((self.site / 'book.tar.gz').exists())

    def test_gitbook_incompatible_names_are_reported_before_rendering(self):
        for name, encoded in [('C#', 'C%23'), ('price(2026)', 'price%282026%29')]:
            with self.subTest(name=name):
                (self.edition / f'wiki/{name}.md').write_text('# Article')
                (self.edition / 'SUMMARY.md').write_text(f'* [Article](wiki/{encoded}.md)\n')
                result = self.build()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f'Unsupported GitBook filename in SUMMARY.md: wiki/{name}.md', result.stdout)

    def test_wrong_case_is_missing_even_on_case_insensitive_volumes(self):
        (self.edition / 'wiki/PLAN.md').write_text('# WrongCaseMarker')
        (self.edition / 'wiki/valid.md').write_text('# Visible')
        self.add_navigation('* [Missing](wiki/plan.md)\n  * [Child](wiki/valid.md)\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('wiki/plan.md. Check the exact path and case.', result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            self.assertIn('_book/wiki/valid.html', archive.getnames())
            self.assertNotIn('_book/wiki/plan.html', [name.lower() for name in archive.getnames()])
            self.assertIn(b'Child</strong>', archive.extractfile('_book/index.html').read())

    def test_hidden_unsupported_filenames_are_filtered_before_render_checks(self):
        (self.edition / 'wiki/price(2026).md').write_text('---\ndraft: true\n---\n# Hidden')
        (self.edition / 'wiki/C#.md').write_text('# Ignored')
        with (self.site / '.bookignore').open('a') as ignore:
            ignore.write('\n**/C*.md\n')
        (self.edition / 'wiki/valid.md').write_text('# Visible')
        self.add_navigation('* [Draft](wiki/price%282026%29.md)\n  * [Child](wiki/valid.md)\n'
                            '* [Ignored](wiki/C%23.md)\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('Filtered 2 non-public or missing entries', result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            self.assertIn(b'Child</strong>', archive.extractfile('_book/index.html').read())

    def test_home_sections_and_repeated_column_links_preserve_each_entry(self):
        (self.edition / 'README.md').write_text('# Home\n\n## Overview\n\n## Contact\n')
        (self.edition / 'wiki/README.md').write_text('# Wiki\n\n## First\n\n## Second\n')
        (self.edition / 'wiki/post.md').write_text('# Post')
        self.add_navigation('* [Overview](README.md#overview)\n'
                            '* [First](wiki/README.md#first)\n  * [Contact](README.md#contact)\n'
                            '* [Second](wiki/README.md#second)\n  * [Post](wiki/post.md)\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            llms = archive.extractfile('_book/llms.txt').read().decode()
            self.assertIn('[首页](https://kb.example.org/)', llms)
            self.assertIn('[Overview](https://kb.example.org/#overview)', llms)
            self.assertNotIn('[Contact]', llms)
            self.assertIn(b'#overview"><strong>Overview', archive.extractfile('_book/index.html').read())
            self.assertIn(b'#contact"><strong>Contact', archive.extractfile('_book/wiki/index.html').read())
            self.assertIn(b'#second" aria-current="location">Second', archive.extractfile('_book/wiki/post.html').read())

    def test_visibility_follows_actual_file_for_unicode_aliases(self):
        for folder, flag in [('wiki', 'visibility: private'), ('news', 'draft: true')]:
            (self.edition / folder / 'ς.md').write_text(f'---\n{flag}\n---\n# HiddenMarker')
            self.add_navigation(f'* [HiddenEntry]({folder}/σ.md)\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            for member in archive:
                if member.isfile():
                    data = archive.extractfile(member).read()
                    self.assertNotIn(b'HiddenMarker', data, member.name)
                    self.assertNotIn(b'HiddenEntry', data, member.name)

    def test_repeated_links_keep_titles_and_anchors_after_filtering(self):
        for name in ('wiki', 'qa'):
            (self.edition / name / 'README.md').write_text('# ' + name)
        (self.edition / 'guide.md').write_text('# Guide\n\n## First\n\n## Second\n')
        self.add_navigation('* [Wiki](wiki/README.md)\n  * [Intro](guide.md#first)\n'
                            '* [Hidden](pricing/private.md)\n'
                            '* [Answers](qa/README.md)\n  * [FAQ](guide.md#second)\n'
                            '* [Start](guide.md#first)\n* [Details](guide.md#second)\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            def read(path):
                return archive.extractfile('_book/' + path).read().decode()
            self.assertIn('href="../guide.html#first"><strong>Intro', read('wiki/index.html'))
            self.assertIn('href="../guide.html#second"><strong>FAQ', read('qa/index.html'))
            self.assertIn('href="guide.html#first"><strong>Start', read('index.html'))
            self.assertIn('href="guide.html#second"><strong>Details', read('index.html'))
            self.assertIn('href="wiki/" aria-current="location">Wiki', read('guide.html'))
            self.assertEqual(read('guide.html').count('application/ld+json'), 1)
            self.assertEqual(read('sitemap.xml').count('/guide.html</loc>'), 1)
            links = read('llms.txt')
            self.assertLess(links.index('/guide.html#first'), links.index('/guide.html#second'))

    def test_unlisted_source_is_excluded_from_ontology_without_a_draft_flag(self):
        (self.edition / 'wiki/old.md').write_text('# Unlisted')
        for link in ({'source': 'zh-hans/wiki/old.md'}, {'url': '/wiki/old.html'}):
            with self.subTest(link=link):
                (self.site / '_ontology/index.json').write_text(json.dumps({'entities': [link]}))
                result = self.build()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Non-public page referenced', result.stdout)

    def test_missing_summary_does_not_silently_unpublish_all_articles(self):
        (self.edition / 'SUMMARY.md').rename(self.edition / 'old-summary.md')
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Missing language summary', result.stdout)

    def test_summary_filters_hidden_and_missing_pages_only_in_build_copy(self):
        custom = '# Custom navigation\n\n- [First](/wiki/b.html)\n'
        (self.site / 'llms.txt').write_text(custom)
        (self.edition / 'wiki/a.md').write_text('# A')
        (self.edition / 'wiki/b.md').write_text('# B')
        (self.edition / 'wiki/c.md').write_text('# C')
        summary = self.edition / 'SUMMARY.md'
        original = (
            '# Summary\n\n* [Home](README.md)\n\n## Guides\n\n'
            '* [SecretLink](./pricing/private.md#details)\n'
            '    * [First \\[B\\]](wiki/b.md#top)\n'
            '        * [Child](wiki/c.md)\n'
            '* [DraftLink](news/draft.md)\n'
            '* [PendingLink](qa/pending.md)\n'
            '* [InheritedLink](wiki/inherited.md)\n'
            '* [MissingLink](wiki/gone.md)\n'
            '    * [Last](wiki/a.md)\n'
            '* [External](https://example.org/page.md?a=b&c=d)\n')
        summary.write_text(original)
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('Filtered 5 non-public or missing entries from zh-hans/SUMMARY.md', result.stdout)
        self.assertEqual(summary.read_text(), original)
        self.assertTrue(self.hidden.exists())
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            files = {m.name: archive.extractfile(m).read() for m in archive if m.isfile()}
        for marker in (b'SecretLink', b'DraftLink', b'PendingLink', b'InheritedLink', b'MissingLink',
                       b'HiddenPrice', b'HiddenNews', b'HiddenAnswer', b'InheritedPrivate', b'wiki/gone'):
            self.assertFalse(any(marker in data for data in files.values()), marker)
        home = files['_book/index.html'].decode()
        self.assertEqual(files['_book/llms.txt'], custom.encode())
        self.assertIn('Guides', home)
        self.assertIn('href="wiki/b.html#top"', home)
        self.assertIn('href="https://example.org/page.md?a=b&amp;c=d"', home)
        self.assertLess(home.index('First [B]'), home.index('Last'))
        self.assertIn('"title":"Child","level":"2.1.1"', home)
        for name in 'abc':
            self.assertIn(f'_book/wiki/{name}.html', files)

    def test_ignored_articles_never_become_assets_or_block_parsing(self):
        # Git treats ? as a wildcard while GitBook treats it literally.
        with (self.site / '.bookignore').open('a') as ignore:
            ignore.write('\n**/privat?.md\n**/scratch.md\n')
        with (self.edition / 'SUMMARY.md').open('a') as summary:
            summary.write('* [SecretPricingName](pricing/private.md)\n    * [PublicChild](pricing/free.md)\n')
        (self.edition / 'pricing/free.md').write_text('# Free\n')
        scratch = self.edition / 'scratch.md'
        scratch.write_text('---\nUnfinishedNote\n')
        for ontology in (False, True):
            with self.subTest(ontology=ontology):
                if ontology:
                    (self.site / '_ontology/index.json').write_text('{"entities":[]}')
                result = self.build()
                self.assertEqual(result.returncode, 0, result.stdout)
                with tarfile.open(self.site / 'book.tar.gz') as archive:
                    self.assertIn(b'PublicChild', archive.extractfile('_book/index.html').read())
                    for member in archive:
                        self.assertNotIn('pricing/private', member.name)
                        self.assertNotIn('scratch.md', member.name)
                        if member.isfile():
                            data = archive.extractfile(member).read()
                            for value in (b'SecretPricingName', b'pricing/private', b'HiddenPrice', b'UnfinishedNote'):
                                self.assertNotIn(value, data, member.name)
                self.assertEqual(scratch.read_text(), '---\nUnfinishedNote\n')
                self.assertTrue(self.hidden.exists())
        (self.site / '_ontology/index.json').write_text('{"entities":[{"source":"zh-hans/pricing/private.md"}]}')
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Non-public page referenced', result.stdout)

    def test_ignored_names_are_not_reused_for_generated_lists(self):
        with (self.site / '.bookignore').open('a') as ignore:
            ignore.write('\n**/page-2.md\n**/pricing/README.md\n')
        (self.edition / 'wiki/page-2.md').write_text('# Ignored pager')
        self.add_wiki_navigation(7)
        for i in range(7):
            (self.edition / f'wiki/doc{i}.md').write_text(f'# Doc {i}')
        (self.edition / 'pricing/README.md').write_text('# Ignored landing')
        (self.edition / 'pricing/free.md').write_text('# Free')
        with (self.edition / 'SUMMARY.md').open('a') as summary:
            summary.write('* [Ignored landing](pricing/README.md)\n    * [Free](pricing/free.md)\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            home = archive.extractfile('_book/index.html').read()
            self.assertNotIn(b'Ignored landing', home)
            self.assertNotIn(b'href="pricing/"', home)
            self.assertNotIn(b'pricing/README.md', home)
            self.assertIn(b'href="pricing/free.html"', home)
            self.assertIn('_book/pricing/free.html', archive.getnames())
            listing = archive.extractfile('_book/wiki/index.html').read()
            self.assertIn(b'rel="next" href="index-page-2.html"', listing)
            self.assertIn(b'Doc 6', archive.extractfile('_book/wiki/index-page-2.html').read())

    def test_ignore_rules_apply_before_generated_files_exist(self):
        with (self.site / '.bookignore').open('a') as ignore:
            ignore.write('\n**/page-2.md\n**/pricing/README.md\n')
        (self.edition / 'pricing/free.md').write_text('# Free')
        self.add_navigation('* [Free](pricing/free.md)\n')
        self.add_wiki_navigation(7)
        for i in range(7):
            (self.edition / f'wiki/doc{i}.md').write_text(f'# Doc {i}')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            self.assertIn('_book/wiki/index-page-2.html', archive.getnames())
            self.assertNotIn(b'href="pricing/"', archive.extractfile('_book/index.html').read())
            self.assertIn('_book/pricing/free.html', archive.getnames())

    def test_ignored_summary_cannot_publish_unrendered_markdown(self):
        (self.site / 'book.tar.gz').write_bytes(b'previous successful package')
        with (self.site / '.bookignore').open('a') as ignore:
            ignore.write('\n**/SUMMARY.md\n')
        (self.edition / 'wiki/public.md').write_text('# Public')
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Language homepage and summary must be public', result.stdout)
        self.assertFalse((self.site / 'book.tar.gz').exists())

    def test_ontology_links_use_the_sitemap_host_without_canonical(self):
        book = self.site / 'book.json'
        config = json.loads(book.read_text())
        config['pluginsConfig']['canonical-link']['baseURL'] = ''
        config['pluginsConfig']['seenical']['sitemap_hostname'] = 'https://kb.example.org'
        book.write_text(json.dumps(config))
        (self.site / '_ontology/index.json').write_text('{"entities":[{"url":"https://kb.example.org/pricing/private.html"}]}')
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Non-public page referenced', result.stdout)

    def test_only_parsed_descriptions_reach_cards_llms_and_jsonld(self):
        descriptions = [
            ('"description": "Public #1" # EditorOnly', 'Public #1'),
            ('description: Public # EditorOnly', 'Public'),
            ('description: 2026-12-16 # EditorOnly', '2026-12-16'),
            ('description: 10086 # EditorOnly', '10086'),
            ('description: >- # EditorOnly\n  First line.\n  Second line.', 'First line. Second line.'),
            ('description: |+ # EditorOnly\n  First line.\n  Second line.', 'First line. Second line.'),
        ]
        for i, (header, _) in enumerate(descriptions):
            self.add_navigation(f'* [Doc {i}](doc{i}.md)\n')
            (self.edition / f'doc{i}.md').write_text(f'---\n{header}\n---\n# Doc {i}\n\nBody fallback.\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            home = archive.extractfile('_book/index.html').read().decode()
            llms = archive.extractfile('_book/llms.txt').read().decode()
            for i, (_, expected) in enumerate(descriptions):
                page = archive.extractfile(f'_book/doc{i}.html').read().decode()
                record = re.search(r'<script type="application/ld\+json">(.*?)</script>', page)
                self.assertEqual(json.loads(record[1])['description'], expected)
                self.assertIn(f'Doc {i}</strong><span>{expected}</span>', home)
                self.assertIn(f'/doc{i}.html): {expected}', llms)
                self.assertNotIn('EditorOnly', home + llms + page)

    def test_generated_lists_do_not_read_same_named_drafts(self):
        for name in ('README', 'page-2'):
            (self.edition / f'wiki/{name}.md').write_text('---\ndraft: true\n---\n# HiddenList\n\nHiddenExcerpt')
        self.add_navigation('* [HiddenList](wiki/README.md)\n')
        for index in range(7):
            (self.edition / f'wiki/doc{index}.md').write_text(f'# Doc {index}')
            self.add_navigation(f'    * [Doc {index}](wiki/doc{index}.md)\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            self.assertNotIn('_book/wiki/index.html', archive.getnames())
            self.assertIn('_book/page-2.html', archive.getnames())
            self.assertIn(b'Doc 6</strong>', archive.extractfile('_book/page-2.html').read())
            for member in archive:
                if member.isfile():
                    data = archive.extractfile(member).read()
                    self.assertNotIn(b'HiddenList', data, member.name)
                    self.assertNotIn(b'HiddenExcerpt', data, member.name)

    def test_hidden_language_home_or_summary_still_stops_build(self):
        for name in ('README.md', 'SUMMARY.md'):
            with self.subTest(name=name):
                path = self.edition / name
                original = path.read_text()
                path.write_text('---\ndraft: true\n---\n' + original)
                result = self.build()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Language homepage and summary must be public', result.stdout)
                self.assertFalse((self.site / 'book.tar.gz').exists())
                path.write_text(original)

    def test_public_ontology_is_copied_verbatim_without_joining_article_ids(self):
        files = {'index.json': '{"entities":[{"id":"internal-plan","name":"Public definition"}]}\n',
                 'graph.jsonld': '{"@graph":[{"@id":"entity:internal-plan","name":"Public definition"}]}\n'}
        for name, text in files.items():
            (self.site / '_ontology' / name).write_text(text)
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            for name, text in files.items():
                self.assertEqual(archive.extractfile('_book/_ontology/' + name).read(), text.encode())
            self.assertFalse(any('pricing/private' in name for name in archive.getnames()))

    def test_explicit_manual_pages_retain_jsonld_without_automatic_sections(self):
        manual = self.edition / '_manual'
        manual.mkdir()
        with (self.edition / 'SUMMARY.md').open('a') as summary:
            summary.write('* [User guide](_manual/guide.md)\n')
        (manual / 'guide.md').write_text('---\nentity_id: manual\ndescription: Manual intro # EditorOnly\n---\n# Guide\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            page = archive.extractfile('_book/_manual/guide.html').read().decode()
            record = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page)[1])
            expected = subprocess.check_output(
                ['git', 'hash-object', '--no-filters', str(manual / 'guide.md')], text=True).strip()
            self.assertEqual(record['version'], 'git-blob:' + expected)
            self.assertEqual(record['identifier'], 'manual')
            self.assertEqual(record['headline'], 'Guide')
            self.assertEqual(record['description'], 'Manual intro')
            self.assertEqual(record['url'], 'https://kb.example.org/_manual/guide.html')
            self.assertNotIn('_book/_manual/index.html', archive.getnames())

    def test_article_scalar_ids_are_preserved_in_jsonld(self):
        scalars = ('2026-12-16', 'true', '10086', '001234', '9007199254740993',
                   '!!int 9007199254740993', '!!timestamp 2026-12-16')
        self.add_wiki_navigation(len(scalars))
        for i, raw in enumerate(scalars):
            (self.edition / f'wiki/doc{i}.md').write_text(f'---\nentity_id: {raw}\n---\n# Article {i}\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            for i, raw in enumerate(scalars):
                page = archive.extractfile(f'_book/wiki/doc{i}.html').read().decode()
                record = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page)[1])
                self.assertEqual(record['identifier'], raw.split()[-1])

    def test_language_specific_footer_and_article_url(self):
        manifest = self.site / 'seenical.json'
        config = json.loads(manifest.read_text())
        config['languages']['en'] = {'source_dir': 'en', 'public_path': '/en/'}
        manifest.write_text(json.dumps(config))
        with (self.site / 'LANGS.md').open('a') as languages:
            languages.write('* [English](en/)\n')
        en = self.site / 'en'
        en.mkdir()
        (en / 'book.json').write_text('{"language":"en"}')
        (en / 'SUMMARY.md').write_text('# Summary\n\n* [Home](README.md)\n* [Guide](guide.md)\n')
        (en / 'README.md').write_text('# Home\n')
        (en / 'guide.md').write_text('---\nentity_id: 001234\ndraft: 00\n---\n# Guide\n')
        (self.edition / 'guide.md').write_text('---\nentity_id: 001234\ndraft: true\n---\n# HiddenTranslation\n')
        (self.site / '_ontology/index.json').write_text(json.dumps({
            'entities': [{'id': '001234', 'pages': {'en': {'source': 'en/guide.md', 'url': '/en/guide.html'}}}]
        }))
        (self.site / '_ontology/graph.jsonld').write_text('{"@graph":[{"@id":"entity:001234"}]}')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            article = archive.extractfile('_book/en/guide.html').read().decode()
            self.assertIn('href="https://seenical.ai" target="_blank" rel="nofollow noopener"', article)
            self.assertIn('"url": "https://kb.example.org/en/guide.html"', article)
            self.assertIn('"inLanguage": "en"', article)
            self.assertIn('"identifier": "001234"', article)
            self.assertIn('hreflang="zh-hans"', article)
            self.assertNotIn('_book/guide.html', archive.getnames())
            self.assertNotIn(b'HiddenTranslation', archive.extractfile('_book/llms.txt').read())
        for link in ({'source': 'zh-hans/guide.md'}, {'url': '/guide.html', 'description': 'HiddenTranslation'}):
            with self.subTest(link=link):
                (self.site / '_ontology/index.json').write_text(json.dumps({
                    'entities': [{'id': '001234', 'pages': {'zh-hans': link}}]
                }))
                result = self.build()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Non-public page', result.stdout)

    def test_preview_fixtures_can_be_added_to_a_copy(self):
        shutil.copytree(ROOT / 'tests/fixtures/zh-hans', self.edition, dirs_exist_ok=True)
        self.add_navigation('* [Start](getting-started.md)\n* [Product](wiki/product-overview.md)\n')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            for example in ('getting-started', 'wiki/product-overview'):
                self.assertIn(f'_book/{example}.html', archive.getnames())

    def test_all_sections_and_publication_boundary(self):
        for section in ('wiki', 'compare', 'pricing', 'qa', 'integrations', 'solutions', 'glossary', 'news'):
            (self.edition / section / 'README.md').write_text(f'# {section}\n')
            self.add_navigation(f'* [{section}]({section}/README.md)\n  * [Example]({section}/example.md)\n')
            (self.edition / section / 'example.md').write_text(
                f'---\nvisibility: public\nentity_id: {section}-sample\nsubject: Product\n'
                'updated_at: 2026-12-15T10:00:00Z\n---\n# Example\n\nPublic text.\n')
        sources = {'_ontology/index.json': '{"entities":[{"id":"pricing-sample"}]}',
                   '_ontology/graph.jsonld': '{"@graph":[]}', '_ontology/schema.yaml': 'types: []',
                   '.well-known/mcp.json': '{}'}
        for name, raw in sources.items():
            path = self.site / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(raw)
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(self.hidden.exists())
        with tarfile.open(self.site / 'book.tar.gz') as archive:
            files = {member.name.removeprefix('_book/'): archive.extractfile(member).read()
                     for member in archive if member.isfile()}
        for name, raw in sources.items():
            self.assertEqual(files[name], raw.encode())
        for value in (b'HiddenNews', b'HiddenPrice', b'HiddenAnswer', b'internal-plan',
                      b'InheritedPrivate', b'PrivateLog', b'PrivateSettings'):
            self.assertFalse(any(value in data for data in files.values()), value)
        for name in ('pricing/private', 'news/draft', 'qa/pending'):
            self.assertFalse(any(name in p for p in files))
        self.assertNotIn('.kb-page-routes.json', files)
        for section in ('wiki', 'compare', 'pricing', 'qa', 'integrations', 'solutions', 'glossary', 'news'):
            self.assertIn(b'example.html', files[section + '/index.html'])
            self.assertIn(('/' + section + '/').encode(), files['llms.txt'])
            url = 'https://kb.example.org/' + section + '/example.html'
            self.assertIn(url.encode(), files['sitemap.xml'])
            html = files[section + '/example.html'].decode()
            records = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html)
            self.assertEqual(len(records), 1)
            article = json.loads(records[0])
            self.assertEqual(article['identifier'], section + '-sample')
            self.assertEqual(article['dateModified'], '2026-12-15T10:00:00Z')
            self.assertEqual(article['url'], url)
            self.assertIn('href="https://seenical.cn" target="_blank" rel="nofollow noopener"', html)
        self.assertNotIn(b'application/ld+json', files['index.html'])
