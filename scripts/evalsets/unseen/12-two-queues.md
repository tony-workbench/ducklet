# Two queues into one

## The problem

Write merge(first, second), which gets two lists of numbers that are each sorted from small to large and returns one new sorted list with all the numbers. Go through both lists side by side instead of calling a sort. merge([1, 4, 9], [2, 3]) is [1, 2, 3, 4, 9].

## Your code

```python
def merge(first, second):
    merged = []
    i, j = 0, 0
    while i < len(first) and j < len(second):
        if first[i] <= second[j]:
            merged.append(first[i])
            i = i + 1
        else:
            merged.append(second[j])
            j = j + 1
    return merged + first[i:] + second[j:]
```
