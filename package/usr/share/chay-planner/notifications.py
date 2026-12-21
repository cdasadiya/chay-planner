"""Local notification policy shared by the GTK app and the login helper."""
import re
from dataclasses import dataclass


def minutes(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("Use 24-hour times such as 08:30 and 21:00.")
    return 60 * int(value[:2]) + int(value[3:])


@dataclass(frozen=True)
class NotificationSchedule:
    """One delivery schedule for the Linux desktop, in local time."""

    enabled: bool = True
    summaries: bool = True
    start: str = "07:00"
    end: str = "22:00"
    interval: int = 3
    days: tuple = tuple(range(7))

    def __post_init__(self):
        if type(self.enabled) is not bool or type(self.summaries) is not bool:
            raise ValueError("Invalid notification switches")
        if minutes(self.start) >= minutes(self.end):
            raise ValueError("The end time must be later on the same day.")
        if type(self.interval) is not int or not 0 <= self.interval <= 12:
            raise ValueError("Select a summary frequency.")
        if (not isinstance(self.days, (list, tuple)) or not self.days or
                any(type(d) is not int or d not in range(7) for d in self.days)):
            raise ValueError("Select at least one day.")
        object.__setattr__(self, "days", tuple(sorted(set(self.days))))

    @property
    def times(self):
        # Keep an explicit final delivery even when the interval doesn't divide the day.
        if not self.interval:
            return (self.end,)
        slots = range(minutes(self.start), minutes(self.end), self.interval * 60)
        return tuple(f"{m // 60:02}:{m % 60:02}" for m in slots) + (self.end,)

    def active(self, clock):
        return self.enabled and clock.weekday() in self.days

    def allows_reminders(self, clock):
        return self.active(clock) and self.start <= clock.strftime("%H:%M") < self.end

    @classmethod
    def load(cls, config):
        try:
            return cls(**config.get("notifications", {}))
        except (TypeError, ValueError):
            # Don't accidentally turn on delivery when a preference has been damaged.
            return cls(enabled=False)


@dataclass(frozen=True)
class PersonalAlerts:
    """Options for the signed-in profile while the dashboard is running."""

    reminders: bool = True
    focus: bool = True
    snooze: int = 10

    def __post_init__(self):
        if type(self.reminders) is not bool or type(self.focus) is not bool:
            raise ValueError("Invalid reminder switches")
        if type(self.snooze) is not int or not 1 <= self.snooze <= 120:
            raise ValueError("Choose a snooze length between 1 and 120 minutes.")

    @classmethod
    def load(cls, prefs):
        try:
            return cls(**prefs.get("notifications", {}))
        except (TypeError, ValueError):
            return cls(reminders=False, focus=False)


CATEGORIES = ("Overdue", "Today", "Tomorrow", "Later", "High priority")


@dataclass(frozen=True)
class Digest:
    daily: bool = True
    time: str = "09:45"
    zone: str = "Asia/Kolkata"
    desktop: bool = True
    inbox: bool = True
    categories: tuple = CATEGORIES

    def __post_init__(self):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        minutes(self.time)
        try:
            ZoneInfo(self.zone)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("Choose a valid timezone.") from error
        if any(type(v) is not bool for v in (self.daily, self.desktop, self.inbox)):
            raise ValueError("Invalid delivery settings")
        if not self.categories or any(c not in CATEGORIES for c in self.categories):
            raise ValueError("Choose at least one task category.")
        object.__setattr__(self, "categories", tuple(self.categories))

    @classmethod
    def load(cls, config, user):
        prefs = config.get("preferences", {}).get(user, {})
        try:
            daily = config.get("default_daily", "notifications" not in config)
            return cls(**prefs.get("digest", {"daily": daily}))
        except (TypeError, ValueError, AttributeError):
            # Keep settings editable without exposing tasks on invalid configuration.
            return cls(desktop=False, inbox=False)
