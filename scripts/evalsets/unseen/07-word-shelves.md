# Word shelves

## The problem

Write shelves(words), which returns a dictionary from each first letter to the list of the words that start with it, in the order they came. Every word is in lowercase and has at least two letters. shelves(["pea", "fig", "plum"]) is {'p': ['pea', 'plum'], 'f': ['fig']}.

## Your code

```python
def shelves(words):
    groups = {}
    for word in words:
        first = word[0]
        if first not in groups:
            groups[first] = []
        groups[first].append(word)
    return groups
```
