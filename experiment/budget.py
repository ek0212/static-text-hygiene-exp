"""Fit the experiment into a wall-clock budget under free-tier rate limits.

Free model tiers cap requests per minute (RPM) and per day (RPD). Each agent step is one
model call, so the step limit for each phase is the number of calls its window allows,
shared across every run in that phase. Every arm gets the same limit.
"""

import math
from dataclasses import asdict, dataclass
from typing import Optional

import fire

from experiment.constants import (
    AGENT_STEP_LIMIT_MAX,
    ARMS,
    CLEANER_STEP_LIMIT_MAX,
    DEFAULT_PROFILE,
    DEFAULT_RPM,
    PROFILES,
    SECONDS_PER_MINUTE,
    SETUP_OVERHEAD_MIN,
)

EVALUATION_MINUTES_PER_RUN = 1.5


@dataclass
class RunBudget:
    """Limits and estimates for one profile at a given rate limit.

    Attributes:
        profile: Profile name.
        tasks: Number of pilot tasks.
        agent_runs: Number of agent runs, tasks times arms.
        workers: Concurrent agent runs.
        cleaner_step_limit: Step limit for each cleaner run.
        agent_step_limit: Step limit for each agent run, identical across arms.
        call_interval_s: Minimum seconds between calls within one worker process.
        max_calls: Upper bound on model calls for the whole experiment.
        estimated_minutes: Expected wall-clock minutes, including setup and evaluation.
        fits_daily_quota: Whether max_calls fits the daily request quota, if known.
    """

    profile: str
    tasks: int
    agent_runs: int
    workers: int
    cleaner_step_limit: int
    agent_step_limit: int
    call_interval_s: float
    max_calls: int
    estimated_minutes: int
    fits_daily_quota: Optional[bool]


def plan_budget(profile: str = DEFAULT_PROFILE, rpm: int = DEFAULT_RPM, rpd: Optional[int] = None) -> RunBudget:
    """Compute step limits and time for a profile under a rate limit.

    Args:
        profile: Key in ``PROFILES``.
        rpm: Model requests allowed per minute.
        rpd: Model requests allowed per day, if known.

    Returns:
        The run budget.

    Raises:
        ValueError: If the profile is unknown or the rate limit leaves under 5 steps per run.
    """
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}; choose from {sorted(PROFILES)}")
    settings = PROFILES[profile]
    tasks, workers = settings["tasks"], settings["workers"]
    agent_runs = tasks * len(ARMS)
    cleaner_steps = min(CLEANER_STEP_LIMIT_MAX, math.floor(rpm * settings["cleaner_minutes"] / tasks))
    agent_steps = min(AGENT_STEP_LIMIT_MAX, math.floor(rpm * settings["agent_minutes"] / agent_runs))
    if min(cleaner_steps, agent_steps) < 5:
        raise ValueError(f"{rpm} RPM leaves fewer than 5 steps per run; use a smaller profile")
    max_calls = tasks * cleaner_steps + agent_runs * agent_steps
    evaluation_minutes = math.ceil(agent_runs * EVALUATION_MINUTES_PER_RUN / workers)
    estimated = SETUP_OVERHEAD_MIN + math.ceil(max_calls / rpm) + evaluation_minutes
    return RunBudget(
        profile=profile,
        tasks=tasks,
        agent_runs=agent_runs,
        workers=workers,
        cleaner_step_limit=cleaner_steps,
        agent_step_limit=agent_steps,
        call_interval_s=round(workers * SECONDS_PER_MINUTE / rpm, 2),
        max_calls=max_calls,
        estimated_minutes=estimated,
        fits_daily_quota=None if rpd is None else max_calls <= rpd,
    )


def estimate(profile: str = DEFAULT_PROFILE, rpm: int = DEFAULT_RPM, rpd: Optional[int] = None) -> None:
    """Print the budget. Read your real RPM and RPD from the AI Studio rate-limit page.

    Args:
        profile: Key in ``PROFILES``.
        rpm: Model requests allowed per minute.
        rpd: Model requests allowed per day, if known.
    """
    for key, value in asdict(plan_budget(profile, rpm, rpd)).items():
        print(f"{key:20} {value}")


if __name__ == "__main__":
    fire.Fire(estimate)
