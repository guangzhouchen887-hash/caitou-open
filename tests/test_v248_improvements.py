from pathlib import Path
import re
import unittest

import hosted

ROOT = Path(__file__).resolve().parent.parent


class FiveWeaknessesFixTests(unittest.TestCase):
    def test_gitattributes_marks_generated_files(self):
        txt = (ROOT / '.gitattributes').read_text('utf-8')
        self.assertIn('index.html linguist-generated=true', txt)
        self.assertIn('program/demo_snapshot.json linguist-generated=true', txt)

    def test_pages_workflow_exists(self):
        yml = (ROOT / '.github/workflows/pages.yml').read_text('utf-8')
        self.assertIn('upload-pages-artifact', yml)
        self.assertIn('deploy-pages', yml)
        self.assertIn('index.html', yml)

    def test_modular_assets_in_dockerignore_and_rendered_pages(self):
        dockerignore = (ROOT / '.dockerignore').read_text('utf-8').splitlines()
        self.assertIn('!program/styles.css', dockerignore)
        self.assertIn('!program/glossary.js', dockerignore)
        self.assertIn('!program/verdict_cards.js', dockerignore)
        for page in (hosted.render_page(), (ROOT / 'index.html').read_text('utf-8')):
            for placeholder in ('__STYLES_CSS__', '__GLOSSARY_JS__', '__VERDICT_CARDS_JS__', '__BRIEF_JS__', '__POOL_JS__', '__QUERY_JS__', '__TRADE_CREDIT_JS__'):
                self.assertNotIn(placeholder, page, placeholder)
            for marker in ('id="viewModeToggle"', 'compactExpandBar', 'view-compact', 'expert-only', 'attachGlossaryTips', 'GLOSSARY_TERMS', 'renderVerdictCard', 'button.term-tip', 'row-open-btn', '查看财报'):
                self.assertIn(marker, page, marker)
            self.assertNotIn("blocks.source.classList.add('expert-only')", page)
            # Regression guard: `const code` must be declared before referencing `code` in load()
            load_start = page.index('async function load({quiet=false}={})')
            load_body = page[load_start:load_start + 2500]
            self.assertLess(load_body.index('const code='), load_body.index("get('historyFocus').hidden"))
        self.assertIn('const OFFLINE_DEMO=true;', (ROOT / 'index.html').read_text('utf-8'))
        self.assertTrue((ROOT / '.github/ISSUE_TEMPLATE/roe-catalog.yml').is_file())
        self.assertTrue((ROOT / '.github/ISSUE_TEMPLATE/bug-report.yml').is_file())

    def test_zero_xss_across_new_and_updated_frontend_files(self):
        bad = re.compile(r'\b(innerHTML|outerHTML|document\.write|insertAdjacentHTML|eval\s*\(|new\s+Function)\b')
        for rel in ('program/simple.html', 'program/glossary.js', 'program/verdict_cards.js', 'program/styles.css', 'program/data_provider.py', 'scripts/fetch_roe_candidates.py'):
            self.assertIsNone(bad.search((ROOT / rel).read_text('utf-8')), rel)
