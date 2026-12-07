# Largest digit of a code

## The problem

Write max_digit(code), which returns the largest digit in a non-negative whole number code, without turning it into a string. max_digit(3941) is 9.

## Your code

```python
def max_digit(code):
    best = 0
    while code > 0:
        digit = code % 10
        if digit > best:
            best = digit
        code //= 10
    return best
```
