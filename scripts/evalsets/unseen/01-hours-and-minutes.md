# Hours and minutes

## The problem

Write clock(minutes), which turns a whole number of minutes into text that gives the full hours and the minutes left over. clock(135) returns 2 h 15 min.

## Your code

```python
def clock(minutes):
    hours = minutes // 60
    left = minutes % 60
    return f"{hours} h {left} min"
```
