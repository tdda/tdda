import json
import os
import re
import shutil
import tempfile
from types import SimpleNamespace

import pandas as pd

from tdda.referencetest import ReferenceTestCase, tag

from tdda.constraints import discover, verify, detect
from tdda.constraints.base import DatasetConstraints, STAMP_METADATA_KEYS
from tdda.constraints.console import main_with_argv
from tdda.constraints.df.constraints import DFVerification
from tdda.pd.utils import find_safe_null_rep
from tdda.utils import constraints_testdata_path as tdpath, rprint, swap_ext

TESTDATA_DIR = os.path.join(os.path.dirname(__file__), 'testdata')
TMPDIR = tempfile.gettempdir()

TDDA_MD_IGNORES = [
    r"""^\s*"?local_time"?: ["'].*['"],?$""",
    r"""^\s*"?utc_time"?: ['"].*['"],?$""",
    r"""^\s*"?creator"?: ['"]?TDDA .*['"]?,?$""",
    r"""^\s*"?source"?: ['"]?/.*/testdata/small7x5.parquet['"]?,?$""",
    r"""^\s*"?host"?: ['"]?.*['"]?,?$""",
    r"""^\s*"?user"?: ['"]?.*['"]?,?$""",
]


def testdata(filename):
    return os.path.join(TESTDATA_DIR, filename)


testdata.__test__ = False


def reportpath(path):
    return tdpath(os.path.join('reports', path))


def tmppath(path):
    return tdpath(os.path.join(TMPDIR, path))


class TestCommonConstraints(ReferenceTestCase):
    def testSimpleAllCorrectVerificationFromParquetFile(self):
        # Parquet file, right types all good
        report = verify(
            tdpath('ddd.parquet'), tdpath('ddd.tdda'), verbose=False
        )
        self.assertStringCorrect(
            str(report), reportpath('ddd10-all-correct.txt')
        )

        # Also test ascii vesion
        self.assertStringCorrect(
            report.to_string(ascii=True),
            reportpath('ddd10-all-correct-ascii.txt'),
        )

    def testSimpleNotCorrectVerificationFromFile(self):
        # Also parquet; here the constraints are too tight
        # from 4-row dataset
        report = verify(
            tdpath('ddd.parquet'), tdpath('ddd4.tdda'), verbose=False
        )
        self.assertStringCorrect(
            str(report), reportpath('ddd10-not-all-correct.txt')
        )
        self.assertStringCorrect(
            report.to_string(ascii=True),
            reportpath('ddd10-not-all-correct-ascii.txt'),
        )

    def testSimpleAllNotCorrectVerificationFromCSVFile(self):
        # CSV file. Elevens is read as integers with no metadata
        report = verify(
            tdpath('ddd.csv'), tdpath('ddd.tdda'), backend='o', verbose=False
        )
        self.assertStringCorrect(
            str(report), reportpath('ddd10-elevens-wrong-type.txt')
        )

    def testSimpleAllCorrectVerificationFromCSVFile(self):
        # CSV file with full pandas tddaserial metadata.
        report = verify(
            tdpath('ddd.csv'),
            tdpath('ddd.tdda'),
            md_path=tdpath('ddd-pandas.serial'),
            backend='o',
            verbose=False,
        )
        self.assertStringCorrect(
            str(report), reportpath('ddd10-all-correct.txt')
        )

        # CSV file with only the elevens field dtype.
        # So dates fail
        report = verify(
            tdpath('ddd.csv'),
            tdpath('ddd.tdda'),
            md_path=tdpath('ddd-pandas-minimal.serial'),
            backend='o',
            verbose=False,
        )
        self.assertStringCorrect(
            str(report), reportpath('ddd10-all-correct.txt')
        )

        report = verify(
            tdpath('ddd.csv'),
            tdpath('ddd.tdda'),
            md_path=tdpath('ddd.serial'),
            verbose=False,
        )
        self.assertStringCorrect(
            str(report), reportpath('ddd10-all-correct.txt')
        )

        # CSV file with only the elevens field dtype.
        # and no format or writer
        report = verify(
            tdpath('ddd.csv'),
            tdpath('ddd.tdda'),
            md_path=tdpath('ddd-pandas-really-minimal.serial'),
            backend='o',
            verbose=False,
        )

        # Doesn't work if you specify evennulls and oddnulls as object.
        # Even though they are from pandas.
        # And calc_all_non_nulls_boolean fails with odd error
        # And it doesn't like dates fields in dtype...which is OK
        # I suppose.


