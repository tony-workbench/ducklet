# Reverse a locker PIN

## The problem

Write reverse_pin(pin), which reverses the digits of a positive whole number pin without turning it into a string. reverse_pin(1492) is 2941.

## Your code

```python
def reverse_pin(pin):
    reversed_num = 0
    while pin > 0:
        reversed_num = reversed_num * 10 + pin % 10
        pin //= 10
    return reversed_num
```
