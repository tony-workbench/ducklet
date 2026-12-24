# Floor Elevator Stops

## The problem

Write elevator_stops(low, high), which prints each floor number from low to high, one per line. Print "Express" instead of a floor divisible by 3, "Service" instead of one divisible by 4, and "Main" instead of one divisible by both. For example, elevator_stops(10, 13) prints 10, 11, Main, 13 on separate lines.

## Your code

```python
def elevator_stops(low, high):
    for floor in range(low, high + 1):
        if floor % 12 == 0:
            print("Main")
        elif floor % 3 == 0:
            print("Express")
        elif floor % 4 == 0:
            print("Service")
        else:
            print(floor)
```
