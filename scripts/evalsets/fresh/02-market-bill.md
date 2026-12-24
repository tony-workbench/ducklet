# Market bill

## The problem

Write bill(prices, amounts), which returns what a customer has to pay. The two lists have the same length: prices holds the price of one piece of each item, and amounts holds how many pieces of that item were bought, in the same order. bill([2, 5], [3, 1]) is 11. Two empty lists give 0.

## Your code

```python
def bill(prices, amounts):
    total = 0
    for price, amount in zip(prices, amounts):
        total += price * amount
    return total
```
