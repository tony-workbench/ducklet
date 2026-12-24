# Dot stairs

## The problem

Write stairs(n), which returns a text that draws a staircase with n rows. Every row is n signs wide. The first row ends in one #, the second in two, and so on, and dots fill the space to the left. The rows are separated by line breaks, with none after the last. stairs(3) returns the rows ..#, .## and ###. n is 1 or more.

## Your code

```python
def stairs(n):
    rows = []
    for step in range(1, n + 1):
        dots = "." * (n - step)
        rows.append(dots + "#" * step)
    return "\n".join(rows)
```
