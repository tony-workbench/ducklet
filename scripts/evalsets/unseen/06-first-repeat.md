# First repeat

## The problem

Write first_repeat(items), which goes through the list from the left and returns the first item that has already come up before. When every item is different it returns the text no repeat. first_repeat([4, 7, 2, 7, 4]) is 7.

## Your code

```python
def first_repeat(items):
    seen = set()
    for item in items:
        if item in seen:
            return item
        seen.add(item)
    return "no repeat"
```