class TestConstraintsWrite(ReferenceTestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        df = pd.DataFrame({'a': [1, 2, 3], 'b': ['x', 'y', 'z']})
        self.c = discover(df, verbose=False)

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.tmp_dir, name)

    def metadata(self, path):
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('creation_metadata')

    def testWriteSetsMetadata(self):
        p = self.path('c.tdda')
        out = self.c.write(p)
        md = self.metadata(p)
        with open(p, encoding='utf-8') as f:
            self.assertEqual(f.read(), out)
        for k in STAMP_METADATA_KEYS:
            self.assertIn(k, md)
        self.assertEqual(md['tddafile'], p)
        self.assertEqual(self.c.tddafile, p)
        self.assertEqual(md['n_records'], 3)
        # Not discovered from a file, so no source; write adds none.
        self.assertNotIn('source', md)
        self.assertNotIn('dataset', md)
        self.assertNotIn('history', md)

    def testWriteOverrides(self):
        p = self.path('c.tdda')
        self.c.write(p, source='data.csv', n_records=99, creator='me')
        md = self.metadata(p)
        self.assertEqual(md['source'], 'data.csv')
        self.assertEqual(md['n_records'], 99)
        self.assertEqual(md['creator'], 'me')
        self.assertEqual(self.c.n_records, 99)
        with self.assertRaises(ValueError):
            self.c.write(p, n_recs=1)

    def testWriteNoMetadata(self):
        p = self.path('c.tdda')
        self.c.write(p, no_metadata=True)
        self.assertIsNone(self.metadata(p))
        self.assertEqual(self.c.n_records, 3)  # object unchanged

    def testWriteNoUpdate(self):
        p = self.path('c.tdda')
        local_time = self.c.local_time
        self.c.write(p, update_metadata=False)
        md = self.metadata(p)
        self.assertEqual(md['local_time'], local_time)
        self.assertEqual(md['tddafile'], p)  # recorded in output only
        self.assertIsNone(self.c.tddafile)

    def testToJsonDefaultUnchanged(self):
        before = dict(self.c.get_metadata())
        d = json.loads(self.c.to_json(tddafile='x.tdda'))
        self.assertEqual(d['creation_metadata']['tddafile'], 'x.tdda')
        self.assertEqual(self.c.get_metadata(), before)

    def testHistory(self):
        p1, p2, p3 = (self.path(f'c{i}.tdda') for i in (1, 2, 3))
        self.c.write(p1)
        self.assertNotIn('history', self.metadata(p1))

        DatasetConstraints(loadpath=p1).write(p2, creator='other')
        history = self.metadata(p2)['history']
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]['tddafile'], p1)
        self.assertEqual(history[0]['creator'], self.c.creator)
        allowed = set(STAMP_METADATA_KEYS) | {'tddafile'}
        self.assertLessEqual(set(history[0]), allowed)

        DatasetConstraints(loadpath=p2).write(p3)
        history = self.metadata(p3)['history']
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]['tddafile'], p1)
        self.assertEqual(history[1]['tddafile'], p2)
        self.assertEqual(history[1]['creator'], 'other')
        self.assertEqual(self.metadata(p3)['n_records'], 3)

    def testClearMetadata(self):
        p1, p2, p3 = (self.path(f'c{i}.tdda') for i in (1, 2, 3))
        self.c.write(p1)
        c = DatasetConstraints(loadpath=p1)
        c.write(p2)
        self.assertIn('history', self.metadata(p2))
        c.clear_metadata()
        self.assertIsNone(c.n_records)
        self.assertEqual(c.history, [])
        c.write(p3)
        md = self.metadata(p3)
        self.assertNotIn('history', md)
        self.assertNotIn('n_records', md)
        self.assertEqual(md['tddafile'], p3)



