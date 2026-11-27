# Chart Implementation Guide

This document outlines the standard for implementing chart data endpoints and utility functions within the system.

## Overview
Charts are implemented using a decoupled architecture where data aggregation is handled by repository layers, and formatting is handled by centralized utility functions in `common/chart/`.

## ChartEntity
The `ChartEntity` dataclass is the source of truth for chart data points. Only fields defined in this entity should be used in the formatting functions.

```python
@dataclass
class ChartEntity:
    label: str
    value: Any
    id: Optional[int] = None
```

## Standardized Chart Functions
The `common/chart/charts.py` utility provides standard formatting. All functions return a list of formatted objects.

### 1. Pie Chart
- **Utility**: `pie_chart(queryset)`
- **Output Fields**: `label`, `value`.

### 2. Bar Chart
- **Utility**: `bar_chart(queryset)`
- **Output Fields**: `label`, `data`. (Note: Uses `data` for the Y-axis value).

### 3. Line Chart
- **Utility**: `line_chart(queryset)`
- **Output Fields**: `label`, `data`.

## Implementation Strategy
1.  **Repository Aggregation**: Perform all `Count`, `Sum`, and `Group By` logic in the repository. Alias the results as `label` and `value`.
2.  **Type Safety**: The formatting utilities instantiate `ChartEntity` to ensure data consistency before returning the final response.
3.  **Strict Contracts**: Avoid adding ad-hoc fields like `color_hex` or `icon_name` to these generic functions. If specialized charts are needed, handle them via custom entities or separate utilities.

## Full Example: Implementing a New Chart API

### Step 1: Add Repository Method
In `user/db/repository/user_repo.py`, aggregate data using `label` and `value` aliases.

```python
from django.db.models import Count, F


class UserRepository:
    @staticmethod
    def get_status_distribution():
        return User.objects.values(label=F("is_active")).annotate(value=Count("id"))
```

### Step 2: Add ViewSet Action
In `user/adapter/views/user_viewsets.py`, call the repository and format the result using the utility.

```python
from rest_framework.decorators import action
from rest_framework.response import Response
from common.chart.charts import pie_chart


class UserViewSet(viewsets.ModelViewSet):
    @action(detail=False, methods=["get"], url_path="status-distribution")
    def status_distribution(self, request):
        # 1. Fetch data
        queryset = UserRepository.get_status_distribution()

        # 2. Format using chart utility
        data = pie_chart(queryset)

        # 3. Return response
        return Response(data)
```

### Step 3: Expected Output
`GET /api/v1/users/status-distribution/` *(illustrative — this route is not
implemented in the boilerplate; `common/chart/` is a utility provided for forks
to build on, and has no endpoint of its own yet)*
```json
[
  {"label": "True", "value": 150},
  {"label": "False", "value": 10}
]
```
