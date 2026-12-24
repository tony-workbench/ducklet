# Count Matching Ends

## The problem

Write count_matching_ends(items), which compares pairs from the outside moving inward (first with last, second with second-last, and so on) and returns how many pairs are equal, stopping as soon as a pair does not match. For example, count_matching_ends([2, 5, 8, 9, 5, 2]) returns 2.

## Your code

```python
def count_matching_ends(items):
    matches = 0
    left, right = 0, len(items) - 1
    while left < right:
        if items[left] != items[right]:
            return matches
        matches += 1
        left += 1
        right -= 1
    return matches
```
