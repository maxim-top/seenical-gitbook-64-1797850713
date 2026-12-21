import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_languages import exclude_static_copies, prepare_sources, stage_static_pages
from catalog import (LABELS, Link, Page, article_info, filesystem_collisions, localized_labels,
                     prepare_catalog, translated_page)
from machine_index import publish_machine_files


def section_pages(landing, title, children):
    home = Path('README.md')
    pages = {home: Page(home, children=[Link(landing, title)]),
             landing: Page(landing, trail=(Link(landing, title),), children=[Link(path, label) for path, label in children.items()])}
    pages.update({path: Page(path, trail=(Link(landing, title), Link(path, label))) for path, label in children.items()})
    return pages


class CatalogTest(unittest.TestCase):
    def test_pagination_uses_editor_order_and_preserves_existing_articles(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / 'arbitrary-section').mkdir()
            (root / '_ontology').mkdir()
            (root / 'another-section/nested').mkdir(parents=True)
            (root / 'another-section/nested/guide.md').write_text('# Nested guide\n\nDescription.\n')
            (root / '_ontology/private.md').write_text('# Internal')
            (root / 'SUMMARY.md').write_text(
                '# Contents\n\n- [Home](README.md)\n- [Custom section](arbitrary-section/README.md)\n'
                '  - [Chosen title](arbitrary-section/z.md)\n')
            (root / 'README.md').write_text('# Home\n')
            (root / 'arbitrary-section/README.md').write_text('# Custom section\n\nEditor introduction.\n')
            for name in ['z', 'a', 'b', 'c', 'd', 'e']:
                (root / 'arbitrary-section' / (name + '.md')).write_text('# Title\n\nA & B < C.\n')
            (root / 'arbitrary-section/page-2.markdown').write_text('# Existing article\n\nPreserve this route.\n')
            (root / 'arbitrary-section/index-page-2.mdown').write_text('# Another existing article\n')
            (root / 'arbitrary-section/含 空格.md').write_text('# Title\n\nDescription.\n')
            source = [p.relative_to(root) for p in root.rglob('*') if p.is_file()]
            landing = Path('arbitrary-section/README.md')
            children = {landing.parent / 'z.md': 'Chosen title'}
            for name in ('a', 'b', 'c', 'd', 'e'):
                children[landing.parent / f'{name}.md'] = name
            children[landing.parent / '含 空格.md'] = 'Last'
            pages = section_pages(landing, 'Custom section', children)
            sections, _ = prepare_catalog(root, source, LABELS['en'], pages)
            self.assertEqual([s.title for s in sections], ['Custom section'])
            self.assertFalse((root / 'another-section/nested/README.md').exists())
            self.assertNotIn('Internal', (root / 'README.md').read_text())
            first = (root / 'arbitrary-section/README.md').read_text()
            self.assertIn('Editor introduction.', first)
            self.assertLess(first.index('Chosen title'), first.index('href="a.html"'))
            self.assertEqual(first.count('class="kb-card"'), 6)
            self.assertIn('A &amp; B &lt; C.', first)
            self.assertIn('href="index-index-page-2.html"', first)
            second = (root / 'arbitrary-section/index-index-page-2.md').read_text()
            self.assertNotIn('href="page-2.html"', second)
            self.assertIn('rel="prev" href="./"', second)
            summary = (root / 'SUMMARY.md').read_text()
            self.assertIn('(<arbitrary-section/index-index-page-2.md>)', summary)
            self.assertNotIn('(<arbitrary-section/含 空格.md>)', summary)
            self.assertIn('%E5%90%AB%20%E7%A9%BA%E6%A0%BC.html', second)

    def test_switch_uses_nearest_translated_section(self):
        landing = Link(Path('arbitrary-section/README.md'), 'Section')
        article = Link(Path('different/missing.md'), 'Missing')
        documents = {Path('arbitrary-section/index.html'), Path('index.html')}
        self.assertEqual(translated_page('en', (landing, article), documents), Path('en/arbitrary-section/index.html'))
        self.assertEqual(translated_page('en', (article,), documents), Path('en/index.html'))

    def test_same_source_article_aliases_keep_both_url_spellings(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            source, stage = root / 'source' / 'en', root / 'stage' / 'en'
            source.mkdir(parents=True)
            stage.mkdir(parents=True)
            articles = (Path('Guide.md'), Path('guide.mdown'))
            (source / articles[0]).write_text('# Guide')
            (source / articles[1]).hardlink_to(source / articles[0])
            for article in articles:
                (stage / article).write_text('# Guide')

            (stage / 'README.md').write_text('# Home')
            pages = section_pages(articles[0], 'Guide', {articles[1]: 'Alias'})
            _, owners = prepare_catalog(stage, articles, LABELS['en'], pages, source=source)
            owners.pop(Path('index.html'))

            self.assertEqual(owners, {article.with_suffix('.html'): article for article in articles})

    def test_distinct_articles_with_colliding_urls_name_both_sources(self):
        for first, second in [('Guide.md', 'guide.mdown'), ('Guide.md', 'Guide.mdown'),
                              ('Café.md', 'cafe\u0301.mdown')]:
            with self.subTest(first=first, second=second), TemporaryDirectory() as temp:
                folder = Path(temp).resolve() / 'en'
                folder.mkdir()
                articles = (Path(first), Path(second))
                (folder / first).write_text('# First article')
                (folder / second).write_text('# Second article')

                with self.assertRaisesRegex(ValueError, 'Conflicting article output paths') as error:
                    prepare_catalog(folder, articles, LABELS['en'], {path: Page(path) for path in articles})

                self.assertIn(f'en/{first}', str(error.exception))
                self.assertIn(f'en/{second}', str(error.exception))

    def test_filesystem_probe_compares_actual_unicode_paths(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            paths = [Path('Café.html'), Path('Cafe\u0301.html'), Path('other.html')]
            (root / paths[0]).mkdir()
            (root / paths[1]).mkdir(exist_ok=True)
            expected = [paths[:2]] if (root / paths[0]).samefile(root / paths[1]) else []
            self.assertEqual(filesystem_collisions(root, paths), expected)

    def test_stage_static_page_instead_of_overwriting_it_with_homepage(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'en').mkdir()
            (root / 'en/README.md').write_text('Original homepage')
            (root / 'en/INDEX.html').write_text('Static page')
            owners = {Path('index.html'): Path('README.md'), Path('INDEX.html'): Path('INDEX.html')}
            group = [Path('index.html'), Path('INDEX.html')]
            with patch('build_languages.filesystem_collisions', return_value=[group]):
                staged = stage_static_pages(root / 'en', root / 'static', list(owners.values()), owners)

            self.assertEqual(staged, [Path('INDEX.html')])
            self.assertEqual((root / 'static/INDEX.html').read_text(), 'Static page')
            self.assertEqual((root / 'en/README.md').read_text(), 'Original homepage')
            self.assertEqual((root / 'en/INDEX.html').read_text(), 'Static page')

    def test_static_copy_exclusions_update_only_the_disposable_bookignore(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            book = root / 'book'
            book.mkdir()
            original = root / 'original.bookignore'
            original.write_bytes(b'/scripts/')
            (book / '.bookignore').symlink_to(original)
            exclude_static_copies(book, [Path('en/INDEX.html'), Path('en/[notes]*/page?.html')])
            self.assertEqual(original.read_bytes(), b'/scripts/')
            self.assertEqual((book / '.bookignore').read_bytes(),
                             b'/scripts/\n/.bookignore\n/en/INDEX.html\n/en/[notes]\\*/page?.html\n')

    def test_existing_index_keeps_its_public_route(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / 'reference').mkdir()
            (root / 'SUMMARY.md').write_text('* [Home](README.md)\n')
            (root / 'README.md').write_text('# Home\n')
            (root / 'reference/index.markdown').write_text('# Reference\n\nOriginal introduction.\n')
            (root / 'reference/guide.mdown').write_text('# Guide\n\nRead this first.\n')
            files = [path.relative_to(root) for path in root.rglob('*') if path.is_file()]

            landing, guide = Path('reference/index.markdown'), Path('reference/guide.mdown')
            pages = section_pages(landing, 'Reference', {guide: 'Guide'})
            sections, _ = prepare_catalog(root, files, LABELS['en'], pages)

            self.assertEqual([section.path for section in sections], [Path('reference/index.markdown')])
            self.assertFalse((root / 'reference/README.md').exists())
            self.assertIn('href="reference/"', (root / 'README.md').read_text())
            landing = (root / 'reference/index.markdown').read_text()
            self.assertIn('Original introduction.', landing)
            self.assertIn('href="guide.html"', landing)

    def test_only_summary_routes_are_owned(self):
        with TemporaryDirectory() as temp:
            project = Path(temp).resolve()
            root = project / 'en'
            reference = root / 'reference'
            reference.mkdir(parents=True)
            summary = ('* [Reference](reference/index.mdown)\n'
                       '  * [Published](reference/page-2.markdown)\n')
            (root / 'SUMMARY.md').write_text(summary)
            (root / 'README.md').write_text('# Home\n')
            (root / 'README.markdown').write_text('# Draft homepage\n')
            (reference / 'index.mdown').write_text('# Reference\n\nPublished introduction.\n')
            (reference / 'README.md').write_text('# Draft introduction\n')
            (reference / 'page-2.markdown').write_text('# Published\n\nPublished article.\n')
            (reference / 'page-2.md').write_text('# Draft article\n')
            files = [path.relative_to(root) for path in root.rglob('*') if path.is_file()]

            pages = section_pages(Path('reference/index.mdown'), 'Reference',
                                  {Path('reference/page-2.markdown'): 'Published'})
            sections, owners = prepare_catalog(root, files, LABELS['en'], pages)
            self.assertEqual([section.path for section in sections], [Path('reference/index.mdown')])
            self.assertEqual((root / 'SUMMARY.md').read_text(), summary)
            self.assertIn('href="reference/"', (root / 'README.md').read_text())
            self.assertEqual((root / 'README.markdown').read_text(), '# Draft homepage\n')
            self.assertEqual((reference / 'README.md').read_text(), '# Draft introduction\n')
            self.assertEqual((reference / 'page-2.markdown').read_text(), '# Published\n\nPublished article.\n')
            landing = (reference / 'index.mdown').read_text()
            self.assertIn('Published introduction.', landing)
            self.assertEqual(landing.count('href="page-2.html"'), 1)
            self.assertNotIn('Draft', landing)

            destination = project / 'output'
            destination.mkdir()
            published = Path('en') / owners[Path('reference/index.html')]
            title, description = article_info(project / published)
            publish_machine_files(project, destination, '', {'reference/': published},
                                  {published.as_posix(): {'description': description}}, [(published.as_posix(), title, '')])
            llms = (destination / 'llms.txt').read_text()
            self.assertIn('[Reference](/reference/): Published introduction.', llms)
            self.assertNotIn('Draft', llms)

    def test_root_static_route_is_reserved_only_for_language_at_root(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            source, book = root / 'source', root / 'build' / 'source'
            source.mkdir()
            book.parent.mkdir()
            (source / 'seenical.json').write_text(json.dumps({
                'default_language': 'en',
                'legacy_root_language': 'es',
                'languages': {'es': {'source_dir': 'es', 'public_path': '/'},
                              'en': {'source_dir': 'en', 'public_path': '/en/'}},
            }))
            for code in ('es', 'en'):
                folder = source / code
                (folder / 'reference').mkdir(parents=True)
                (folder / 'README.md').write_text('# Home\n')
                (folder / 'SUMMARY.md').write_text('* [Home](README.md)\n')
                for number in range(7):
                    (folder / 'reference' / f'article-{number}.md').write_text(f'# Article {number}\n')
            (source / 'reference').mkdir()
            static = source / 'reference/Page-2.HTML'
            static.write_text('<p>Existing static page.</p>\n')

            language_files = prepare_sources(source, book)
            for code, (files, shared_routes, _) in language_files.items():
                landing = Path('reference/README.md')
                (book / code / landing).write_text('# Reference')
                files.append(landing)
                children = {path: 'Article' for path in files if path.name.startswith('article-')}
                pages = section_pages(landing, 'Reference', children)
                prepare_catalog(book / code, files, LABELS['en'], pages, shared_routes=shared_routes)
            self.assertFalse((book / 'es/reference/page-2.md').exists())
            self.assertTrue((book / 'es/reference/index-page-2.md').is_file())
            self.assertTrue((book / 'en/reference/page-2.md').is_file())
            self.assertEqual((book / 'reference/Page-2.HTML').read_bytes(), static.read_bytes())

    def test_description_fallback_uses_body_only(self):
        with TemporaryDirectory() as temp:
            article = Path(temp) / 'article.md'
            article.write_text('---\nsubject: Internal metadata\n---\n# Guide\n\nPublic intro.\n')
            self.assertEqual(article_info(article), ('Guide', 'Public intro.'))

    def test_language_can_override_chrome_and_catalog_labels(self):
        common = {'pluginsConfig': {'kb': {'labels': {'share': 'Share & copy'}}}}
        edition = {'pluginsConfig': {'kb': {'labels': {'home': 'Inicio', 'articles': 'Guías',
                                                       'appearance': 'Apariencia'}}}}
        labels, appearance = localized_labels('es', common, edition)
        self.assertEqual(labels.home, 'Inicio')
        self.assertEqual(labels.articles, 'Guías')
        self.assertEqual(labels.share, 'Share &amp; copy')
        self.assertEqual(appearance.appearance, 'Apariencia')

    def test_llms_respects_navigation_order_and_rendered_pages(self):
        with TemporaryDirectory() as temp:
            project = Path(temp).resolve()
            (project / 'en').mkdir()
            destination = project / 'output'
            destination.mkdir()
            pages = {f'{key}.html': Path(f'en/{key}.md') for key in 'abc'}
            for path in pages.values():
                (project / path).write_text('# Test')
            articles = {str(path): {} for path in pages.values()}
            articles['en/b.md']['title'] = 'Nested'
            links = [('en/c.md', 'First', '#start'), ('en/a.md', 'Second', ''), ('en/missing.md', 'Missing', '')]
            publish_machine_files(project, destination, 'https://docs.example.invalid', pages, articles, links)
            links = (destination / 'llms.txt').read_text()
            self.assertIn('c.html#start', links)
            self.assertLess(links.index('[First]'), links.index('[Second]'))
            self.assertNotIn('Nested', links)
            self.assertNotIn('Missing', links)
