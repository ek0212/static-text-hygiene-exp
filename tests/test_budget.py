"""Tests for fitting the pilot into a wall-clock budget."""

from experiment.budget import plan_budget


def test_plan_budget_quick_profile_at_ten_rpm_fits_one_hour() -> None:
    """The default quick profile at 10 requests per minute finishes within 60 minutes."""
    budget = plan_budget("quick", rpm=10)

    assert budget.estimated_minutes <= 60
    assert budget.max_calls <= 10 * 60
