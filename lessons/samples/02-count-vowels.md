# Count the vowels

## The problem

Write count_vowels(text), which returns how many vowels (a, e, i, o, u, in either case) the text has.

## Your code

```python
def count_vowels(text):
    count = 0
    for letter in text.lower():
        if letter in "aeiou":
            count += 1
    return count
```
