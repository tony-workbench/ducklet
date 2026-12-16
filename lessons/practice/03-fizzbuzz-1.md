# Bakery Box Labels

## The problem

Write bakery_labels(total), which prints the box numbers from 1 to total, one per line. Print "Gift" instead of a number divisible by 4, "Sample" instead of one divisible by 7, and "Special" instead of one divisible by both. For example, bakery_labels(8) prints 1, 2, 3, Gift, 5, 6, Sample, Gift on separate lines.

## Your code

```python
def bakery_labels(total):
    for box in range(1, total + 1):
        if box % 28 == 0:
            print("Special")
        elif box % 4 == 0:
            print("Gift")
        elif box % 7 == 0:
            print("Sample")
        else:
            print(box)
```
