# Word counts

## The problem

Write word_counts(text), which returns a dictionary from each word, in lowercase, to how many times it appears. Words are separated by spaces.

## Your code

```python
def word_counts(text):
    counts = {}
    for word in text.lower().split():
        counts[word] = counts.get(word, 0) + 1
    return counts
```
