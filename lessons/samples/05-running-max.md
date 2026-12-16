# Running maximum

## The problem

Write running_max(nums), which returns a new list whose item at each position is the largest number seen so far. running_max([3, 1, 4, 1, 5]) is [3, 3, 4, 4, 5]. An empty list gives an empty list.

## Your code

```python
def running_max(nums):
    result = []
    best = None
    for x in nums:
        if best is None or x > best:
            best = x
        result.append(best)
    return result
```
