# Binary search

## The problem

Write find(nums, target), which returns the position of target in the sorted list nums, or -1 when it is not there. Look at the middle each time instead of going through the list one by one.

## Your code

```python
def find(nums, target):
    low, high = 0, len(nums) - 1
    while low <= high:
        mid = (low + high) // 2
        if nums[mid] == target:
            return mid
        if nums[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return -1
```