class TestDetectReportFormats(ReferenceTestCase):
    """Detection reports (HTML, text, Markdown) for a small dataset.

    Two constraint kinds (max_nulls, no_duplicates) are unused, so the
    HTML summary should omit their columns; score has no failures.
    """

    def testDetectReports(self):
        df = pd.DataFrame(
            {
                'user_id': [1, 2, 3, 4, 5, 6],
                'age': [25, 34, 95, 41, 17, 60],
                'email': [
                    'a@b.com',
                    'c@d.org',
                    'invalid-email',
                    'e@f.net',
                    'g@h.io',
                    'i@j.co',
                ],
                'plan': ['basic', 'premium', 'gold', 'basic', 'current',
                         'premium'],
                'score': [78.3, 95.2, 50.0, 61.5, 88.0, 70.1],
            }
        )
        cdict = {
            'fields': {
                'user_id': {'type': 'int', 'min': 1, 'sign': 'positive'},
                'age': {'type': 'int', 'min': 18, 'max': 80},
                'email': {'type': 'string', 'rex': [r'^[^@]+@[^@]+\.[^@]+$']},
                'plan': {
                    'type': 'string',
                    'allowed_values': ['basic', 'current', 'premium'],
                },
                'score': {'type': 'real', 'min': 0, 'max': 100},
            }
        }
        tmp_dir = tempfile.mkdtemp()
        try:
            outpath = os.path.join(tmp_dir, 'detect-report.csv')
            detect(
                df,
                cdict,
                outpath=outpath,
                report_formats=['html', 'txt', 'md'],
                key=['user_id'],
                verbose=False,
            )
            for fmt in ('html', 'txt', 'md'):
                self.assertFileCorrect(
                    swap_ext(outpath, fmt),
                    reportpath(f'detect-report.{fmt}'),
                )
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


