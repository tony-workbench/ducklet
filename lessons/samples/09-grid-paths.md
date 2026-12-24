# Grid paths

## The problem

Write paths(rows, cols), which returns how many ways there are to walk from the top-left corner to the bottom-right corner of a grid of rows by cols squares, moving only right or down, one square at a time. Use recursion.

## Your code

```python
def paths(rows, cols):
    if rows == 1 or cols == 1:
        return 1
    return paths(rows - 1, cols) + paths(rows, cols - 1)
```
