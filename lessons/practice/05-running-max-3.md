# Furthest from zero

## The problem

Write furthest_from_zero(nums), which returns a new list where each position holds the number seen so far with the largest distance from zero, keeping the earlier number on a tie. furthest_from_zero([2, -5, 3, -4, 7]) is [2, -5, -5, -5, 7]. An empty list gives an empty list.

## Your code

```python
def furthest_from_zero(nums):
    result = []
    furthest = None
    for n in nums:
        if furthest is None or abs(n) > abs(furthest):
            furthest = n
        result.append(furthest)
    return result
```
