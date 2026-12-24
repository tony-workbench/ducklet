# Lists in lists

## The problem

Write deep_sum(items), which returns the sum of all numbers in a list whose items are numbers or further lists, which can hold lists again, as deep as you like. deep_sum([1, [2, 3], [4, [5]]]) is 15. Use recursion.

## Your code

```python
def deep_sum(items):
    total = 0
    for item in items:
        if isinstance(item, list):
            total += deep_sum(item)
        else:
            total += item
    return total
```
