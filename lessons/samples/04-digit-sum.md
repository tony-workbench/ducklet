# Digit sum

## The problem

Write digit_sum(n), which returns the sum of the digits of a non-negative whole number n, without turning it into a string. digit_sum(472) is 13.

## Your code

```python
def digit_sum(n):
    total = 0
    while n > 0:
        total += n % 10
        n //= 10
    return total
```
