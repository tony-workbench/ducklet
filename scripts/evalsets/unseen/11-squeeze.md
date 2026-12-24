# Squeeze a text

## The problem

Write squeeze(text), which shortens a text by writing each run of the same sign as the sign followed by how many times it stands in a row. squeeze("aaabccaa") is a3b1c2a2. An empty text stays empty.

## Your code

```python
def squeeze(text):
    result = ""
    count = 0
    for i in range(len(text)):
        count += 1
        if i == len(text) - 1 or text[i] != text[i + 1]:
            result += text[i] + str(count)
            count = 0
    return result
```
