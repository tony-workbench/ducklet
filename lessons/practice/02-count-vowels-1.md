# Count Home Row Letters

## The problem

Write count_home_row(word), which returns how many letters in word are on the keyboard home row (a, s, d, f, g, h, j, k, or l, in either case). For example, count_home_row("Flash") returns 4.

## Your code

```python
def count_home_row(word):
    hits = 0
    for letter in word.lower():
        if letter in "asdfghjkl":
            hits += 1
    return hits
```
