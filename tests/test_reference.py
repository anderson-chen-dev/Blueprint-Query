"""手冊範圍、技術名稱、同值語意與長鍵續讀回歸。全部資料由測試自行建立。"""
import json
import sqlite3
import unittest
from collections import Counter
from unittest.mock import patch

from sample import fixture
from test_paging import Simulated
from catalog import BY_TABLE, Spec
from connection import Failure
from guide import reference, SOURCES
from guide_data import TOPICS, DOCUMENTS
from query import View
from relations import COLUMNS, role
from stages import STAGES, STAGE_OF


class ManualReview(unittest.TestCase):
    def test_topics_tables_and_filters(self):
        self.assertEqual(9, len(DOCUMENTS))
        self.assertEqual(562, len(TOPICS))
        self.assertEqual(562, len({(e[0], e[1]) for e in TOPICS}))
        self.assertEqual(Counter(e[2] for e in TOPICS), dict(direct=381, partial=147, step=34))
        self.assertTrue(all(t in BY_TABLE for e in TOPICS for t in e[4]))
        self.assertTrue(all(item in COLUMNS for item in SOURCES))
        self.assertEqual([len(v) for v in STAGES.values()], [56, 359, 39])
        self.assertEqual(set(STAGE_OF) - set(BY_TABLE), {"T881", "T882G"})
        self.assertEqual(len(STAGE_OF),456)
        self.assertEqual([STAGE_OF[t] for t in ("T881", "T882G")], ["modules", "modules"])
        v = View(None)
        for query, required in [('OVX6', ['TVKWZ']), ('KEKK', ['TKA01','TKEB']),
                                ('OB52', ['T001B']),('OKB9', ['TKA3A','TKA3C','TKA3P']),
                                ('營運考量', ['TKEB']), ('co-pa', ['TKEB'])]:
            self.assertTrue(set(required) <= set(v.search(dict(q=query))), query)
        self.assertEqual(role('T001B', 'BUKRS'), 'OPVAR')
        self.assertNotEqual(role('T001B', 'BUKRS'), role('T001', 'BUKRS'))

    def test_name_hit_and_mask_no_source_identifiers(self):
        obj = 'ZLOCAL_DEMO_123'
        entry = ('COEXT', 1, 'partial', '增強範例', ['TRDIR'], [], [obj])
        snap = dict(masked=False,data={'TRDIR':dict(rows=[dict(NAME=obj)], time='test',
                                                   error='',cut=False,changes=None)})
        with patch('guide.TOPICS', [entry]):
            v=View(snap)
            raw = reference(v)
            self.assertIs(raw, reference(v))
            self.assertEqual((raw['compared'], raw['found']), (1,1))
            self.assertEqual(['TRDIR:NAME:0'], raw['entries'][0]['objects'][0]['refs'])
            with patch('guide.object_index',return_value={}) as index:
                for view in (View(dict(snap, masked=True)),View(None)):
                    safe=reference(view)
                    self.assertFalse(safe['visible'])
                    self.assertEqual((safe['compared'],safe['found']),(0,0))
                    self.assertEqual(safe['entries'][0]['objects'],[])
                    self.assertNotIn(obj, str(safe))
                    index.assert_called_with(view, set())


    def test_local_reference_is_optional_and_never_read_when_masked(self):
        self.assertTrue(all(not e[-1] for e in TOPICS))
        obj = 'ZLOCAL_DEMO_235'
        src, n = TOPICS[0][:2]
        snap = dict(masked=False, data={})
        with fixture() as root:
            path = root / "reference_objects.json"
            self.assertEqual(reference(View(snap),path)['compared'],0)
            path.write_text(json.dumps({f'{src}:{n}':[obj]}),encoding='utf8')
            raw = reference(View(snap),path)
            self.assertEqual(raw['compared'],1)
            self.assertEqual(raw['entries'][0]['objects'][0]['name'],obj)
            with patch('guide.local_names',side_effect=AssertionError('不得讀取')):
                safe = reference(View(dict(snap, masked=True)),path)
                self.assertNotIn(obj,str(safe))
                self.assertEqual(safe['compared'],0)
            path.write_text('not valid',encoding='utf8')
            invalid = reference(View(snap),path)
            self.assertEqual(invalid['compared'],0)
            self.assertTrue(invalid['issue'])
            self.assertEqual(len(invalid['entries']),len(TOPICS))


class SimulatedPrimary(Simulated):
    def _batch(self, sql, fields, size):
        # 本機 SQLite 以相同鍵的明列排序代替 ABAP SQL 的 PRIMARY KEY。
        assert len(sql.encode('utf8')) <= 255
        assert sql.endswith('ORDER BY PRIMARY KEY')
        return super()._batch(sql.replace('ORDER BY PRIMARY KEY','ORDER BY AA,BB,CC,DD'),fields,size)


class LongKey(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE TEST(MANDT, AA, BB, CC, DD, PRIMARY KEY(AA,BB,CC,DD))')
        self.rows=[('000','A','B',c,'L'*178+str(i)) for c in ('C','D','E') for i in range(5)]
        self.db.executemany('INSERT INTO TEST VALUES (?,?,?,?,?)',self.rows)
        self.api=SimulatedPrimary(self.db)
        self.spec=Spec('FI','TEST','測試','AA BB CC DD','AA=甲 BB=乙 CC=丙 DD=丁','',primary=True)

    def test_read_overlap_and_next_group(self):
        with patch('connection.BATCH_ROWS',3):
            rows,cut=self.api.read(self.spec)
        self.assertFalse(cut)
        self.assertEqual([tuple(r.values()) for r in rows],[r[1:] for r in self.rows])
        self.assertTrue(any("CC = 'C'" in q for q in self.api.calls))
        self.assertTrue(any("CC > 'C'" in q for q in self.api.calls))

    def test_overlap_not_trusted_when_source_changes(self):
        original=self.api._batch
        def changed(sql,fields,size):
            block,used=original(sql,fields,size)
            if "CC = 'C'" in sql and block:
                block[0]['DD']='changed'
            return block,used
        with patch('connection.BATCH_ROWS',3), patch.object(self.api,'_batch',changed):
            with self.assertRaisesRegex(Failure, '交界'):
                self.api.read(self.spec)
