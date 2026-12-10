"""CFG counter comparisons must preserve threshold and loop/branch placement."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from portval.async_copy import ENTRY, EXIT, _project, compare_graphs, commit_inputs, counter_graph


class CopyProtocolTest(unittest.TestCase):
    def test_conditional_empty_commit(self):
        graph = _project({1: 'issue', 3: 'commit', 4: 'wait 0'},
                         {ENTRY: (0,), 0: (1, 3), 1: (3,), 3: (4,), 4: (EXIT,)})
        self.assertEqual(commit_inputs(graph), {3: [1]})
        self.assertEqual(counter_graph(graph).successors[ENTRY], (3,))

    def test_loop_wait_on_exit_only(self):
        labels = {0: 'issue', 1: 'commit', 2: 'wait 1'}
        def protocol(edges):
            return counter_graph(_project(labels, {ENTRY: (0,), 0: (1,), **edges}))
        every_iteration = protocol({1: (2,), 2: (0, EXIT)})
        on_exit = protocol({1: (0, 2), 2: (EXIT,)})
        with self.assertRaisesRegex(ValueError, 'CFGs disagree'):
            compare_graphs(every_iteration, on_exit)
        with self.assertRaisesRegex(ValueError, 'CFGs disagree'):
            compare_graphs(on_exit, protocol({1: (2, EXIT), 2: (EXIT,)}))

    def test_threshold_matters(self):
        edges = {ENTRY: (0,), 0: (1,), 1: (EXIT,)}
        with self.assertRaisesRegex(ValueError, 'CFGs disagree'):
            compare_graphs(_project({0: 'commit', 1: 'wait 1'}, edges),
                           _project({0: 'commit', 1: 'wait 0'}, edges))


if __name__ == '__main__':
    unittest.main()
