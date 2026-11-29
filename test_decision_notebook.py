import unittest
from decision_notebook import DecisionNotebook
from mock_llm import note_payload


class NotebookTests(unittest.TestCase):
    def setUp(self):
        self.book=DecisionNotebook({'owned':{},'candidate':{},'unread':{},'accessory':{}},{'owned'})
        self.inspected={'owned','candidate'}

    def record(self,stage,attempt=1,ids=('candidate',)):
        return self.book.record(note_payload(stage,ids),self.inspected,{},attempt)

    def ready(self):
        self.record('plan');self.record('context');self.record('comparison');self.record('self_review')

    def test_complete_opinions_are_ready(self):
        self.ready();self.book.require_ready(1)
        self.assertEqual([n['stage'] for n in self.book.steps],['plan','context','comparison','self_review'])

    def test_unread_evidence_rejected(self):
        self.record('plan');self.record('context')
        with self.assertRaises(ValueError):self.record('comparison',ids=('unread',))

    def test_missing_comparison_cannot_pass(self):
        self.record('plan');self.record('context')
        with self.assertRaises(ValueError):self.record('self_review')

    def test_new_evidence_invalidates_old_self_review(self):
        self.ready();self.book.invalidate_assessment()
        with self.assertRaises(ValueError):self.book.require_ready(1)
        with self.assertRaises(ValueError):self.record('self_review')
        self.record('comparison');self.record('self_review');self.book.require_ready(1)

    def test_accessory_evidence_requires_inspection_and_a_fresh_assessment(self):
        self.ready()
        with self.assertRaises(ValueError):self.record('comparison',ids=('candidate','accessory'))
        self.inspected.add('accessory');self.book.invalidate_assessment()
        with self.assertRaises(ValueError):self.book.require_ready(1)
        with self.assertRaises(ValueError):self.record('self_review',ids=('candidate','accessory'))
        self.record('comparison',ids=('candidate','accessory'))
        self.record('self_review',ids=('candidate','accessory'));self.book.require_ready(1)

    def test_rejection_requires_revision_and_fresh_review(self):
        self.ready()
        with self.assertRaises(ValueError):self.book.require_ready(2)
        with self.assertRaises(ValueError):self.record('self_review',2)
        self.record('revision',2)
        with self.assertRaises(ValueError):self.book.require_ready(2)
        self.record('self_review',2);self.book.require_ready(2)

    def test_new_plan_requires_new_context(self):
        self.ready();self.record('plan');self.book.invalidate_assessment()
        with self.assertRaises(ValueError):self.record('comparison')

    def test_unchecked_comparison_and_early_revision_rejected(self):
        self.record('plan');self.record('context')
        with self.assertRaises(ValueError):self.book.record(note_payload('comparison'),self.inspected,None,1)
        with self.assertRaises(ValueError):self.record('revision')

    def test_extra_fields_and_blank_opinions_rejected(self):
        for values in (dict(note_payload('plan'),api_key='secret'),dict(note_payload('plan'),opinion=' ')):
            with self.assertRaises(ValueError):self.book.record(values,self.inspected,None,1)


if __name__=='__main__':unittest.main()
