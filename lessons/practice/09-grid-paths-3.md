# Packing fruit gift bags

## The problem

You have apples apples and oranges oranges to pack into gift bags, where each bag gets one apple, one orange, or one of each. Write pack_ways(apples, oranges), which returns how many different sequences of bags you can pack until all the fruit is used. Use recursion; for example, pack_ways(1, 1) returns 3.

## Your code

```python
def pack_ways(apples, oranges):
    if apples == 0 or oranges == 0:
        return 1
    return pack_ways(apples - 1, oranges) + pack_ways(apples, oranges - 1) + pack_ways(apples - 1, oranges - 1)
```
