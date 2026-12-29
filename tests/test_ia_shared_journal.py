"""Offline RIFT save format regressions with synthetic, private temporary data.

Run python -B -m unittest discover -s tests -p test_ia_shared_journal.py.
Exercise the actual history importer. No saved character, game or Lua runtime
is required. Geometry references have no bearing on personal progress.
"""
import unittest

from rift_taxi.ia import journal
from test_ia_locations import with_points
import test_ia_research as history


def header(count):
    """The two fixed lines emitted when RIFT reuses tables in a save."""
    return 'local ref = {}\nfor k=1,'+str(count)+' do ref[k] = {} end\n'


# A repeated array, a repeated scalar-key marker, and a second array
# defined out of order. These are the three shapes in the field save.
SHARED = (header(3) + 'ref[3][1] = '+history.AREA1+'\nref[3][2] = '+history.AREA2+
          '\nref[1].x = 10\nref[1].z = 20\nref[1].radius = 60\nref[1].y = 5\n'
          'ref[2][1] = {x=10,z=20,radius=60}\n')
SAMPLE = history.CHANGE.replace(
    'marker='+history.AREA2, 'areaChoice=2,areaCount=2,areaEdge=0,areaGround="unknown",'
                            'areas=ref[3],marker=ref[1]')
NEXT = (SAMPLE.replace('at=20', 'at=23').replace('areaChoice=2,areaCount=2', 'areaChoice=1,areaCount=1')
        .replace('ref[3]', 'ref[2]').replace('marker=ref[1]', 'marker={x=10,z=20,radius=60}'))


class SharedJournalTests(unittest.TestCase):
    setUp = history.StudyTests.setUp
    cli = history.StudyTests.cli

    def test_import_preserves_both_areas_and_distinct_later_observations(self):
        """Dropping the shared list loses the nonselected area. A changed
        layout must not mutate a previous change or create another survey.
        """
        payload = SHARED + with_points(SAMPLE, SAMPLE.replace('at=20', 'at=22'), NEXT)
        self.journal.write_bytes(payload.replace('\n', '\r\n').encode("utf-8-sig"))
        result = self.cli("--journal", self.journal, "--stage", 1)
        a, b, c = result["stage"]["points"]
        for row in (a, b):
            self.assertEqual(row["map"]["areas"], [[400, None, 500, 20], [10, 5, 20, 60]])
            self.assertEqual(row["marker"], [10, 5, 20, 60])
            self.assertIsNone(row["unit"])
        self.assertEqual(c["map"]["areas"], [[10, None, 20, 60]])
        self.assertEqual(result["totals"]["journalEvents"], 1)
        self.assertFalse(result["surveys"])
        original = self.db.read_bytes()
        self.cli("--journal", self.journal, "--check")
        self.cli("--journal", self.journal)
        self.assertEqual(self.db.read_bytes(), original)
        # A valid reference graph cannot excuse inconsistent marker data.
        self.journal.write_text(payload.replace('ref[1].x = 10', 'ref[1].x = 17'), encoding='utf8')
        self.cli("--journal", self.journal, error=True)
        self.assertEqual(self.db.read_bytes(), original)

    def test_nested_alias_and_quoted_text_keep_types(self):
        """A table member may be shared separately from the surrounding list."""
        raw = (header(2)+'ref[1][1] = ref[2]\nref[2].x = -2.5e+01\n'
               'RiftTaxiJournal={areas=ref[1],marker=ref[2],name="ref[2].x",ref="data"}')
        self.assertEqual(journal.literal(raw.encode()), {
            'areas': {1: {'x': -25}}, 'marker': {'x': -25}, 'name': 'ref[2].x', 'ref': 'data'})

    def test_only_declared_tables_literal_fields_and_exact_preamble_are_data(self):
        """Invalid references, duplicate keys and executable statements fail closed."""
        root = 'RiftTaxiJournal={marker=ref[1]}'
        base = header(1)+'ref[1].x = 8\n'
        for bad in (
            root, base, header(1)+root, base+root+' call()', base+root+' ref[1].x=1',
            base.replace("1,1 do", "1,2 do")+root, base+'RiftTaxiJournal={a=ref[',
            base.replace('1,1 do', '1,999999999 do')+root,
            base.replace('do ref', 'do something() ref')+root,
            base.replace('ref[k]', 'ref[1]')+root,
            base.replace('local ref', 'global ref')+root,
            base+'RiftTaxiJournal=ref[1]', base+'RiftTaxiJournal={}', base+root.replace('1', '0'),
            base+root.replace('1', '2'), base+root.replace('1', '"1"'),
            base+root.replace('1', '1+0'), base+root.replace('1', '1.0'),
            base+'ref[1].x=9\n'+root, base+'ref[1]["x"]=8\n'+root,
            base+'ref[2].y=8\n'+root, base+'ref[1].z=call()\n'+root,
            base+'ref[1].z=ref[1].x\n'+root, base+'ref[1][k]=10\n'+root,
            base+'ref[1].y=1e999\n'+root, base+'ref[1]=9\n'+root,
            base+'ref[1].z=ref[2]\n'+root,
            header(2)+'ref[1].x=3\nref[2].x=4\n'+root,
            base+'ref[1].z=ref[1]\n'+root,
            header(2)+'ref[1].x=ref[2]\nref[2].y=ref[1]\n'+root,
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                journal.literal(bad.encode())

    def test_aliases_cannot_bypass_document_limits(self):
        """Tiny acyclic graphs must not produce unbounded downstream work."""
        too_deep = header(18)+''.join(f'ref[{i}].x=ref[{i+1}]\n' for i in range(1, 18))
        wide = header(8)+''.join(
            f'ref[{i}][{j}]=ref[{i+1}]\n' for i in range(1, 8) for j in range(1, 10))
        big = header(2)+'ref[1].text="'+('a'*150000)+'"\n'+''.join(
            f'ref[2][{i}]=ref[1]\n' for i in range(1, 20))
        for raw in (too_deep+'ref[18].x=1\nRiftTaxiJournal={ref[1]}',
                    wide+'ref[8].x=1\nRiftTaxiJournal={ref[1]}',
                    big+'RiftTaxiJournal={ref[2]}'):
            with self.assertRaises(ValueError):
                journal.literal(raw.encode())
