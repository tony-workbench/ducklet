# Sum of even digits

## The problem

Write even_digit_sum(serial), which returns the sum of only the even digits in a non-negative whole number serial, without turning it into a string. even_digit_sum(4832) is 14.

## Your code

```python
def even_digit_sum(serial):
    total = 0
    while serial > 0:
        digit = serial % 10
        if digit % 2 == 0:
            total += digit
        serial //= 10
    return total
```
