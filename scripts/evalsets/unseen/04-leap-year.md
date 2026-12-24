# Leap year

## The problem

Write is_leap(year), which returns True when the year is a leap year and False otherwise. A leap year can be divided by 4 with nothing left over. Years that can be divided by 100 are not leap years, unless they can also be divided by 400.

## Your code

```python
def is_leap(year):
    if year % 400 == 0:
        return True
    return year % 4 == 0 and year % 100 != 0
```
