# Serving two cafe lines

## The problem

A cafe has left people waiting in the left line and right people waiting in the right line. Write serve_ways(left, right), which returns how many different orders the cashier can serve everyone by always taking the front person from either line. Use recursion, and note that serve_ways(1, 2) returns 3.

## Your code

```python
def serve_ways(left, right):
    if left == 0 or right == 0:
        return 1
    return serve_ways(left - 1, right) + serve_ways(left, right - 1)
```
