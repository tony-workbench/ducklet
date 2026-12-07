# Average

## The problem

Write average(nums), which returns the mean of a non-empty list of numbers.

## Your code

```python
def average(nums):
    total = 0
    for n in nums:
        total += n
    return total / len(nums)
```
