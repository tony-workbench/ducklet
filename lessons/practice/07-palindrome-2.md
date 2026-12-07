# Balanced Team Pairs

## The problem

A coach pairs the first player in ratings with the last player, the second with the second-to-last, and so on. Write is_balanced_teams(ratings, target), which returns True if every pair's ratings add up to target, and False otherwise. For example, is_balanced_teams([3, 5, 7, 9], 12) returns True.

## Your code

```python
def is_balanced_teams(ratings, target):
    left, right = 0, len(ratings) - 1
    while left < right:
        if ratings[left] + ratings[right] != target:
            return False
        left += 1
        right -= 1
    return True
```