class TestHTMLReportEscaping(ReferenceTestCase):
    """Field names (and constraint values) must be escaped in HTML reports.

    See https://github.com/tdda/tdda/issues/52
    """

    EVIL = '<img src=x onerror=document.body.dataset.pwned=1>'
    ESCAPED = '&lt;img src=x onerror=document.body.dataset.pwned=1&gt;'

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.tmp_dir, name)

    def write_csv(self, name, lines):
        with open(self.path(name), 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
        return self.path(name)

    def cli(self, *args):
        """Run the tdda CLI in-process; return exit code (0 if no exit)."""
        try:
            main_with_argv(['tdda'] + list(args), verbose=False)
        except SystemExit as e:
            return e.code or 0
        return 0

    def read(self, name):
        with open(self.path(name), encoding='utf-8') as f:
            return f.read()

    def assertEscaped(self, html):
        self.assertNotIn(self.EVIL, html)
        self.assertIn(self.ESCAPED, html)

    def detect_html(self, df, cdict):
        outpath = self.path('out.csv')
        detect(
            df,
            cdict,
            outpath=outpath,
            report_formats=['html'],
            verbose=False,
        )
        return self.read('out.html')

    def testCLIDiscoverThenDetectEscapesFieldName(self):
        # The steps from the bug report, via the CLI.
        ref = self.write_csv(
            'reference.csv', [self.EVIL + ',amount', 'a,10', 'b,20']
        )
        batch = self.write_csv(
            'batch.csv', [self.EVIL + ',amount', 'a,10', 'b,99999']
        )
        tdda = self.path('ref.tdda')
        self.cli('discover', ref, tdda)
        self.cli(
            'detect', batch, tdda, self.path('failures.csv'),
            '-r', 'html', '-o', self.path('report'),
        )
        self.assertEscaped(self.read('report.html'))

    def testCLIDetectFromConstraintsFileOnly(self):
        # Field name only in the .tdda file; absent from the data.
        batch = self.write_csv('batch.csv', ['amount', '10', '99999'])
        tdda = self.path('evil.tdda')
        cdict = {
            'fields': {
                'amount': {'type': 'int', 'min': 0, 'max': 100},
                self.EVIL: {'type': 'int', 'min': 0, 'max': 10},
            }
        }
        with open(tdda, 'w', encoding='utf-8') as f:
            json.dump(cdict, f)
        self.cli(
            'detect', batch, tdda, self.path('failures.csv'),
            '-r', 'html', '-o', self.path('report'),
        )
        self.assertEscaped(self.read('report.html'))

    def testDetectFieldWithFailures(self):
        df = pd.DataFrame({'ok': [1, 2, 3], self.EVIL: [1, 2, 99]})
        cdict = {
            'fields': {
                'ok': {'type': 'int', 'min': 0, 'max': 10},
                self.EVIL: {'type': 'int', 'min': 0, 'max': 10},
            }
        }
        self.assertEscaped(self.detect_html(df, cdict))

    def testDetectFieldWithoutFailures(self):
        # The other htmlrow branch: the odd field passes, another fails.
        df = pd.DataFrame({'ok': [1, 2, 99], self.EVIL: [1, 2, 3]})
        cdict = {
            'fields': {
                'ok': {'type': 'int', 'min': 0, 'max': 10},
                self.EVIL: {'type': 'int', 'min': 0, 'max': 10},
            }
        }
        self.assertEscaped(self.detect_html(df, cdict))

    def testDiscoverHTMLReportEscapesFieldName(self):
        # Reported as already correct; guard against regression.
        df = pd.DataFrame({self.EVIL: [1, 2, 3]})
        constraints = discover(df, verbose=False)
        path = self.path('discover.html')
        constraints.to_html_report(path)
        self.assertEscaped(self.read('discover.html'))

    def testDetectHTMLEscapesConstraintValues(self):
        # Values from a .tdda file also reach the report.
        df = pd.DataFrame({'plan': ['basic', 'gold']})
        cdict = {
            'fields': {
                'plan': {
                    'type': 'string',
                    'allowed_values': ['basic', self.EVIL],
                    'rex': [self.EVIL],
                },
            }
        }
        self.assertEscaped(self.detect_html(df, cdict))


class TestMarkdownEscaping(ReferenceTestCase):
    """Markdown reports must escape field names and values.

    See https://github.com/tdda/tdda/issues/53
    """

    EVIL = '<img src=x onerror=document.body.dataset.pwned=1>'

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def detect_md(self, df, cdict):
        outpath = os.path.join(self.tmp_dir, 'out.csv')
        detect(
            df,
            cdict,
            outpath=outpath,
            report_formats=['md'],
            verbose=False,
        )
        with open(swap_ext(outpath, 'md'), encoding='utf-8') as f:
            return f.read()

    def discover_md(self, cdict):
        path = os.path.join(self.tmp_dir, 'c.tdda')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(cdict, f)
        return DatasetConstraints(loadpath=path).to_markdown_report()

    def testDetectHeadingEscapesFieldName(self):
        df = pd.DataFrame({'ok': [1, 2, 3], self.EVIL: [1, 2, 99]})
        cdict = {
            'fields': {
                'ok': {'type': 'int', 'min': 0, 'max': 10},
                self.EVIL: {'type': 'int', 'min': 0, 'max': 10},
            }
        }
        md = self.detect_md(df, cdict)
        self.assertNotIn('Field: ' + self.EVIL, md)
        self.assertIn('### Field: \\' + self.EVIL, md)

    def testDetectHeadingCannotBeSplitByNewline(self):
        name = 'a\n# Injected heading'
        df = pd.DataFrame({name: [1, 2, 99]})
        cdict = {'fields': {name: {'type': 'int', 'min': 0, 'max': 10}}}
        md = self.detect_md(df, cdict)
        self.assertNotIn('\n# Injected heading', md)

    def testDetectCodeSpanSurvivesBackticks(self):
        value = '`x` ' + self.EVIL
        df = pd.DataFrame({'plan': ['basic', value]})
        cdict = {
            'fields': {
                'plan': {'type': 'string', 'allowed_values': ['basic']},
            }
        }
        md = self.detect_md(df, cdict)
        self.assertIn('      * ``"' + value + '"``\n', md)

    def testDetectOrdinaryNamesUnchanged(self):
        df = pd.DataFrame({'user_id': [1, 2, 99]})
        cdict = {'fields': {'user_id': {'type': 'int', 'max': 10}}}
        md = self.detect_md(df, cdict)
        self.assertIn('### Field: user_id\n', md)

    def testDiscoverTableEscapesPipes(self):
        md = self.discover_md(
            {
                'fields': {
                    'plan': {'type': 'string', 'rex': ['^(basic|gold)$']},
                    'a|b': {'type': 'int', 'min': 1, 'max': 5},
                }
            }
        )
        lines = [ln for ln in md.splitlines() if ln.startswith('|')]
        self.assertTrue(lines)
        self.assertIn('^(basic\\|gold)$', md)
        self.assertIn('a\\|b', md)
        counts = {len(re.findall(r'(?<!\\)\|', ln)) for ln in lines}
        self.assertEqual(len(counts), 1)

    def testDiscoverTableKeepsAlignment(self):
        md = self.discover_md(
            {
                'fields': {
                    'plan': {'type': 'string', 'rex': ['^(basic|gold)$']},
                    'a|b': {'type': 'int', 'min': 1, 'max': 5},
                }
            }
        )
        lines = [ln for ln in md.splitlines() if ln.startswith('|')]
        self.assertEqual(len({len(ln) for ln in lines}), 1)

    def testDiscoverTableEscapesMarkup(self):
        md = self.discover_md(
            {'fields': {'<b>x</b>': {'type': 'int', 'min': 1, 'max': 5}}}
        )
        self.assertNotIn('<b>', md)
        self.assertIn('&lt;b>', md)

    def testMdCodeHelper(self):
        from tdda.utils import md_code

        self.assertEqual(md_code('abc'), '`abc`')
        self.assertEqual(md_code('a`b'), '``a`b``')
        self.assertEqual(md_code('`a'), '`` `a ``')
        self.assertEqual(md_code('a``b`'), '``` a``b` ```')
        self.assertEqual(md_code('x\n# y'), '`x # y`')
        self.assertEqual(md_code('x\n    y'), '`x\n    y`')

    def testMdTextHelper(self):
        from tdda.utils import md_text

        self.assertEqual(md_text('user_id'), 'user_id')
        self.assertEqual(md_text('R&D'), 'R&D')
        self.assertEqual(md_text('a b-c.d'), 'a b-c.d')
        self.assertEqual(md_text('<b>'), '\\<b>')
        self.assertEqual(md_text('*a*'), '\\*a\\*')
        self.assertEqual(md_text('[x](y)'), '\\[x\\](y)')
        self.assertEqual(md_text('a`b'), 'a\\`b')
        self.assertEqual(md_text('&lt;'), '\\&lt;')
        self.assertEqual(md_text('a\n# b'), 'a # b')
        self.assertEqual(md_text('_a_'), '\\_a\\_')


class TestOddFieldNames(ReferenceTestCase):
    """Field names that are not valid Python identifiers.

    See https://github.com/tdda/tdda/issues/54
    """

    NAMES = ['<img src=x onerror=alert(1)>', 'has space', 'a-b', 'x.y']

    def testDetectReportsFieldWithFailures(self):
        for name in self.NAMES:
            df = pd.DataFrame({'ok': [1, 2, 3], name: [1, 2, 99]})
            cdict = {
                'fields': {
                    'ok': {'type': 'int', 'min': 0, 'max': 10},
                    name: {'type': 'int', 'min': 0, 'max': 10},
                }
            }
            tmp_dir = tempfile.mkdtemp()
            try:
                result = detect(
                    df,
                    cdict,
                    outpath=os.path.join(tmp_dir, 'out.csv'),
                    report_formats=['html', 'md', 'txt'],
                    verbose=False,
                )
                self.assertEqual(result.fields[name].failures, 1)
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)

    def testGetFailureValuesWithoutIndicators(self):
        # Fallback path, used when no indicators/source are retained.
        for name in self.NAMES:
            ver = object.__new__(DFVerification)
            ver.detect_passes = False
            ver.bad_val = True
            df = pd.DataFrame({'id': [1, 2, 3], name: [1, 2, 99]})
            ind = ver.indicator_field_name(name, 'max')
            df[ind] = [False, False, True]
            ver.detection = SimpleNamespace(
                indicators=None, source=None, obj=df
            )
            vals = list(ver.get_failure_values(name, 'max', ['id']))
            self.assertEqual(vals, [(3, 99)])

    def testFindSafeNullRepOddColumnNames(self):
        for name in self.NAMES:
            df = pd.DataFrame({name: ['a', 'b', None], 'n': [1, 2, 3]})
            self.assertEqual(find_safe_null_rep(df), '')
            df[name + '2'] = ['', '', 'x']
            self.assertEqual(find_safe_null_rep(df), 'NULL')


