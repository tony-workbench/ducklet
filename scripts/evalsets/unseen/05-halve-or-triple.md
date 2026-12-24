# Halve or triple

## The problem

Write steps_to_one(n), which returns how many steps it takes to get from the positive whole number n to 1. In each step an even number is halved, and an odd number is multiplied by 3 and then raised by 1. steps_to_one(6) is 8. The number 1 needs 0 steps.

## Your code

```python
def steps_to_one(n):
    steps = 0
    while n != 1:
        if n % 2 == 0:
            n //= 2
        else:
            n = 3 * n + 1
        steps += 1
    return steps
```
