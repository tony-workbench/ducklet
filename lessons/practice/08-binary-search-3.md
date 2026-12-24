# Find a high score

## The problem

Write find_score(scores, target_score), which searches a list of game scores sorted from highest to lowest and returns the index of target_score, or -1 if it is not there. Use the middle element each time, keeping in mind that larger scores come first. For example, find_score([980, 850, 720, 610, 490], 610) returns 3.

## Your code

```python
def find_score(scores, target_score):
    low, high = 0, len(scores) - 1
    while low <= high:
        mid = (low + high) // 2
        if scores[mid] == target_score:
            return mid
        if scores[mid] > target_score:
            low = mid + 1
        else:
            high = mid - 1
    return -1
```
