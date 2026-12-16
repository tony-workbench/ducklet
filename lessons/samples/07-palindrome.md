# Palindrome

## The problem

Write is_palindrome(text), which returns True when the text reads the same forwards and backwards once spaces are left out and upper and lower case are treated the same, and False otherwise.

## Your code

```python
def is_palindrome(text):
    letters = text.replace(" ", "").lower()
    left, right = 0, len(letters) - 1
    while left < right:
        if letters[left] != letters[right]:
            return False
        left += 1
        right -= 1
    return True
```
