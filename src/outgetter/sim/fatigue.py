"""Pitcher fatigue, rolling pitch-budget, and live side-session state machine.

This module models pitching availability across real MLB calendar dates
(including off days) using immutable dataclasses so Monte Carlo branches can
be safely forked without cross-path mutation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class FatiguePolicy:
    """Configuration controlling pitch budgets and mandatory rest rules."""

    rolling_3day_max_pitches: int = 45
    rolling_5day_max_pitches: int = 85
    live_side_session_max_pitches: int = 22
    live_side_session_next_day_max_pitches: int = 22
    post_side_session_max_pitches: int = 60
    max_single_outing_pitches: int = 60
    max_consecutive_days: int = 2
    high_stress_inning_pitches: int = 25
    high_stress_rest_days: int = 1
    min_available_pitches: int = 12

    def __post_init__(self) -> None:
        if self.rolling_3day_max_pitches <= 0:
            raise ValueError("rolling_3day_max_pitches must be positive")
        if self.rolling_5day_max_pitches < self.rolling_3day_max_pitches:
            raise ValueError("rolling_5day_max_pitches must be >= rolling_3day_max_pitches")
        if self.live_side_session_max_pitches < 0:
            raise ValueError("live_side_session_max_pitches must be non-negative")
        if self.live_side_session_next_day_max_pitches < 0:
            raise ValueError("live_side_session_next_day_max_pitches must be non-negative")
        if self.post_side_session_max_pitches <= 0:
            raise ValueError("post_side_session_max_pitches must be positive")
        if self.max_single_outing_pitches <= 0:
            raise ValueError("max_single_outing_pitches must be positive")
        if self.max_consecutive_days < 1:
            raise ValueError("max_consecutive_days must be >= 1")
        if self.high_stress_inning_pitches <= 0:
            raise ValueError("high_stress_inning_pitches must be positive")
        if self.high_stress_rest_days < 0:
            raise ValueError("high_stress_rest_days must be non-negative")
        if self.min_available_pitches <= 0:
            raise ValueError("min_available_pitches must be positive")


@dataclass(frozen=True)
class OutingRecord:
    """Immutable record of a single pitcher game appearance."""

    game_date: date
    pitches: int
    inning_pitches: tuple[int, ...] = ()
    max_inning_pitches: int = 0
    is_live_side_session: bool = False

    def __post_init__(self) -> None:
        if self.pitches <= 0:
            raise ValueError("pitches must be positive")
        if self.inning_pitches:
            if any(p < 0 for p in self.inning_pitches):
                raise ValueError("inning_pitches entries must be non-negative")
            if sum(self.inning_pitches) != self.pitches:
                raise ValueError(
                    f"sum(inning_pitches)={sum(self.inning_pitches)} != pitches={self.pitches}"
                )
            computed_max = max(self.inning_pitches)
            if self.max_inning_pitches != 0 and self.max_inning_pitches != computed_max:
                raise ValueError(f"max_inning_pitches={self.max_inning_pitches} != {computed_max}")
            object.__setattr__(self, "max_inning_pitches", computed_max)
        elif self.max_inning_pitches < 0:
            raise ValueError("max_inning_pitches must be non-negative")
        elif self.max_inning_pitches == 0:
            # Fail safe when inning splits are missing: assume all pitches in one inning.
            object.__setattr__(self, "max_inning_pitches", self.pitches)


@dataclass(frozen=True)
class AvailabilityDecision:
    """Pitcher availability and pitch-limit decision for a target game date."""

    game_date: date
    available: bool
    max_pitches: int
    reason: str
    rolling_3day_load: int
    rolling_5day_load: int
    consecutive_days_prior: int
    live_side_session_eligible: bool
    is_post_side_session_window: bool


@dataclass(frozen=True)
class PitcherFatigueState:
    """Immutable fatigue state tracking a pitcher's recent calendar outings."""

    pitcher_id: int
    policy: FatiguePolicy
    history: tuple[OutingRecord, ...] = ()

    def pitches_in_window(self, game_date: date, days_back: int) -> int:
        """Return total pitches thrown in [game_date - days_back, game_date - 1]."""
        start = game_date - timedelta(days=days_back)
        return sum(o.pitches for o in self.history if start <= o.game_date < game_date)

    def consecutive_days_prior(self, game_date: date) -> int:
        """Count consecutive calendar days pitched immediately prior to game_date."""
        pitched_dates = {o.game_date for o in self.history}
        streak = 0
        cursor = game_date - timedelta(days=1)
        while cursor in pitched_dates:
            streak += 1
            cursor -= timedelta(days=1)
        return streak

    def _has_recent_high_stress_inning(self, game_date: date) -> bool:
        if self.policy.high_stress_rest_days == 0:
            return False
        start = game_date - timedelta(days=self.policy.high_stress_rest_days)
        return any(
            start <= o.game_date < game_date
            and o.max_inning_pitches >= self.policy.high_stress_inning_pitches
            for o in self.history
        )

    def _unavailable(
        self,
        game_date: date,
        reason: str,
        load_3day: int,
        load_5day: int,
        consec_prior: int,
    ) -> AvailabilityDecision:
        return AvailabilityDecision(
            game_date=game_date,
            available=False,
            max_pitches=0,
            reason=reason,
            rolling_3day_load=load_3day,
            rolling_5day_load=load_5day,
            consecutive_days_prior=consec_prior,
            live_side_session_eligible=False,
            is_post_side_session_window=False,
        )

    def availability(self, game_date: date) -> AvailabilityDecision:
        """Evaluate whether the pitcher can appear on game_date and their pitch cap."""
        policy = self.policy
        load_2prior = self.pitches_in_window(game_date, 2)
        load_4prior = self.pitches_in_window(game_date, 4)
        consec_prior = self.consecutive_days_prior(game_date)

        if any(o.game_date == game_date for o in self.history):
            return self._unavailable(
                game_date, "already_pitched_today", load_2prior, load_4prior, consec_prior
            )

        if consec_prior >= policy.max_consecutive_days:
            return self._unavailable(
                game_date, "consecutive_days_limit", load_2prior, load_4prior, consec_prior
            )

        if self._has_recent_high_stress_inning(game_date):
            return self._unavailable(
                game_date, "high_stress_inning_rest", load_2prior, load_4prior, consec_prior
            )

        rem_5day = policy.rolling_5day_max_pitches - load_4prior
        if rem_5day < policy.min_available_pitches:
            return self._unavailable(
                game_date, "rolling_5day_budget_exhausted", load_2prior, load_4prior, consec_prior
            )

        yesterday = game_date - timedelta(days=1)
        two_days_ago = game_date - timedelta(days=2)
        yest_outings = [o for o in self.history if o.game_date == yesterday]
        two_days_outings = [o for o in self.history if o.game_date == two_days_ago]

        is_post_ss = False
        if load_2prior == 0:
            budget = min(policy.max_single_outing_pitches, rem_5day)
            reason = "available"
        elif (
            not yest_outings
            and len(two_days_outings) == 1
            and two_days_outings[0].is_live_side_session
        ):
            budget = min(policy.post_side_session_max_pitches, rem_5day)
            is_post_ss = True
            reason = "post_live_side_session_window"
        elif yest_outings and not two_days_outings and yest_outings[0].is_live_side_session:
            rem_3day = policy.rolling_3day_max_pitches - load_2prior
            budget = min(policy.live_side_session_next_day_max_pitches, rem_3day, rem_5day)
            reason = "next_day_after_live_side_session"
        else:
            rem_3day = policy.rolling_3day_max_pitches - load_2prior
            if rem_3day < policy.min_available_pitches:
                return self._unavailable(
                    game_date,
                    "rolling_3day_budget_exhausted",
                    load_2prior,
                    load_4prior,
                    consec_prior,
                )
            budget = min(policy.max_single_outing_pitches, rem_3day, rem_5day)
            reason = "available"

        if budget < policy.min_available_pitches:
            return self._unavailable(
                game_date, "below_min_available_pitches", load_2prior, load_4prior, consec_prior
            )

        live_ss_eligible = (
            policy.live_side_session_max_pitches > 0
            and load_2prior == 0
            and load_4prior <= policy.live_side_session_max_pitches
        )

        return AvailabilityDecision(
            game_date=game_date,
            available=True,
            max_pitches=budget,
            reason=reason,
            rolling_3day_load=load_2prior,
            rolling_5day_load=load_4prior,
            consecutive_days_prior=consec_prior,
            live_side_session_eligible=live_ss_eligible,
            is_post_side_session_window=is_post_ss,
        )

    def record_outing(
        self,
        game_date: date,
        pitches: int,
        inning_pitches: tuple[int, ...] = (),
        max_inning_pitches: int = 0,
    ) -> PitcherFatigueState:
        """Validate and record a game outing, returning an updated immutable state."""
        if self.history and game_date < self.history[-1].game_date:
            raise ValueError(
                f"game_date {game_date} precedes last outing {self.history[-1].game_date}"
            )
        decision = self.availability(game_date)
        if not decision.available:
            raise ValueError(
                f"pitcher {self.pitcher_id} unavailable on {game_date}: {decision.reason}"
            )
        if pitches <= 0:
            raise ValueError("pitches must be positive")
        if pitches > decision.max_pitches:
            raise ValueError(
                f"pitches={pitches} exceeds available budget {decision.max_pitches} on {game_date}"
            )

        # Construct record before deciding live side-session tag so inning max is validated.
        provisional = OutingRecord(
            game_date=game_date,
            pitches=pitches,
            inning_pitches=inning_pitches,
            max_inning_pitches=max_inning_pitches,
            is_live_side_session=False,
        )
        is_live_ss = (
            decision.live_side_session_eligible
            and pitches <= self.policy.live_side_session_max_pitches
            and provisional.max_inning_pitches < self.policy.high_stress_inning_pitches
        )
        final_record = OutingRecord(
            game_date=provisional.game_date,
            pitches=provisional.pitches,
            inning_pitches=provisional.inning_pitches,
            max_inning_pitches=provisional.max_inning_pitches,
            is_live_side_session=is_live_ss,
        )
        return PitcherFatigueState(
            pitcher_id=self.pitcher_id,
            policy=self.policy,
            history=self.history + (final_record,),
        )


