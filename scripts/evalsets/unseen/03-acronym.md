# Acronym

## The problem

Write acronym(phrase), which returns the first letter of every word of the phrase, in capitals and with nothing between them. Words are separated by spaces. acronym("very important duck") returns VID.

## Your code

```python
def acronym(phrase):
    letters = ""
    for word in phrase.split():
        letters = letters + word[0].upper()
    return letters
```
