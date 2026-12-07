# Traffic Light Signals

## The problem

Write signal_check(seconds), which prints each second from 1 to seconds, one per line. Print "Horn" instead of a second divisible by 5, "Flash" instead of one divisible by 6, and "Alert" instead of one divisible by both. For example, signal_check(6) prints 1, 2, 3, 4, Horn, Flash on separate lines.

## Your code

```python
def signal_check(seconds):
    for sec in range(1, seconds + 1):
        if sec % 30 == 0:
            print("Alert")
        elif sec % 5 == 0:
            print("Horn")
        elif sec % 6 == 0:
            print("Flash")
        else:
            print(sec)
```
