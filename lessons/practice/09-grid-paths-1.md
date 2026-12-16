# Counting score sequences

## The problem

Write score_paths(home, away), which returns how many different sequences of single points can lead to a score of home to away starting from 0 to 0. Use recursion. For example, score_paths(2, 2) returns 6.

## Your code

```python
def score_paths(home, away):
    if home == 0 or away == 0:
        return 1
    return score_paths(home - 1, away) + score_paths(home, away - 1)
```
