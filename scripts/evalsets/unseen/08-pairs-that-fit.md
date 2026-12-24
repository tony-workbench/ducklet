# Pairs that fit

## The problem

Write count_pairs(nums, target), which returns how many pairs of items in the list add up to target. A pair is two different positions, and each pair counts once. count_pairs([1, 4, 2, 3], 5) is 2.

## Your code

```python
def count_pairs(nums, target):
    count = 0
    for i in range(len(nums)):
        for j in range(i + 1, len(nums)):
            if nums[i] + nums[j] == target:
                count += 1
    return count
```