def outgetter_pool_policy() -> FatiguePolicy:
    """Return the default fatigue policy for interchangeable multi-inning out-getters."""
    return FatiguePolicy()


def traditional_starter_policy() -> FatiguePolicy:
    """Return a fatigue policy approximating a traditional 5-day starting pitcher."""
    return FatiguePolicy(
        rolling_3day_max_pitches=110,
        rolling_5day_max_pitches=110,
        live_side_session_max_pitches=0,
        live_side_session_next_day_max_pitches=0,
        post_side_session_max_pitches=110,
        max_single_outing_pitches=110,
        max_consecutive_days=1,
        high_stress_inning_pitches=35,
        high_stress_rest_days=4,
        min_available_pitches=60,
    )


def one_inning_reliever_policy() -> FatiguePolicy:
    """Return a fatigue policy approximating a traditional 1-inning reliever."""
    return FatiguePolicy(
        rolling_3day_max_pitches=45,
        rolling_5day_max_pitches=65,
        live_side_session_max_pitches=0,
        live_side_session_next_day_max_pitches=0,
        post_side_session_max_pitches=35,
        max_single_outing_pitches=35,
        max_consecutive_days=2,
        high_stress_inning_pitches=25,
        high_stress_rest_days=1,
        min_available_pitches=12,
    )
