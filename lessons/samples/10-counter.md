# Make a counter

## The problem

Write make_counter(), which returns a function. Each time that function is called it returns the next whole number, starting at 1. Two counters made by two calls count on their own.

## Your code

```python
def make_counter():
    count = 0
    def next_number():
        nonlocal count
        count += 1
        return count
    return next_number
```
