
"""Focused regression tests for stale-data monitoring behaviour."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from backend.monitor import run_monitoring_cycle


def make_journey(updated_at: str):
    return {
        "created_at": updated_at,
        "monitoring": True,
        "transfer_minutes": 30,
        "uncertainty_minutes": 5,
        "first_train": {
            "name": "Test first train",
            "train_number": "99101",
            "scheduled_arrival": "2026-12-21T10:30:00+05:30",
            "estimated_arrival": "2026-12-21T11:15:00+05:30",
            "delay_minutes": 45,
            "data_source": "user_provided",
        },
        "connecting_train": {
            "name": "Test connection",
            "train_number": "99102",
            "scheduled_departure": "2026-12-21T11:00:00+05:30",
            "estimated_departure": "2026-12-21T11:00:00+05:30",
            "delay_minutes": 0,
            "data_source": "user_provided",
        },
        "history": [{"status": "safe", "checked_at": updated_at}],
        "events": [],
        "notifications": [],
        "update_logs": [],
    }


class TestStaleMonitoring(unittest.TestCase):

    def run_cycle_with_storage(self, journey_id, journey):
        """Run one monitoring cycle with versioned storage mocked."""
        patches = (
            patch(
                "backend.monitor.load_journeys",
                return_value={journey_id: journey},
            ),
            patch(
                "backend.monitor.get_journey",
                return_value=(journey, 7),
            ),
            patch("backend.monitor.update_journey"),
        )

        return patches

    def test_stale_data_updates_freshness_but_not_risk_or_alerts(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        journey = make_journey(old)

        with (
            patch(
                "backend.monitor.load_journeys",
                return_value={"stale-test": journey},
            ),
            patch(
                "backend.monitor.get_journey",
                return_value=(journey, 7),
            ),
            patch("backend.monitor.update_journey") as update,
        ):
            result = run_monitoring_cycle()

        self.assertEqual(result["stale_skipped"], 1)
        self.assertEqual(result["transitions"], 0)
        self.assertEqual(journey["history"][-1]["status"], "safe")
        self.assertEqual(journey["events"], [])
        self.assertEqual(journey["notifications"], [])
        self.assertTrue(journey["data_freshness"]["is_stale"])
        update.assert_called_once_with("stale-test", journey, 7)

    def test_fresh_data_can_create_a_risk_transition(self):
        fresh = datetime.now(timezone.utc).isoformat()
        journey = make_journey(fresh)

        with (
            patch(
                "backend.monitor.load_journeys",
                return_value={"fresh-test": journey},
            ),
            patch(
                "backend.monitor.get_journey",
                return_value=(journey, 7),
            ),
            patch("backend.monitor.update_journey") as update,
        ):
            result = run_monitoring_cycle()

        self.assertEqual(result["stale_skipped"], 0)
        self.assertEqual(result["transitions"], 1)
        self.assertEqual(journey["history"][-1]["status"], "likely_missed")
        self.assertEqual(len(journey["events"]), 1)
        self.assertEqual(len(journey["notifications"]), 1)
        update.assert_called_once_with("fresh-test", journey, 7)


if __name__ == "__main__":
    unittest.main(verbosity=2)
