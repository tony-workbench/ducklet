# Count Letter Grades

## The problem

Write grade_counts(grades), which takes a list of letter grade strings and returns a dictionary mapping each grade in uppercase to how many times it appears. For example, grade_counts(["A", "b", "a", "C"]) returns {"A": 2, "B": 1, "C": 1}.

## Your code

```python
def grade_counts(grades):
    counts = {}
    for grade in grades:
        letter = grade.upper()
        counts[letter] = counts.get(letter, 0) + 1
    return counts
```
