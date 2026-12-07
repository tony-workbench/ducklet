# Fill a tip jar

## The problem

Write make_tip_jar(), which returns a function that tracks money in a jar starting at 0. Each time the returned function is called with amount, it adds amount to the jar and returns the new total. For example, after add_tip = make_tip_jar(), calling add_tip(5) returns 5.

## Your code

```python
def make_tip_jar():
    total = 0
    def add_tip(amount):
        nonlocal total
        total += amount
        return total
    return add_tip
```
