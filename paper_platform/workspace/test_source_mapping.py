import gzip
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from .source_mapping import source_pages, read_source_pages


class SourceMappingTests(TestCase):
    body = '\\begin{document}\nFirst\n\\newpage\nSecond\n\\end{document}'
    mapping = ('SyncTeX Version:1\nInput:1:/work/manuscript.tex\nInput:2:/cache/package.sty\nContent:\n'
               '{1\n[1,6:0,0:0,0,0\n(1,3:0,0:0,0,0\nx2,5:0,0\n}\n'
               '{2\nx1,3:0,0\nx1,4:0,0\nx1,5,10:0,0\nx1,6:0,0\nx1,999:0,0\n}\nPostamble:\n')

    def test_only_manuscript_content_lines_map_to_first_page(self):
        self.assertEqual(source_pages(self.mapping, self.body), [{'line': 2, 'page': 1}, {'line': 4, 'page': 2}])

    def test_missing_or_unsupported_maps_leave_manual_navigation(self):
        for data in ('', self.mapping.replace('Version:1', 'Version:2'), self.mapping.replace('Postamble:', ''), self.mapping.replace('/work/manuscript.tex', '/other/manuscript.tex')):
            self.assertEqual(source_pages(data, self.body), [])
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(read_source_pages(Path(directory), self.body, 1), [])

    def test_compressed_map_is_bounded_and_corruption_is_optional(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            path = work/'manuscript.synctex.gz'
            path.write_bytes(gzip.compress(self.mapping.encode()))
            self.assertEqual(read_source_pages(work, self.body, 1), source_pages(self.mapping, self.body))
            with patch('workspace.source_mapping.MAP_LIMIT', 30):
                self.assertEqual(read_source_pages(work, self.body, 1), [])
            path.write_bytes(b'invalid gzip')
            self.assertEqual(read_source_pages(work, self.body, 1), [])

    def test_generated_title_prefix_is_removed_from_source_lines(self):
        shifted = self.mapping.replace('1,3:', '1,4:').replace('1,5,10:', '1,6,10:')
        points = source_pages(shifted, self.body, prefix_lines=2)
        self.assertEqual(points, [{'line': 2, 'page': 1}, {'line': 4, 'page': 2}])
