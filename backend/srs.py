"""SM-2 spaced repetition algorithm."""
from datetime import date, timedelta


def apply_sm2(repetitions: int, ease_factor: float, interval_days: int, quality: int):
    """Apply SM-2 algorithm and return updated (repetitions, ease_factor, interval_days, due_date).

    quality: 0=Again, 2=Hard, 4=Good, 5=Easy
    """
    # Update ease factor
    new_ef = ease_factor + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)
    new_ef = max(1.3, new_ef)

    if quality >= 3:  # correct response
        if repetitions == 0:
            new_interval = 1
        elif repetitions == 1:
            new_interval = 6
        else:
            new_interval = round(interval_days * new_ef)

        # Easy bonus
        if quality == 5:
            new_interval = round(new_interval * 1.3)

        new_repetitions = repetitions + 1
    else:  # incorrect response
        new_repetitions = 0
        new_interval = 1

    new_due_date = (date.today() + timedelta(days=new_interval)).isoformat()

    return new_repetitions, new_ef, new_interval, new_due_date
