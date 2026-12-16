# FizzBuzz

## The problem

Write fizzbuzz(n), which prints the numbers from 1 to n, one per line, but prints Fizz instead of a number divisible by 3, Buzz instead of one divisible by 5, and FizzBuzz instead of one divisible by both.

## Your code

```python
def fizzbuzz(n):
    for i in range(1, n + 1):
        if i % 15 == 0:
            print("FizzBuzz")
        elif i % 3 == 0:
            print("Fizz")
        elif i % 5 == 0:
            print("Buzz")
        else:
            print(i)
```