class TestDiscoverReports(ReferenceTestCase):
    norm_paths = True

    @classmethod
    def setUpClass(cls):
        small7x5path = testdata('small7x5.parquet')
        cls.constraints = c = discover(
            small7x5path, inc_rex=True, verbose=False
        )
        cls.constraints_json = c.to_json()

    def testDiscoverJSON(self):
        self.assertJSONCorrect(
            self.constraints_json,
            tdpath('small7x5.tdda'),
            remove_keys={'creation_metadata'},
        )

    def testDiscoverYAML(self):
        name = 'small7x5-constraints.yaml'
        path = tmppath(name)
        self.constraints.to_yaml_report(path)
        self.assertFileCorrect(
            path, reportpath(name), ignore_patterns=TDDA_MD_IGNORES
        )

    def testDiscoverTOML(self):
        name = 'small7x5-constraints.toml'
        path = tmppath(name)
        self.constraints.to_yaml_report(path)
        self.assertFileCorrect(
            path, reportpath(name), ignore_patterns=TDDA_MD_IGNORES
        )

    def testDiscoverTextTable(self):
        name = 'small7x5-constraints.txt'
        path = tmppath(name)
        self.constraints.to_text_report(path)
        self.assertFileCorrect(path, reportpath(name))

    def testMarkdownTable(self):
        name = 'small7x5-constraints.md'
        path = tmppath(name)
        self.constraints.to_markdown_report(path)
        self.assertFileCorrect(path, reportpath(name))

    def testMultiMarkdownTable(self):
        name = 'small7x5-constraints-mmd.md'
        path = tmppath(name)
        self.constraints.to_markdown_report(path, flavour='mmd')
        self.assertFileCorrect(path, reportpath(name))

    def testDiscoverHTMLTable(self):
        name = 'small7x5-constraints.html'
        path = tmppath(name)
        self.constraints.to_html_report(path)
        self.assertFileCorrect(path, reportpath(name))


