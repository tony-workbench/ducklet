# Book Label Maker

## The problem

Write a function book_label(title) that takes a book title string and returns "Title: <title>" with any leading or trailing spaces removed. For example, book_label("  Dune  ") returns "Title: Dune".

## Your code

```python
def book_label(title):
    clean_title = title.strip()
    return f"Title: {clean_title}"
```
