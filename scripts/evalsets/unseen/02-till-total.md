# Till total

## The problem

Write a program that asks for prices with input("Price: ") again and again until done is typed, then prints Total: followed by the sum of the prices. Every price is a whole number. If done is typed first, the total is 0.

## Your code

```python
total = 0
typed = input("Price: ")
while typed != "done":
    total += int(typed)
    typed = input("Price: ")
print("Total:", total)
```