class TestVerificationReports(ReferenceTestCase):
    @classmethod
    def setUpClass(cls):
        small7x5path = testdata('small7x5.parquet')
        bads_path = testdata('small7x5bad.parquet')
        constraints_path = testdata('small7x5.tdda')
        cls.verification = verify(
            small7x5path, constraints_path, verbose=False
        )
        cls.bad_verification = verify(
            bads_path, constraints_path, verbose=False
        )

    def testVerifyGood(self):
        name = 'small7x5-verification_good.txt'
        path = tmppath(name)
        self.assertStringCorrect(
            self.verification.to_string(), reportpath(name)
        )

    def testVerifyBads(self):
        name = 'small7x5-verification_bad.txt'
        path = tmppath(name)
        self.assertStringCorrect(
            self.bad_verification.to_string(), reportpath(name)
        )


class TestDetectionReports(ReferenceTestCase):
    @classmethod
    def setUpClass(cls):
        constraints_path = testdata('small7x5.tdda')

        cls.formats = ['html', 'md', 'txt', 'json', 'yaml', 'toml']

        # TRAINING DATA: NO FAILURES; DETECTION TABLE GENERATED

        train_path = testdata('small7x5.parquet')  # no failures
        cls.actual_train_detect_full_path = tmppath('small7x5-full.parquet')
        cls.actual_train_detect_bads_path = tmppath('small7x5-bads.parquet')

        cls.train_bads_detection = detect(
            train_path,
            constraints_path,
            cls.actual_train_detect_bads_path,
            # write_all_records = False,  # default
            # interleave = True,          # default
            report_formats=cls.formats,
            verbose=False,
        )

        cls.train_full_detection = detect(
            train_path,
            constraints_path,
            cls.actual_train_detect_full_path,
            write_all_records=True,
            interleave=False,
            report_formats=cls.formats,
            verbose=False,
        )

        # VALIDATION DATA: SOME FAILURES: DETECTION TABLE GENERATED

        validation_path = testdata('small7x5bad.parquet')  # some failures

        detect_full = 'small7x5bad-full.parquet'
        detect_bads = 'small7x5bad-bads.parquet'
        cls.ref_validation_detect_full_path = testdata(detect_full)
        cls.ref_validation_detect_bads_path = testdata(detect_bads)
        cls.actual_validation_detect_full_path = tmppath(detect_full)
        cls.actual_validation_detect_bads_path = tmppath(detect_bads)

        cls.validation_bads_detection = detect(
            validation_path,
            constraints_path,
            cls.actual_validation_detect_bads_path,
            # write_all_records = False,  # default
            # interleave = True,          # default
            report_formats=cls.formats,
            verbose=False,
        )

        cls.validation_full_detection = detect(
            validation_path,
            constraints_path,
            cls.actual_validation_detect_full_path,
            write_all_records=True,
            interleave=False,
            report_formats=cls.formats,
            verbose=False,
        )

    def testDetectionTrainBads(self):
        paths = [
            swap_ext(self.actual_train_detect_bads_path, fmt)
            for fmt in self.formats
        ]
        for path in paths:
            if os.path.exists(path):
                os.unlink(path)

        # No failures
        self.assertEqual(self.train_bads_detection.failures, 0)

        # So no detection table
        self.assertFalse(os.path.exists(self.actual_train_detect_bads_path))

        # And no reports
        for path in paths:
            self.assertFalse(os.path.exists(path))

    def testDetectionTrainFull(self):
        paths = [
            swap_ext(self.actual_train_detect_full_path, fmt)
            for fmt in self.formats
        ]
        for path in paths:
            if os.path.exists(path):
                os.unlink(path)
        # No failures
        self.assertEqual(self.train_full_detection.failures, 0)

        # So no detection table
        self.assertFalse(os.path.exists(self.actual_train_detect_full_path))

        # And no reports
        for path in paths:
            self.assertFalse(os.path.exists(path))

    def testDetectionValidationBads(self):
        # No failures
        self.assertEqual(self.validation_bads_detection.failures, 4)

        # So no detection table
        self.assertTrue(
            os.path.exists(self.actual_validation_detect_bads_path)
        )

        # And no reports
        for fmt in self.formats:
            path = swap_ext(self.actual_validation_detect_bads_path, fmt)
            self.assertTrue(os.path.exists(path))

    def testDetectionValidationFull(self):
        # No failures
        self.assertEqual(self.validation_full_detection.failures, 4)

        # So no detection table
        self.assertTrue(
            os.path.exists(self.actual_validation_detect_full_path)
        )

        # And no reports
        for fmt in self.formats:
            path = swap_ext(self.actual_validation_detect_full_path, fmt)
            self.assertTrue(os.path.exists(path))


if __name__ == '__main__':
    ReferenceTestCase.main(testtdda=1)
