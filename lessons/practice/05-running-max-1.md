# Longest word so far

## The problem

Write longest_word_so_far(words), which returns a new list where each position holds the longest word seen up to that point, keeping the earlier word on a tie. longest_word_so_far(["cat", "tiger", "ox", "giraffe"]) is ["cat", "tiger", "tiger", "giraffe"]. An empty list gives an empty list.

## Your code

```python
def longest_word_so_far(words):
    result = []
    longest = None
    for w in words:
        if longest is None or len(w) > len(longest):
            longest = w
        result.append(longest)
    return result
```
