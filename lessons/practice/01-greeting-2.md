# Order Confirmation Note

## The problem

Write a function order_note(item) that takes an item name and returns "Ordered: <item>." without any extra spaces before or after the item name. For example, order_note("  tea  ") returns "Ordered: tea.".

## Your code

```python
def order_note(item):
    clean_item = item.strip()
    return f"Ordered: {clean_item}."
```
