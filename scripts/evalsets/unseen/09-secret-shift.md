# Secret shift

## The problem

Write shift(text, key), which returns the text with every lowercase letter moved key places on in the alphabet. After z it goes on with a. Everything else, such as a space, stays as it is. key is 0 or more. shift("xyz!", 2) is zab!

## Your code

```python
def shift(text, key):
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    result = ""
    for sign in text:
        if sign in alphabet:
            place = (alphabet.index(sign) + key) % 26
            result += alphabet[place]
        else:
            result += sign
    return result
```
