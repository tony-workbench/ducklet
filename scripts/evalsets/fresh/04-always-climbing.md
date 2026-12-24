# Always climbing

## The problem

Write is_climbing(heights), which returns True when every number in the list is larger than the one just before it, and False otherwise. Two equal numbers next to each other are not climbing. is_climbing([2, 5, 9]) is True and is_climbing([2, 5, 5]) is False. A list with one number or none is True.

## Your code

```python
def is_climbing(heights):
    for i in range(1, len(heights)):
        if heights[i] <= heights[i - 1]:
            return False
    return True
```
