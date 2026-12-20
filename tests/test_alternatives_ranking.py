
import unittest
from datetime import datetime, timedelta, timezone

from backend.alternatives import evaluate_alternatives


class TestAlternativeRanking(unittest.TestCase):
    def setUp(self):
        self.arrival = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    def candidate(self, number, departure_minutes, delay=0):
        departure = self.arrival + timedelta(minutes=departure_minutes)
        return {
            "train_number": str(number),
            "name": f"Train {number}",
            "scheduled_departure": departure.isoformat(),
            "delay_minutes": delay,
        }

    def evaluate(self, candidates, transfer=15, uncertainty=5):
        return evaluate_alternatives(
            estimated_arrival=self.arrival,
            transfer_minutes=transfer,
            uncertainty_minutes=uncertainty,
            candidates=candidates,
        )

    def test_safe_candidate_ranks_above_earlier_but_at_risk_candidate(self):
        result = self.evaluate([
            self.candidate("100", 18),
            self.candidate("200", 45),
        ])
        rows = result["alternatives"]
        self.assertEqual(rows[0]["train_number"], "200")
        self.assertEqual(rows[0]["status"], "safe")
        self.assertEqual(rows[1]["status"], "at_risk")

    def test_larger_worst_case_buffer_wins_within_same_status(self):
        result = self.evaluate([
            self.candidate("101", 50),
            self.candidate("102", 80),
        ])
        rows = result["alternatives"]
        self.assertEqual(rows[0]["train_number"], "102")
        self.assertGreater(
            rows[0]["worst_case_buffer"],
            rows[1]["worst_case_buffer"],
        )

    def test_recommendation_labels_and_feasible_count_are_preserved(self):
        result = self.evaluate([
            self.candidate("201", 60),
            self.candidate("202", 18),
            self.candidate("203", 5),
        ])
        labels = {
            row["status"]: row["recommendation"]
            for row in result["alternatives"]
        }
        self.assertEqual(labels["safe"], "recommend")
        self.assertEqual(labels["at_risk"], "warn")
        self.assertEqual(labels["likely_missed"], "reject")
        self.assertEqual(result["feasible_count"], 2)

    def test_current_connecting_train_is_excluded(self):
        result = evaluate_alternatives(
            estimated_arrival=self.arrival,
            transfer_minutes=15,
            uncertainty_minutes=5,
            candidates=[
                self.candidate("301", 60),
                self.candidate("302", 70),
            ],
            current_connecting_train_number="301",
        )
        self.assertEqual(result["total_candidates"], 1)
        self.assertEqual(result["alternatives"][0]["train_number"], "302")

    def test_ranking_explanation_is_returned(self):
        result = self.evaluate([self.candidate("401", 60)])
        row = result["alternatives"][0]
        self.assertIn("ranking_reason", row)
        self.assertIn("worst-case", row["ranking_reason"])
        self.assertEqual(row["rank"], 1)

    def test_negative_time_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            self.evaluate([self.candidate("501", 60)], transfer=-1)

    def test_empty_candidates_returns_empty_result(self):
        result = self.evaluate([])
        self.assertEqual(result["total_candidates"], 0)
        self.assertEqual(result["feasible_count"], 0)
        self.assertEqual(result["alternatives"], [])


if __name__ == "__main__":
    unittest.main()

