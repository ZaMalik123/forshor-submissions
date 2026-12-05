"""Routing reads the comment-stripped source, as the source gate does: a comment (or a block comment's line) that begins
`namespace ...` is not a declaration, and a declaration with a block comment before it on its line still is one."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import policy_verifier as pv  # noqa: E402
from policy_source import declared_boards, is_tree_source, validate  # noqa: E402

HEAD = "import ForShor.ShorVerification.Framework.Policy\n"
PP = HEAD + "namespace PolicySubmission\ndef points := #[1, 2, 3]\nend PolicySubmission\n"
PTP = PP.replace("PolicySubmission", "PTPPolicySubmission")
TREE = (HEAD + "namespace TreePolicySubmission\ndef policy : ShorTreeSubmission := Shor.ShorTreeSubmission.leaf\n"
        "end TreePolicySubmission\n")


def block(line):
    return f"/-\n{line}\n-/\n"


class CommentsAreNotDeclarations(unittest.TestCase):
    def test_a_block_comment_line_does_not_open_a_namespace(self):
        for line, other in (("namespace TreePolicySubmission", PP), ("namespace PTPPolicySubmission", PP),
                            ("namespace PolicySubmission", PTP), ("namespace PolicySubmission", TREE)):
            source = block(line) + other
            validate(source)                                    # the gate has always read these as the plain file
            self.assertEqual(declared_boards(source), declared_boards(other), line)
            self.assertEqual(pv.is_tree_file(source), pv.is_tree_file(other), line)
            self.assertEqual(pv.is_tree_file(source), is_tree_source(source), line)
            self.assertTrue(pv.is_policy_file(source))
        self.assertFalse(pv.is_tree_file(block("namespace TreePolicySubmission") + PP))

    def test_a_line_comment_and_a_nested_block_comment_do_not_either(self):
        for text in ("-- namespace TreePolicySubmission\n", "/- a /-\nnamespace TreePolicySubmission\n-/ -/\n"):
            self.assertFalse(pv.is_tree_file(text + PP), text)
            self.assertEqual(declared_boards(text + PP), {"PolicySubmission"})
        self.assertFalse(pv.is_policy_file("-- namespace PolicySubmission\n" + OLD_TABLE))

    def test_a_declaration_with_a_comment_before_it_on_its_line_is_one(self):
        # Lean reads `/- x -/ namespace TreePolicySubmission` as the declaration, the gate does too; routing must agree
        tree = TREE.replace("namespace TreePolicySubmission", "/- x -/ namespace TreePolicySubmission")
        validate(tree)
        self.assertTrue(is_tree_source(tree))
        self.assertTrue(pv.is_tree_file(tree))
        self.assertTrue(pv.is_policy_file(tree))
        self.assertTrue(pv.is_policy_file(PTP.replace("namespace PTP", "/- x -/ namespace PTP")))

    def test_the_plain_files_route_as_before(self):
        self.assertEqual((declared_boards(PP), declared_boards(PTP), declared_boards(TREE)),
                         ({"PolicySubmission"}, {"PTPPolicySubmission"}, {"TreePolicySubmission"}))
        self.assertEqual((pv.is_tree_file(PP), pv.is_tree_file(PTP), pv.is_tree_file(TREE)), (False, False, True))
        self.assertFalse(pv.is_policy_file(OLD_TABLE))


OLD_TABLE = ("import TableGeneration.Policy\nnamespace TableGeneration.Submission.Policy\ndef implementation := 1\n"
             "end TableGeneration.Submission.Policy\n")

if __name__ == "__main__":
    unittest.main()
