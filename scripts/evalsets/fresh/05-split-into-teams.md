# Split into teams

## The problem

Write teams(names, size), which cuts a list into teams of exactly size names each and returns the list of teams. The names stay in order. Names left over at the end, too few for a full team, are left out. size is 1 or more. teams(["Al", "Bo", "Cy"], 2) is [['Al', 'Bo']]. An empty list gives an empty list.

## Your code

```python
def teams(names, size):
    result = []
    for start in range(0, len(names), size):
        end = start + size
        if end <= len(names):
            result.append(names[start:end])
    return result
```
