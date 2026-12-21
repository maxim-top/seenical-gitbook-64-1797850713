import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from build_languages import prepare_sources
from catalog import PAGE_ROUTES_FILE, STATIC_PAGES
from language_layout import HtmlLinks, finalize, publish_build, rewrite_url


class LanguageLayoutTest(unittest.TestCase):
    def test_homepage_lookup_uses_the_rendered_case_alias(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            native = root / 'native'
            (native / 'es').mkdir(parents=True)
            (native / 'es/INDEX.html').write_text('<p>Original homepage</p>')
            (native / PAGE_ROUTES_FILE).write_text(json.dumps({'aliases': {
                'es/index.html': 'es/INDEX.html',
            }}))
            archive = root / 'book.tar.gz'
            layout = {'legacy_root_language': 'es', 'languages': {'es': {}}}

            with patch('language_layout.published_path_collision', return_value=(Path('INDEX.html'), Path('index.html'))):
                finalize(native, root / 'output', 'es', '', layout=layout, archive=archive)

            with tarfile.open(archive) as package:
                for route in ('index.html', 'es/index.html', 'INDEX.html'):
                    self.assertEqual(package.extractfile('_book/' + route).read(), b'<p>Original homepage</p>')

    def test_parked_static_page_keeps_its_original_url_and_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            native = root / 'native'
            static = native / STATIC_PAGES / 'es/INDEX.html'
            static.parent.mkdir(parents=True)
            static.write_bytes(b'<p>Legacy static index</p>\n')
            (native / 'es').mkdir()
            (native / 'es/index.html').write_text('<p>Rendered homepage</p>')
            archive = root / 'book.tar.gz'
            layout = {'legacy_root_language': 'es', 'languages': {'es': {}}}

            with patch('language_layout.published_path_collision', return_value=(Path('INDEX.html'), Path('index.html'))):
                finalize(native, root / 'output', 'es', 'https://docs.example', layout=layout, archive=archive)

            with tarfile.open(archive) as package:
                self.assertFalse(any(STATIC_PAGES in name for name in package.getnames()))
                self.assertEqual(package.extractfile('_book/INDEX.html').read(), static.read_bytes())
                self.assertIn(b'Rendered homepage', package.extractfile('_book/index.html').read())

    def test_case_aliases_publish_the_summary_spellings_with_working_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            native = root / 'native'
            (native / 'es/runbooks').mkdir(parents=True)
            (native / 'es/index.html').write_text('<a href="Runbooks/">Section</a>')
            (native / 'es/runbooks/index.html').write_text(
                '<head></head><header class="kb-header" data-kb-source="Runbooks/index.md"></header>'
                '<p>Original introduction.</p><a href="page-2.html">Next</a>')
            (native / 'es/runbooks/page-2.html').write_text('<p>Next page</p>')
            (native / PAGE_ROUTES_FILE).write_text(json.dumps({'aliases': {
                'es/Runbooks/index.html': 'es/runbooks/index.html',
            }}))
            archive = root / 'book.tar.gz'
            layout = {'legacy_root_language': 'es', 'languages': {'es': {}}}

            with patch('language_layout.published_path_collision', return_value=(Path('Runbooks'), Path('runbooks'))):
                finalize(native, root / 'output', 'es', 'https://docs.example', layout=layout, archive=archive)

            with tarfile.open(archive) as package:
                self.assertNotIn(f'_book/{PAGE_ROUTES_FILE}', package.getnames())
                self.assertIn(b'href="Runbooks/"', package.extractfile('_book/index.html').read())
                for name in ('Runbooks', 'runbooks'):
                    page = package.extractfile(f'_book/{name}/index.html').read()
                    self.assertIn(b'Original introduction.', page)
                    self.assertIn(b'href="https://docs.example/Runbooks/"', page)
                aliased = package.extractfile('_book/Runbooks/index.html').read()
                self.assertIn(b'href="../runbooks/page-2.html"', aliased)
                self.assertIn('_book/runbooks/page-2.html', package.getnames())

    def test_case_only_language_namespace_and_existing_llms_survive_packaging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            native = root / 'native'
            files = {
                'es/index.html': '<header class="kb-header" data-kb-source="README.md"></header>',
                'es/NL/index.html': '<p>Section</p>',
                'nl/index.html': '<p>Dutch home</p>',
                'es/llms.txt': '# Custom index\n\nKeep this file.\n',
            }
            for name, content in files.items():
                file = native / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(content)
            project = root / 'project'
            (project / 'es').mkdir(parents=True)
            (project / 'es/README.md').write_text('# Home')
            archive = root / 'book.tar.gz'
            layout = {'legacy_root_language': 'es', 'languages': {'es': {}, 'nl': {}}}

            with patch('language_layout.published_path_collision', return_value=(Path('NL'), Path('nl'))):
                finalize(native, root / 'output', 'es', '', layout=layout, project=project, archive=archive)

            with tarfile.open(archive) as package:
                for name, original in [('NL/index.html', 'es/NL/index.html'),
                                       ('nl/index.html', 'nl/index.html'), ('llms.txt', 'es/llms.txt')]:
                    self.assertEqual(package.extractfile(f'_book/{name}').read(), files[original].encode())

    def test_case_insensitive_packaging_keeps_both_parent_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            native = root / 'native'
            files = {
                'es/index.html': '<title>Home</title>',
                'es/runbooks/index.html': '<a href="page-2.html">Next page</a>',
                'es/runbooks/page-2.html': '<p>Second page</p>',
                'Runbooks/Archive.html': '<p>Existing archive</p>',
            }
            for name, content in files.items():
                file = native / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(content)
            destination = root / 'build/_book'
            destination.mkdir(parents=True)
            (destination.parent / '.language-build').touch()
            (destination / 'previous.html').write_text('Previous published files')
            archive = root / 'book.tar.gz'
            layout = {'legacy_root_language': 'es', 'languages': {'es': {}}}
            with patch('language_layout.published_path_collision', return_value=(Path('Runbooks'), Path('runbooks'))):
                publish_build(native, destination, 'es', '', None, layout, archive=archive)
                with self.assertRaisesRegex(ValueError, 'Use make package'):
                    publish_build(native, destination, 'es', '', None, layout)

            with tarfile.open(archive) as package:
                self.assertIn('_book/Runbooks', package.getnames())
                self.assertIn('_book/runbooks', package.getnames())
                for name, source in [('Runbooks/Archive.html', 'Runbooks/Archive.html'),
                                     ('runbooks/index.html', 'es/runbooks/index.html'),
                                     ('runbooks/page-2.html', 'es/runbooks/page-2.html')]:
                    self.assertEqual(package.extractfile('_book/' + name).read(), files[source].encode())
            self.assertEqual((destination / 'previous.html').read_text(), 'Previous published files')

    def test_build_from_combined_and_legacy_layouts(self):
        template = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory)
            manifest = json.loads((template / 'seenical.json').read_text())
            manifest['languages']['en'] = {'source_dir': 'en', 'public_path': '/en/'}
            (site / 'book.json').write_text('{"plugins": []}')
            for code in manifest['languages']:
                source = site / '_book' / code
                source.mkdir(parents=True)
                (source / 'index.html').write_text(f'<html>{code}</html>')
                (source / 'article.html').write_text(f'<html>{code} article</html>')
            (site / 'seenical.json').write_text(json.dumps(manifest))
            def build():
                subprocess.run([sys.executable, str(template / 'scripts/language_layout.py')],
                               cwd=site, check=True, capture_output=True)
                output = site / '.build/_book'
                return {str(p.relative_to(output)): p.read_bytes() for p in output.rglob('*') if p.is_file()}
            combined = build()
            self.assertIn(b'zh-hans article', combined['article.html'])
            self.assertIn(b'en article', combined['en/article.html'])
            legacy = {key: manifest[key] for key in ('languages', 'default_language', 'legacy_root_language')}
            (site / 'site-layout.json').write_text(json.dumps({**legacy, 'version': 2}))
            (site / 'seenical.json').write_text('{"template":"seenical","repository_version":1}')
            self.assertEqual(combined, build())

    def test_shared_assets_move_relative_to_published_page(self):
        self.assertEqual('../../gitbook/app.js', rewrite_url(
            '../../../gitbook/app.js', 'zh-hans/articles/section/demo.html',
            'articles/section/demo.html', 'zh-hans', 'https://fixture.invalid/'))

    def test_language_switch_from_default_and_secondary(self):
        self.assertEqual('en/', rewrite_url('../en/', 'zh-hans/index.html',
            'index.html', 'zh-hans', 'https://fixture.invalid/'))
        self.assertEqual('../', rewrite_url('../zh-hans/', 'en/index.html',
            'en/index.html', 'zh-hans', 'https://fixture.invalid/'))

    def test_encoded_filename_query_and_fragment(self):
        self.assertEqual('/articles/%E4%B8%AD%E6%96%87.html?q=1#details', rewrite_url(
            '/zh-hans/articles/%E4%B8%AD%E6%96%87.html?q=1#details',
            'zh-hans/index.html', 'index.html', 'zh-hans', 'https://fixture.invalid/'))

    def test_literal_percent_in_native_links_uses_existing_file(self):
        url = 'notes%20archive.html?q=1#details'
        args = (url, 'es/reference/index.html', 'reference/index.html', 'es', 'https://fixture.invalid')
        targets = {'es/reference/notes%20archive.html'}
        self.assertEqual('notes%2520archive.html?q=1#details', rewrite_url(*args, known_paths=targets))
        targets.add('es/reference/notes archive.html')
        self.assertEqual(url, rewrite_url(*args, known_paths=targets))

    def test_preview_keeps_same_site_links_on_preview_origin(self):
        official = 'https://fixture.invalid'
        url = official + '/zh-hans/articles/guide.html?mode=quick#start'
        arguments = (url, 'en/index.html', 'index.html', 'zh-hans', official)
        self.assertEqual('/articles/guide.html?mode=quick#start', rewrite_url(*arguments, preview=True))
        self.assertEqual(official + '/articles/guide.html?mode=quick#start', rewrite_url(*arguments))

        external = 'https://elsewhere.invalid/en/guide.html'
        self.assertEqual(external, rewrite_url(external, 'en/index.html', 'index.html', '', official, preview=True))
        href = f'<link rel="canonical" href="{official}/en/"><a href="{official}/en/">Guide</a>'
        rewrite = lambda value: rewrite_url(value, 'en/index.html', 'index.html', '', official, preview=True)
        self.assertEqual(f'<link rel="canonical" href="{official}/en/"><a href="/en/">Guide</a>',
                         HtmlLinks(href, rewrite).render())

    def test_preview_treats_same_site_host_without_a_path_as_root(self):
        official = 'https://fixture.invalid'
        for suffix in ('', '?lang=en#top'):
            value = official + suffix
            self.assertEqual('/' + suffix, rewrite_url(value, 'en/index.html', 'index.html', '', official, preview=True))
            self.assertEqual(value, rewrite_url(value, 'en/index.html', 'index.html', '', official))
        external = 'https://elsewhere.invalid?lang=en#top'
        self.assertEqual(external, rewrite_url(external, 'en/index.html', 'index.html', '', official, preview=True))

    def test_external_urls_and_anchor_only_are_untouched(self):
        for value in ('https://other.invalid/zh-hans/a', 'mailto:a@b.invalid', '#details', 'data:image/png;base64,a'):
            self.assertEqual(value, rewrite_url(value, 'zh-hans/index.html',
                'index.html', 'zh-hans', 'https://fixture.invalid/'))

    def test_subpath_hosting_does_not_rewrite_outside_site(self):
        self.assertEqual('https://fixture.invalid/docs/articles/a.html', rewrite_url(
            'https://fixture.invalid/docs/zh-hans/articles/a.html', 'zh-hans/index.html',
            'index.html', 'zh-hans', 'https://fixture.invalid/docs/'))
        self.assertEqual('/zh-hans/a.html', rewrite_url('/zh-hans/a.html',
            'zh-hans/index.html', 'index.html', 'zh-hans', 'https://fixture.invalid/docs/'))

    def test_html_rewrites_only_actual_url_attributes(self):
        source = """<script>const config = 'href="/zh-hans/"';</script>
<!-- <a href="/zh-hans/"> -->
<a data-copy='href="/zh-hans/"' href="/zh-hans/">home</a>
<link rel="canonical" href="https://fixture.invalid/zh-hans/">"""
        expected = source.replace('href="/zh-hans/">home', 'href="/">home')
        rewrite = lambda url: rewrite_url(url, 'zh-hans/index.html', 'index.html', 'zh-hans', 'https://fixture.invalid/')
        self.assertEqual(expected, HtmlLinks(source, rewrite).render())

    def test_site_footer_links_resolve_from_the_site_root(self):
        source = (
            '<a data-seenical-site-path="/" href=".">Home</a>'
            '<a href="sitemap.xml" data-seenical-site-path="/sitemap.xml">Sitemap</a>'
            '<a href="https://company.invalid/en/?ref=docs#products">Official Website</a>'
            '<a href="guide.html">Article</a>'
        )
        old = 'en/index.html'
        site_url = 'https://fixture.invalid'
        for page, root, sitemap, article in (
                ('index.html', './', 'sitemap.xml', 'en/guide.html'),
                ('en/index.html', '../', '../sitemap.xml', 'guide.html'),
                ('en/guides/setup.html', '../../', '../../sitemap.xml', '../guide.html')):
            with self.subTest(page=page):
                rewrite = lambda url: rewrite_url(url, old, page, '', site_url, preview=True)
                output = HtmlLinks(source, rewrite, page).render()
                expected = source.replace('href="."', f'href="{root}"')
                expected = expected.replace('href="sitemap.xml"', f'href="{sitemap}"')
                expected = expected.replace('href="guide.html"', f'href="{article}"')
                self.assertEqual(expected, output)

    def test_root_language_keeps_article_paths_when_homepage_changes(self):
        site = 'https://fixture.invalid/'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'en').mkdir()
            (source / 'en/index.html').write_text('<head></head><h1>English homepage</h1><a href="./">English home</a>')
            (source / 'zh-hans/index.html').write_text('<head></head><h1>Chinese homepage</h1>')
            (source / 'zh-hans/guide.html').write_text('<head></head><a href="./">Chinese home</a>')
            (source / 'en/guide.html').write_text('<head></head>English article')
            entries = ['zh-hans/', 'zh-hans/guide.html', 'en/', 'en/guide.html']
            (source / 'sitemap.xml').write_text('<urlset>' + ''.join(
                f'<url><loc>{site}{path}</loc></url>' for path in entries) + '</urlset>')
            layout = {'legacy_root_language': 'zh-hans'}
            for index, default in enumerate(('zh-hans', 'en', 'zh-hans')):
                with self.subTest(default=default):
                    output = root / str(index)
                    finalize(source, output, default, site, layout=layout)
                    self.assertTrue((output / 'en/guide.html').is_file())
                    self.assertFalse((output / 'zh-hans/guide.html').exists())
                    root_home = (output / 'index.html').read_text()
                    primary_article = (output / 'guide.html').read_text()
                    sitemap = (output / 'sitemap.xml').read_text()
                    self.assertIn(f'<loc>{site}guide.html</loc>', sitemap)
                    self.assertIn(f'<loc>{site}en/guide.html</loc>', sitemap)
                    if default == 'zh-hans':
                        self.assertIn('Chinese homepage', root_home)
                        self.assertIn(f'rel="canonical" href="{site}"', root_home)
                        self.assertIn(f'<loc>{site}</loc>', sitemap)
                        self.assertIn('href="./"', primary_article)
                    else:
                        self.assertIn('English homepage', root_home)
                        self.assertIn('href="./"', root_home)
                        self.assertIn('href="zh-hans/"', primary_article)
                        self.assertIn(f'<loc>{site}zh-hans/</loc>', sitemap)

    def test_switching_default_language_moves_articles_navigation_and_sitemap_to_root(self):
        site = 'https://fixture.invalid/'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            pages = []
            for language in ('zh-hans', 'en'):
                articles = source / language / 'articles'
                articles.mkdir(parents=True)
                (articles / 'guide.html').write_text(f'<head></head><p>{language} guide</p><a href="../">Home</a>')
                (articles / 'logo.png').write_text(f'{language} logo')
                (articles.parent / 'index.html').write_text(
                    f'<head></head><h1>{language}</h1><a href="articles/guide.html">Guide</a>')
                pages.extend([f'{language}/', f'{language}/articles/guide.html'])
            (source / 'sitemap.xml').write_text('<urlset>' + ''.join(
                f'<url><loc>{site}{page}</loc></url>' for page in pages) + '</urlset>')

            for index, (default, other) in enumerate((('zh-hans', 'en'), ('en', 'zh-hans'), ('zh-hans', 'en'))):
                with self.subTest(default=default):
                    output = root / str(index)
                    finalize(source, output, default, site, layout={'legacy_root_language': default})
                    home = (output / 'index.html').read_text()
                    root_guide = (output / 'articles/guide.html').read_text()
                    other_guide = (output / other / 'articles/guide.html').read_text()
                    self.assertIn(f'<h1>{default}</h1>', home)
                    self.assertIn('href="articles/guide.html"', home)
                    self.assertIn(f'<p>{default} guide</p>', root_guide)
                    self.assertIn(f'<p>{other} guide</p>', other_guide)
                    self.assertIn(f'href="{site}articles/guide.html"', root_guide)
                    self.assertIn(f'href="{site}{other}/articles/guide.html"', other_guide)
                    self.assertFalse((output / default / 'articles/guide.html').exists())
                    self.assertEqual(f'{default} logo', (output / 'articles/logo.png').read_text())
                    self.assertEqual(f'{other} logo', (output / other / 'articles/logo.png').read_text())
                    sitemap = (output / 'sitemap.xml').read_text()
                    self.assertIn(f'<loc>{site}articles/guide.html</loc>', sitemap)
                    self.assertIn(f'<loc>{site}{other}/articles/guide.html</loc>', sitemap)

    def test_stock_logo_uses_the_page_languages_own_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            for code in ('zh-hans', 'en'):
                assets = source / code / 'assets'
                assets.mkdir(parents=True)
                (assets / 'logo.png').write_text(code)
                pages = source / code / 'articles'
                pages.mkdir()
                html = ('<a class="book-logo-root" href="/"><div class="book-logo"><img src="/assets/logo.png"></div></a>'
                        '<a href="/assets/logo.png">Download the site logo</a><img src="/assets/logo.png">'
                        '<img src="https://external.invalid/assets/logo.png">')
                (pages / 'guide.html').write_text(html)
                (source / code / 'index.html').write_text(html)
            for default, other in (('en', 'zh-hans'), ('zh-hans', 'en')):
                output = root / default
                finalize(source, output, default, 'https://fixture.invalid/', layout={
                    'legacy_root_language': default, 'languages': {'zh-hans': {}, 'en': {}}})
                for prefix, code in (('', default), (other + '/', other)):
                    self.assertEqual(code, (output / prefix / 'assets/logo.png').read_text())
                    for file, ref in (('index.html', 'assets/logo.png'), ('articles/guide.html', '../assets/logo.png')):
                        html = (output / prefix / file).read_text()
                        self.assertIn(f'<div class="book-logo"><img src="{ref}">', html)
                        self.assertIn('<a href="/assets/logo.png">Download the site logo</a>', html)
                        self.assertIn('</a><img src="/assets/logo.png">', html)
                        self.assertIn('src="https://external.invalid/assets/logo.png"', html)

    def test_root_language_alias_does_not_replace_a_directory_homepage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            destination = root / '.build/_book'
            site = 'https://fixture.invalid/'
            layout = {'legacy_root_language': 'zh-hans'}
            publish_build(source, destination, 'zh-hans', site, None, layout)
            before = (destination / 'zh-hans/index.html').read_text()
            conflict = source / 'zh-hans/zh-hans/index.html'
            conflict.parent.mkdir()
            conflict.write_text('<h1>Article directory homepage</h1>')

            with self.assertRaisesRegex(ValueError, 'homepage path already occupied: zh-hans/index.html'):
                publish_build(source, destination, 'zh-hans', site, None, layout)
            self.assertEqual(before, (destination / 'zh-hans/index.html').read_text())
            self.assertIn('Article directory homepage', conflict.read_text())

    def test_failed_rebuild_preserves_previous_managed_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            destination = root / '.build/_book'
            publish_build(source, destination, 'zh-hans', 'https://fixture.invalid/', None)
            (source / 'article.html').write_text('shared')
            (source / 'zh-hans/article.html').write_text('language-specific')
            with self.assertRaisesRegex(ValueError, 'collision'):
                publish_build(source, destination, 'zh-hans', 'https://fixture.invalid/', None)
            self.assertEqual('<h1>Chinese homepage</h1>', (destination / 'index.html').read_text())

    def source(self, root):
        source = root / 'native'
        (source / 'zh-hans').mkdir(parents=True)
        (source / 'index.html').write_text('Native language chooser')
        (source / 'zh-hans/index.html').write_text('<h1>Chinese homepage</h1>')
        return source

    def test_output_keeps_hidden_files_and_native_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'zh-hans/.well-known').mkdir()
            (source / 'zh-hans/.well-known/test').write_bytes(b'attachment')
            finalize(source, root / 'site', 'zh-hans', 'https://fixture.invalid/')
            self.assertEqual(b'attachment', (root / 'site/.well-known/test').read_bytes())
            self.assertEqual('Native language chooser', (source / 'index.html').read_text())

    def test_collision_fails_before_creating_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'article.html').write_text('shared')
            (source / 'zh-hans/article.html').write_text('language-specific')
            with self.assertRaisesRegex(ValueError, 'collision'):
                finalize(source, root / 'site', 'zh-hans', 'https://fixture.invalid/')
            self.assertFalse((root / 'site').exists())

    def test_static_files_follow_the_language_published_at_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'en').mkdir()
            (source / 'en/index.html').write_text('English')
            # These names put the root file on opposite sides of the locale in traversal order.
            assets = ['assets/styles.css', 'images/hero.svg', 'downloads/guide.pdf', 'z/fonts/site.woff2']
            for scope in ('', 'en', 'zh-hans'):
                for name in assets:
                    target = source / scope / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(scope or 'shared')
            (source / 'downloads/index.html').write_text('Download guide')
            for index, language in enumerate(('en', 'zh-hans', 'en')):
                output = root / str(index)
                other = 'en' if language == 'zh-hans' else 'zh-hans'
                layout = {'legacy_root_language': language, 'languages': {language: {}, other: {}}}
                finalize(source, output, language, 'https://fixture.invalid/', layout=layout, preview=index == 1)
                self.assertIn('Download guide', (output / 'downloads/index.html').read_text())
                for name in assets:
                    self.assertEqual(language, (output / name).read_text())
                    self.assertEqual(other, (output / other / name).read_text())
                    self.assertEqual('shared', (source / name).read_text())
            (source / 'en/images/hero.svg').unlink()
            finalize(source, root / 'fallback', 'en', 'https://fixture.invalid/', layout=layout)
            self.assertEqual('shared', (root / 'fallback/images/hero.svg').read_text())

    def test_prefixed_language_reads_shared_assets_through_its_relative_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            files = {
                'en/wiki/guide.html': '<img src="../images/banner.svg?v=1#top">',
                'en/index.html': 'English',
                'images/banner.svg': 'shared v1',
                'zh-hans/images/banner.svg': 'Chinese override',
                'styles/theme.css': 'p{background:url(../images/banner.svg)}',
                'downloads/index.html': 'Root article',
                'downloads/guide.pdf': 'shared download',
            }
            for name, text in files.items():
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            for index, language in enumerate(('zh-hans', 'en')):
                output = root / str(index)
                layout = {'legacy_root_language': language, 'languages': {'en': {}, 'zh-hans': {}}}
                if language == 'en':
                    (source / 'images/banner.svg').write_text('shared v2')
                config = {'languages': {code: {'source_dir': code} for code in layout['languages']}}
                (source / 'seenical.json').write_text(json.dumps(config))
                staging = root / ('stage' + str(index))
                staging.mkdir()
                book = staging / 'book'
                prepare_sources(source, book)
                finalize(book, output, language, 'https://fixture.invalid/', layout=layout)
                english = output / 'en' if language == 'zh-hans' else output
                page = english / 'wiki/guide.html'
                self.assertIn('../images/banner.svg?v=1#top', page.read_text())
                self.assertEqual('shared v' + str(index + 1), (page.parent / '../images/banner.svg').read_text())
                self.assertEqual(files['styles/theme.css'], (english / 'styles/theme.css').read_text())
                self.assertEqual('shared download', (english / 'downloads/guide.pdf').read_text())
                self.assertFalse((source / 'en/images/banner.svg').exists())
                other = 'en' if language == 'zh-hans' else 'zh-hans'
                self.assertFalse((output / other / 'downloads/index.html').exists())

    def test_legacy_import_keeps_custom_rules_and_respects_shared_file_exclusions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'seenical.json').write_text(json.dumps({'languages': {'en': {'source_dir': 'en'}}}))
            sheet = Path('assets/styles/website.css')
            wrapper = '@import url("../../../assets/styles/website.css");\nh1 { color: red; }'
            for path, css in ((source / sheet, 'body { color: blue; }'), (source / 'en' / sheet, wrapper)):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(css)
            for stage, expected in (('public', 'body { color: blue; }\nh1 { color: red; }'), ('ignored', wrapper)):
                if stage == 'ignored':
                    (source / '.bookignore').write_text('/assets/styles/website.css\n')
                book = root / stage / 'book'
                prepare_sources(source, book)
                self.assertEqual(expected, (book / 'en' / sheet).read_text())
                self.assertEqual(wrapper, (source / 'en' / sheet).read_text())

    def test_file_cannot_shadow_a_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'images').write_text('file')
            (source / 'zh-hans/images').mkdir()
            (source / 'zh-hans/images/hero.svg').write_text('image')
            with self.assertRaisesRegex(ValueError, 'file/directory collision'):
                finalize(source, root / 'site', 'zh-hans', 'https://fixture.invalid/')
            self.assertFalse((root / 'site').exists())

    def test_new_language_namespace_cannot_absorb_old_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'en').mkdir()
            (source / 'en/index.html').write_text('English')
            (source / 'zh-hans/en').mkdir()
            (source / 'zh-hans/en/old.html').write_text('Old Chinese page')
            with self.assertRaisesRegex(ValueError, 'already occupied'):
                finalize(source, root / 'site', 'zh-hans', 'https://fixture.invalid/')
            self.assertFalse((root / 'site').exists())

    def test_existing_output_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (root / 'site').mkdir()
            (root / 'site/keep.txt').write_text('keep')
            with self.assertRaisesRegex(ValueError, 'new directory'):
                finalize(source, root / 'site', 'zh-hans', 'https://fixture.invalid/')
            self.assertEqual('keep', (root / 'site/keep.txt').read_text())

    def test_sitemap_must_cover_default_language(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'sitemap.xml').write_text('<urlset/>')
            (source / 'zh-hans/sitemap.xml').write_text('<urlset><url><loc>https://fixture.invalid/zh-hans/</loc></url></urlset>')
            with self.assertRaisesRegex(ValueError, 'does not cover'):
                finalize(source, root / 'site', 'zh-hans', 'https://fixture.invalid/')
            self.assertFalse((root / 'site').exists())

    def test_default_search_index_wins_over_language_chooser(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.source(root)
            (source / 'search_index.json').write_text('{"store": {"wrong": {}}}')
            (source / 'zh-hans/search_index.json').write_text('{"store": {"./": {"title": "Chinese"}}}')
            finalize(source, root / 'site', 'zh-hans', 'https://fixture.invalid/')
            result = json.loads((root / 'site/search_index.json').read_text())
            self.assertEqual({'./': {'title': 'Chinese'}}, result['store'])

    def test_cannot_publish_inside_native_output(self):
        with tempfile.TemporaryDirectory() as directory:
            source = self.source(Path(directory))
            with self.assertRaisesRegex(ValueError, 'contain each other'):
                finalize(source, source / 'site', 'zh-hans', 'https://fixture.invalid/')


if __name__ == '__main__':
    unittest.main()
