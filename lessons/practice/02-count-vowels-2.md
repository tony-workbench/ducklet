# Count Weekend Shifts

## The problem

Write count_weekend_days(schedule), where schedule is a string of single-letter day codes (m, t, w, r, f, s, u, in either case). The function returns how many shifts fall on a weekend (s or u). For example, count_weekend_days("MtwSUs") returns 3.

## Your code

```python
def count_weekend_days(schedule):
    days = 0
    for code in schedule.lower():
        if code in "su":
            days += 1
    return days
```
