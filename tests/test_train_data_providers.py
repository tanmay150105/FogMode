import unittest
from datetime import datetime, timedelta, timezone

from backend.train_data import get_connection_data


class TestTrainDataProviders(unittest.TestCase):
    def setUp(self):
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        self.first = {
            "train_number": "99001", "name": "First train",
            "scheduled_arrival": (now + timedelta(hours=1)).isoformat(),
            "delay_minutes": 0,
        }
        self.connecting = {
            "train_number": "99002", "name": "Connecting train",
            "scheduled_departure": (now + timedelta(hours=2)).isoformat(),
            "delay_minutes": 0,
        }

    def test_legacy_journey_defaults_to_user_provided_stored_estimates(self):
        result = get_connection_data(self.first, self.connecting)
        self.assertEqual(result["data_source"], "user_provided")
        self.assertEqual(result["provider"], "stored_estimates")
        self.assertFalse(result["simulated"])

    def test_simulated_source_is_explicit_and_uses_simulated_provider(self):
        self.first["data_source"] = "simulated"
        result = get_connection_data(self.first, self.connecting)
        self.assertEqual(result["data_source"], "mixed")
        self.assertEqual(result["data_sources"]["first_train"], "simulated")
        self.assertEqual(result["provider"], "simulated_estimates")
        self.assertTrue(result["simulated"])

    def test_both_simulated_trains_are_reported_as_simulated(self):
        self.first["data_source"] = "simulated"
        self.connecting["data_source"] = "simulated"
        result = get_connection_data(self.first, self.connecting)
        self.assertEqual(result["data_source"], "simulated")
        self.assertEqual(result["data_sources"]["connecting_train"], "simulated")

    def test_unknown_source_is_rejected_instead_of_mislabeled(self):
        self.first["data_source"] = "live"
        with self.assertRaises(ValueError):
            get_connection_data(self.first, self.connecting)


if __name__ == "__main__":
    unittest.main()
