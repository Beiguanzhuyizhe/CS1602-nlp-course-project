from types import SimpleNamespace
from unittest import TestCase

from module_b.table_support import target_number, on_page


class TableTests(TestCase):
    def test_reference_number_is_not_derived_from_tei_index(self):
        bibliography = "[4] Someone. Another paper\n[17] A. Author. Sentence-\nlevel representation of nodes.\n[21] B. Test 2020."
        title="Sentence-level representation of nodes"
        self.assertEqual(target_number("[4, 17, 21]",title,bibliography),17)
        self.assertIsNone(target_number("[4,21]",title,bibliography))
        self.assertIsNone(target_number("[4-21]",title,bibliography))
        self.assertIsNone(target_number("[4,17]",title,bibliography+"\n[4] C. "+title))

    def test_only_rows_in_a_uniquely_bound_table_count(self):
        counter=SimpleNamespace(bbox=(25,60,110,160),extract=lambda: [
            ["Study", "Score"],["Model [5]", "17"],["Other [8, 13]", "2.6"]])
        page=SimpleNamespace(number=3,find_tables=lambda:SimpleNamespace(tables=[counter]),
            get_text=lambda _: [(10,166,120,180,"Table 2: Example [17].")])
        self.assertIsNone(on_page(page,1))
        proof=on_page(page,2)
        self.assertEqual(proof["row_references"],[5,8,13])
        self.assertEqual(proof["page"],4)
        page.find_tables=lambda:SimpleNamespace(tables=[counter,counter])
        self.assertIsNone(on_page(page,2))
