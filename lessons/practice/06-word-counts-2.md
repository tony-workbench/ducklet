# Tally Shoe Sizes

## The problem

Write shoe_counts(sizes), which takes a list of integer shoe sizes sold and returns a dictionary mapping each size to how many pairs were sold. For example, shoe_counts([8, 9, 8, 10]) returns {8: 2, 9: 1, 10: 1}.

## Your code

```python
def shoe_counts(sizes):
    counts = {}
    for size in sizes:
        counts[size] = counts.get(size, 0) + 1
    return counts
```
