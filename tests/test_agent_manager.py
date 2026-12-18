import unittest
from agent_system.orchestrator import make_plan

class ManagerPlanTests(unittest.TestCase):
    def test_plan_is_bounded_and_structured(self):
        plan = make_plan("Fix hotkeys not responding")
        self.assertEqual(set(plan), {"summary", "tasks", "risks"})
        self.assertLessEqual(len(plan["tasks"]), 8)
        self.assertLessEqual(len(plan["risks"]), 8)
        self.assertTrue(any("hotkey" in task.lower() for task in plan["tasks"]))

    def test_empty_request_is_rejected(self):
        with self.assertRaises(ValueError):
            make_plan("  ")

    def test_unknown_area_gets_safe_generic_plan(self):
        plan = make_plan("Improve an unspecified feature")
        self.assertTrue(plan["tasks"])
        self.assertTrue(any("human" in risk.lower() for risk in plan["risks"]))

if __name__ == "__main__":
    unittest.main()
