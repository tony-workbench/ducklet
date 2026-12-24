# Count Starting Letters

## The problem

Write initial_counts(names), which takes a list of non-empty name strings and returns a dictionary mapping each lowercase first letter to how many names start with that letter. For example, initial_counts(["Alice", "bob", "anna"]) returns {"a": 2, "b": 1}.

## Your code

```python
def initial_counts(names):
    counts = {}
    for name in names:
        letter = name[0].lower()
        counts[letter] = counts.get(letter, 0) + 1
    return counts
```
