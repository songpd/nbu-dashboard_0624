---
name: data-visualization
description: Interactive data visualization — charts, tables, and diagrams rendered inline in chat
---

# Data Visualization Guide

## Overview

You have access to an Interactive Chart Tool that renders charts directly in the chat as interactive elements. Users can hover over data points, see tooltips, and interact with the chart.

## Capabilities

| Chart Type | Best For | Example |
|------------|----------|---------|
| `bar` | Comparing categories | Revenue by quarter, product sales |
| `line` | Trends over time | Monthly growth, stock prices |
| `pie` | Part-of-whole composition | Market share, budget allocation |
| `doughnut` | Same as pie, with center space | Category distribution |
| `radar` | Multi-dimensional comparison | Skill assessments, product ratings |
| `scatter` | Correlation between variables | Price vs demand |
| `polarArea` | Comparing magnitudes | Regional performance |

## Two-Step Workflow

**Always read the data first, then visualize.**

1. **Step 1 — Read**: Use `read_xlsx()`, `read_pdf()`, or other data tools to get the raw data as text.
2. **Step 2 — Visualize**: Call `create_chart()` with the extracted data to render an interactive chart.

Do NOT call `create_chart()` without first having data to visualize.

## Tool Parameters

```
create_chart(
    chart_type: str,    # "bar", "line", "pie", "doughnut", "radar", "scatter", "polarArea"
    labels: str,        # JSON array: '["Q1", "Q2", "Q3", "Q4"]'
    datasets: str,      # JSON array: '[{"label": "Revenue", "data": [100, 150, 200, 180]}]'
    title: str,         # Chart title
    x_label: str,       # Optional X axis label
    y_label: str,       # Optional Y axis label
)
```

## Dataset Format

Each dataset object in the `datasets` array should have:
- `label` (required): Legend label for this data series
- `data` (required): Array of numeric values matching the `labels` array length

Optional properties (auto-assigned if omitted):
- `backgroundColor`: Color string or array
- `borderColor`: Border color
- `borderWidth`: Border width (default: 1)
- `tension`: Line smoothing for line charts (default: 0.3)

## Examples

### Single Dataset — Bar Chart
```
labels: '["Engineering", "Marketing", "Sales", "Support"]'
datasets: '[{"label": "Headcount", "data": [45, 20, 30, 15]}]'
chart_type: "bar"
title: "Department Headcount"
```

### Multiple Datasets — Line Chart
```
labels: '["Jan", "Feb", "Mar", "Apr", "May", "Jun"]'
datasets: '[
  {"label": "2025", "data": [120, 135, 150, 145, 160, 175]},
  {"label": "2026", "data": [140, 155, 170, 180, 190, 210]}
]'
chart_type: "line"
title: "Monthly Revenue Comparison"
y_label: "Revenue (M KRW)"
```

### Pie Chart
```
labels: '["Korea", "US", "EU", "Asia Pacific"]'
datasets: '[{"label": "Revenue Share", "data": [45, 25, 20, 10]}]'
chart_type: "pie"
title: "Revenue by Region"
```

## Rules

1. Always provide `labels` and `datasets` as valid JSON strings (not Python objects).
2. The length of each dataset's `data` array must match the `labels` array length.
3. Use descriptive `title`, `x_label`, and `y_label` values.
4. For comparisons, use `bar` charts. For trends, use `line` charts. For composition, use `pie` or `doughnut`.
5. When visualizing spreadsheet data, call `read_xlsx()` first to get the numbers, then `create_chart()`.
6. Colors are auto-assigned. Do not manually specify colors unless the user requests specific colors.
7. When the user asks to "visualize", "chart", "graph", or "plot" data, use this tool.
