import unittest

from text2sql_context.evaluation import score_selection


class ScoreSelectionTests(unittest.TestCase):
    # Check evaluation metrics with tiny sets whose correct scores are obvious.

    def test_perfect_selection_scores_one(self) -> None:
        expected = frozenset({"customers.region", "order_items.quantity"})

        score = score_selection(expected, expected)

        self.assertEqual(score.precision, 1.0)
        self.assertEqual(score.recall, 1.0)
        self.assertEqual(score.f1, 1.0)

    def test_extra_and_missing_choices_affect_precision_and_recall(self) -> None:
        score = score_selection(
            frozenset({"customers.region", "order_items.quantity"}),
            frozenset({"customers.region", "orders.status"}),
        )

        self.assertEqual(score.precision, 0.5)
        self.assertEqual(score.recall, 0.5)
        self.assertEqual(score.f1, 0.5)

    def test_empty_prediction_for_nonempty_expected_set_scores_zero(self) -> None:
        score = score_selection(frozenset({"orders.status"}), frozenset())

        self.assertEqual(score.precision, 0.0)
        self.assertEqual(score.recall, 0.0)
        self.assertEqual(score.f1, 0.0)


if __name__ == "__main__":
    unittest.main()
